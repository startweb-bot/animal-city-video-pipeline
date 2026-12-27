#!/usr/bin/env python3
"""Main CLI entry point for the 9:16 Animal City Kids Animation (类疯狂动物城风格儿童动画) Pipeline.

Supports dual rendering modes via --mode:
  - auto (default)  : 检测到本地 AI 视频片段（assets/<slug>/clips/）或 VIDEO_API_KEY 时自动走 3D AI 视频合成，
                      否则自动使用明亮立体 2.5D 卡通动态预演舞台（含角色眨眼/口型同步/红绿灯/大熊巴士动画）
  - ai_video        : 强制调用 3D 皮克斯生图 API + AI 图生视频 API（火山即梦 Seedance / 可灵 Kling / 硅基流动 Wan2.1）
  - cartoon_preview : 零额外 API 成本的动物城卡通动态舞台渲染（同时导出即梦/可灵 3D 提示词表）
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from pipeline.bgm_synth import synthesize_animal_city_bgm
from pipeline.compositor import AnimalCityCompositor, export_ai_prompt_sheet
from pipeline.image_generator import resolve_pixar_keyframes
from pipeline.packager import concat_voiceovers, mux_final_video, write_publish_bundle, write_srt
from pipeline.schema import load_cast_bible
from pipeline.script_generator import (
    generate_episode_with_llm,
    list_builtin_episodes,
    load_episode_from_file,
)
from pipeline.tts_engine import synthesize_scene_dialogues
from pipeline.video_generator import (
    compose_ai_video_stream,
    is_i2v_configured,
    resolve_ai_video_clips,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="动物城儿童安全/好习惯 9:16 动画自动生成 & 本机抖音一键上传流水线"
    )
    src = parser.add_mutually_exclusive_group()
    src.add_argument(
        "--episode",
        default="ep01_cross_road",
        help=f"内置剧本名或 JSON 路径（内置: {', '.join(list_builtin_episodes())}）",
    )
    src.add_argument(
        "--topic",
        help="输入任意儿童安全/好习惯主题，由 LLM 自动编剧生成多角色动物城分镜（需配置 LLM_API_KEY）",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "ai_video", "cartoon_preview"],
        default="auto",
        help="渲染模式：auto=有AI视频/Key自动走3D视频否则走卡通动态预演(默认), ai_video=即梦/可灵/Wan2.1, cartoon_preview=零成本卡通预演",
    )
    parser.add_argument("--out-dir", default="output", help="输出根目录（默认: output/<slug>/）")
    parser.add_argument("--regenerate-art", action="store_true", help="强制重新调用 3D 生图 API")
    parser.add_argument("--offline-tts", action="store_true", help="离线调试模式：跳过在线 Edge-TTS")
    parser.add_argument("--keep-temp", action="store_true", help="保留中间音频与无声视频文件")

    up = parser.add_argument_group("本机一键上传到抖音（生成完成后自动衔接）")
    up.add_argument("--upload-douyin", action="store_true", help="生成完成后自动调用本机浏览器上传到抖音创作者后台")
    up.add_argument("--account", default="default", help="本机抖音账号别名（默认: default）")
    up.add_argument("--chrome-channel", default="chrome", help="本机浏览器通道（默认: chrome）")
    up.add_argument("--cdp-url", default="", help="可选：连接已开启远程调试的真实 Chrome（如 http://127.0.0.1:9222）")
    up.add_argument("--draft", action="store_true", help="上传后存草稿 / 安全停留等待确认（推荐）")
    up.add_argument("--schedule", default="", help='定时发布时间，如 "2026-12-28 19:00"')
    up.add_argument("--auto-confirm", action="store_true", help="自动点击最终发布/存草稿按钮")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    t0 = time.perf_counter()

    cast_bible = load_cast_bible()

    # 1. Load or generate multi-character Animal City episode script
    if args.topic:
        print(f"[1/6] 正在调用 LLM 编撰动物城儿童动画分镜: {args.topic}")
        episode = generate_episode_with_llm(args.topic)
    else:
        print(f"[1/6] 加载内置/本地动物城剧本: {args.episode}")
        episode = load_episode_from_file(args.episode)

    bundle_dir = Path(args.out_dir) / episode.slug
    temp_dir = bundle_dir / "_tmp"
    art_dir = bundle_dir / "pixar_keyframes"
    clips_dir = bundle_dir / "ai_video_clips"
    preview_dir = bundle_dir / "preview_frames"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    temp_dir.mkdir(parents=True, exist_ok=True)

    (bundle_dir / "storyboard.json").write_text(
        json.dumps(episode.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    prompt_sheet = export_ai_prompt_sheet(episode, cast_bible, bundle_dir / "prompts_for_jimeng_kling.txt")
    print(f"      已导出角色一致性 3D 皮克斯提示词表: {prompt_sheet.name}")

    # 2. Synthesize multi-character cartoon dialogue voiceovers (Mili / Aju / Dongdong / Narrator)
    print(f"[2/6] 正在合成多角色卡通配音（共 {len(episode.scenes)} 幕）...")
    audio_results = []
    boundaries = []
    all_engines = []
    cursor = 0.0
    for scene in episode.scenes:
        boundaries.append(cursor)
        res = synthesize_scene_dialogues(
            scene_id=scene.id,
            dialogues=scene.dialogues,
            cast_bible=cast_bible,
            out_dir=temp_dir / "tts",
            min_duration=scene.duration_hint,
            prefer_offline=args.offline_tts,
        )
        audio_results.append(res)
        all_engines.extend(res.engines)
        cursor += res.duration
        speakers = "+".join(dict.fromkeys(d.speaker for d in scene.dialogues))
        print(f"      - {scene.id} ({scene.chapter_tag} | {speakers}): {res.duration:.2f}s")

    total_duration = cursor
    print(f"      总时长预计: {total_duration:.2f}s")

    # 3. Synthesize cheerful C-major marimba/ukulele kids' BGM + chime SFX
    print("[3/6] 正在合成无版权欢快动物城童趣配乐（马林巴 + 尤克里里 + 转场铃音）...")
    bgm_wav = synthesize_animal_city_bgm(
        total_duration=total_duration,
        scene_boundaries=boundaries,
        out_wav=temp_dir / "bgm.wav",
    )
    voice_wav = concat_voiceovers(audio_results, temp_dir / "voice_all.wav")
    srt_path = write_srt(audio_results, bundle_dir / "subtitles.srt")

    # 4 & 5. Resolve 3D Pixar keyframes & AI video clips OR render animated cartoon stage
    print("[4/6] 检查 3D 皮克斯首帧与 AI 视频素材（即梦 Seedance / 可灵 Kling / Wan2.1）...")
    scene_images = resolve_pixar_keyframes(
        episode, cast_bible, art_dir, force_regenerate=args.regenerate_art
    )
    scene_clips = {}
    if args.mode in ("auto", "ai_video"):
        if args.mode == "ai_video" and not is_i2v_configured():
            print("⚠️ 未配置 VIDEO_API_KEY，将检查本地 assets/<slug>/clips/ 或自动回退至卡通动态预演模式。")
        scene_clips = resolve_ai_video_clips(episode, scene_images, clips_dir)

    use_ai_video = len(scene_clips) == len(episode.scenes) and len(scene_clips) > 0
    actual_mode = "ai_video" if use_ai_video else "cartoon_preview"

    video_only_mp4 = temp_dir / "video_only.mp4"
    cover_jpg = bundle_dir / "cover.jpg"
    compositor = AnimalCityCompositor(episode)

    if use_ai_video:
        print("[5/6] 正在剪辑拼接 3D AI 视频镜头、烧录角色字幕并生成 9:16 封面...")
        compose_ai_video_stream(episode, audio_results, scene_clips, srt_path, video_only_mp4)
        first_img = next(iter(scene_images.values()), None)
        compositor.render_cover_only(cover_jpg, cover_image=first_img)
    else:
        print("[5/6] 正在渲染 1080x1920 30fps 动物城卡通动态视频（角色眨眼/口型同步/红绿灯/大熊巴士）与封面...")
        if preview_dir.exists():
            shutil.rmtree(preview_dir)
        first_img = next(iter(scene_images.values()), None)
        compositor.render_video_and_cover(
            audio_results=audio_results,
            out_video_mp4=video_only_mp4,
            out_cover_jpg=cover_jpg,
            scene_images=scene_images,
            cover_image=first_img,
            preview_frames_dir=preview_dir,
        )

    # 6. Mux final MP4 + embed AIGC metadata + write Douyin publish kit
    print("[6/6] 正在混音封装最终成品并写入 AIGC 合规元数据...")
    final_mp4 = bundle_dir / "video.mp4"
    mux_final_video(
        video_only_mp4=video_only_mp4,
        voice_wav=voice_wav,
        bgm_wav=bgm_wav,
        final_mp4=final_mp4,
        episode=episode,
    )
    meta_path = write_publish_bundle(
        out_dir=bundle_dir,
        episode=episode,
        final_mp4=final_mp4,
        cover_jpg=cover_jpg,
        srt_path=srt_path,
        duration=total_duration,
        tts_engines=all_engines,
        render_mode=actual_mode,
    )

    if not args.keep_temp and temp_dir.exists():
        shutil.rmtree(temp_dir)
    if art_dir.exists() and not any(art_dir.iterdir()):
        art_dir.rmdir()
    if clips_dir.exists() and not any(clips_dir.iterdir()):
        clips_dir.rmdir()

    elapsed = time.perf_counter() - t0
    size_mb = final_mp4.stat().st_size / (1024 * 1024)
    print("\n" + "=" * 64)
    print(f"✅ 动物城儿童动画成品生成完成！耗时 {elapsed:.1f}s [模式: {actual_mode}]")
    print(f"   课程主题: 《{episode.lesson_topic}》")
    print(f"   视频成品: {final_mp4.resolve()} ({size_mb:.2f} MB, {total_duration:.1f}s)")
    print(f"   封面图片: {cover_jpg.resolve()}")
    print(f"   提示词表: {prompt_sheet.resolve()}")
    print(f"   发布配置: {meta_path.resolve()}")
    print("=" * 64)

    if args.upload_douyin:
        print("\n🚀 正在自动衔接本机抖音创作者后台上传流程...")
        from uploader.douyin_uploader import upload_bundle

        return upload_bundle(
            bundle_dir=bundle_dir,
            account=args.account,
            channel=args.chrome_channel,
            cdp_url=args.cdp_url,
            draft_mode=args.draft or (not args.auto_confirm and not args.schedule),
            schedule_str=args.schedule,
            auto_confirm=args.auto_confirm,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
