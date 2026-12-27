from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from playwright.sync_api import sync_playwright

from .schema import AnimalEpisodeSpec, build_consistent_pixar_prompt
from .tts_engine import SceneAudioResult

WIDTH = 1080
HEIGHT = 1920
FPS = 30
STAGE_HTML = Path(__file__).resolve().parent / "kids_stage.html"


def _file_to_data_uri(path: Optional[Path]) -> str:
    if path is None or not path.exists():
        return ""
    ext = path.suffix.lower().lstrip(".") or "jpeg"
    if ext == "jpg":
        ext = "jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{ext};base64,{b64}"


def build_timeline_payload(
    episode: AnimalEpisodeSpec,
    audio_results: List[SceneAudioResult],
    scene_images: Optional[Dict[str, Path]] = None,
    cover_image: Optional[Path] = None,
) -> Dict[str, Any]:
    scenes_payload = []
    cursor = 0.0
    for scene, aud in zip(episode.scenes, audio_results):
        img_path = (scene_images or {}).get(scene.id)
        scenes_payload.append(
            {
                "spec": {
                    "id": scene.id,
                    "chapter_tag": scene.chapter_tag,
                    "scene_action": scene.scene_action,
                    "characters": scene.characters,
                    "image_url": _file_to_data_uri(img_path),
                    "accent_color": scene.accent_color,
                    "overlay": scene.overlay,
                },
                "start": round(cursor, 4),
                "duration": round(aud.duration, 4),
                "captions": [
                    {
                        "speaker": c.speaker,
                        "speaker_name": c.speaker_name,
                        "badge_emoji": c.badge_emoji,
                        "badge_color": c.badge_color,
                        "text": c.text,
                        "start": round(c.start, 4),
                        "end": round(c.end, 4),
                    }
                    for c in aud.captions
                ],
            }
        )
        cursor += aud.duration

    return {
        "episode": {
            "slug": episode.slug,
            "series_tag": episode.series_tag,
            "episode_num": episode.episode_num,
            "lesson_topic": episode.lesson_topic,
            "title": episode.title,
            "cover_title": episode.cover_title,
            "cover_subtitle": episode.cover_subtitle,
            "cover_badge": episode.cover_badge,
            "safety_tips": episode.safety_tips,
            "cta_text": episode.cta_text,
            "cover_image_url": _file_to_data_uri(cover_image),
            "cover_scene_action": episode.scenes[0].scene_action if episode.scenes else "crosswalk_temptation",
        },
        "total_duration": round(cursor, 4),
        "scenes": scenes_payload,
    }


def export_ai_prompt_sheet(
    episode: AnimalEpisodeSpec, cast_bible: Dict[str, Any], out_txt: Path
) -> Path:
    """Export a clean ready-to-paste 3D Pixar prompt sheet for Jimeng (即梦) / Kling (可灵) web UIs."""
    lines = [
        f"=== 动物城儿童动画 · 3D 皮克斯分镜提示词表：《{episode.lesson_topic}》 ===",
        "说明：如需在即梦/可灵网页端手动生成电影级 3D 片段，可直接复制下方每幕的【生图提示词】与【动态运镜提示词】；",
        f"      生成 MP4 后放入 assets/{episode.slug}/clips/<scene_id>.mp4，再运行 run_pipeline.py 即可自动多角色配音+字幕封装！\n",
    ]
    for idx, sc in enumerate(episode.scenes, 1):
        full_img = build_consistent_pixar_prompt(sc, cast_bible)
        lines.append(f"【第 {idx} 幕】{sc.id} ({sc.chapter_tag})")
        lines.append(f"  出场角色: {', '.join(sc.characters)}")
        lines.append(f"  3D 首帧提示词 (Seedream / FLUX / Midjourney):\n    {full_img}")
        lines.append(f"  图生视频运镜提示词 (即梦 Seedance / 可灵 Kling / Wan2.1):\n    {sc.motion_prompt}")
        lines.append("")
    out_txt.write_text("\n".join(lines), encoding="utf-8")
    return out_txt


class AnimalCityCompositor:
    """Renders 1080x1920 30fps Animal City kids animation & cover via Playwright Chromium + FFmpeg."""

    def __init__(self, episode: AnimalEpisodeSpec) -> None:
        self.episode = episode

    def render_video_and_cover(
        self,
        audio_results: List[SceneAudioResult],
        out_video_mp4: Path,
        out_cover_jpg: Path,
        scene_images: Optional[Dict[str, Path]] = None,
        cover_image: Optional[Path] = None,
        preview_frames_dir: Optional[Path] = None,
    ) -> None:
        out_video_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_cover_jpg.parent.mkdir(parents=True, exist_ok=True)
        if preview_frames_dir:
            preview_frames_dir.mkdir(parents=True, exist_ok=True)

        timeline = build_timeline_payload(
            self.episode, audio_results, scene_images=scene_images, cover_image=cover_image
        )
        total_dur = timeline["total_duration"]
        total_frames = max(1, int(round(total_dur * FPS)))

        preview_map: Dict[int, str] = {}
        for idx, sc in enumerate(timeline["scenes"]):
            mid_f = int(round((sc["start"] + sc["duration"] * 0.42) * FPS))
            late_f = int(round((sc["start"] + sc["duration"] * 0.78) * FPS))
            preview_map[min(total_frames - 1, mid_f)] = f"{idx + 1:02d}_{sc['spec']['id']}_a.jpg"
            preview_map[min(total_frames - 1, late_f)] = f"{idx + 1:02d}_{sc['spec']['id']}_b.jpg"

        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out_video_mp4),
        ]

        stage_url = STAGE_HTML.resolve().as_uri()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
            page.goto(stage_url, wait_until="load")
            page.evaluate("async payload => await window.initStage(payload)", timeline)

            # Render high-CTR kids cover
            page.evaluate("ep => window.renderCoverFrame(ep)", timeline["episode"])
            out_cover_jpg.write_bytes(page.screenshot(type="jpeg", quality=94))

            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            assert proc.stdin is not None
            try:
                for f_idx in range(total_frames):
                    t = f_idx / FPS
                    page.evaluate("t => window.renderFrame(t)", t)
                    jpeg_bytes = page.screenshot(type="jpeg", quality=91)
                    proc.stdin.write(jpeg_bytes)

                    if preview_frames_dir and f_idx in preview_map:
                        (preview_frames_dir / preview_map[f_idx]).write_bytes(jpeg_bytes)

                    if f_idx > 0 and f_idx % 300 == 0:
                        pct = (f_idx / total_frames) * 100.0
                        print(f"      - 动物城动画渲染进度: {f_idx}/{total_frames} 帧 ({pct:.0f}%)")
            finally:
                proc.stdin.close()
                rc = proc.wait()
                browser.close()
                if rc != 0:
                    raise RuntimeError(f"FFmpeg video encoding failed with exit code {rc}")

    def render_cover_only(self, out_cover_jpg: Path, cover_image: Optional[Path] = None) -> Path:
        out_cover_jpg.parent.mkdir(parents=True, exist_ok=True)
        ep_payload = {
            "slug": self.episode.slug,
            "series_tag": self.episode.series_tag,
            "episode_num": self.episode.episode_num,
            "lesson_topic": self.episode.lesson_topic,
            "title": self.episode.title,
            "cover_title": self.episode.cover_title,
            "cover_subtitle": self.episode.cover_subtitle,
            "cover_badge": self.episode.cover_badge,
            "cover_image_url": _file_to_data_uri(cover_image),
        }
        stage_url = STAGE_HTML.resolve().as_uri()
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
            page.goto(stage_url, wait_until="load")
            page.evaluate("async payload => await window.initStage(payload)", {"episode": ep_payload, "scenes": []})
            page.evaluate("ep => window.renderCoverFrame(ep)", ep_payload)
            out_cover_jpg.write_bytes(page.screenshot(type="jpeg", quality=94))
            browser.close()
        return out_cover_jpg
