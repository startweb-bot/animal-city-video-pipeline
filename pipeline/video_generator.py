from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from .schema import StoryEpisodeSpec, StorySceneSpec
from .tts_engine import SceneAudioResult


def _encode_image_data_uri(image_path: Path) -> str:
    ext = image_path.suffix.lower().lstrip(".") or "jpeg"
    if ext == "jpg":
        ext = "jpeg"
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:image/{ext};base64,{b64}"


def _http_json(url: str, payload: Optional[Dict], api_key: str, method: str = "POST") -> Dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method=method,
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_file(url: str, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=180) as resp:
        out_path.write_bytes(resp.read())
    return out_path


def _generate_clip_siliconflow(
    image_path: Path,
    prompt: str,
    out_mp4: Path,
    api_key: str,
    base_url: str,
    model: str,
) -> Path:
    """SiliconFlow Wan2.1 Image-to-Video API (/v1/video/submit -> /v1/video/status)."""
    submit_url = f"{base_url.rstrip('/')}/video/submit"
    status_url = f"{base_url.rstrip('/')}/video/status"
    res = _http_json(
        submit_url,
        {
            "model": model,
            "prompt": prompt,
            "image": _encode_image_data_uri(image_path),
            "image_size": "720x1280",
        },
        api_key=api_key,
    )
    request_id = res.get("requestId") or res.get("id")
    if not request_id:
        raise RuntimeError(f"SiliconFlow submit returned unexpected payload: {res}")

    for _ in range(120):
        time.sleep(4)
        st = _http_json(status_url, {"requestId": request_id}, api_key=api_key)
        status = str(st.get("status", "")).lower()
        if status in ("succeed", "succeeded", "completed"):
            vids = (st.get("results") or {}).get("videos") or []
            if vids and vids[0].get("url"):
                return _download_file(vids[0]["url"], out_mp4)
            raise RuntimeError(f"SiliconFlow completed without video URL: {st}")
        if status in ("failed", "error"):
            raise RuntimeError(f"SiliconFlow I2V failed: {st}")
    raise TimeoutError("SiliconFlow I2V timed out after 8 minutes")


def _generate_clip_volcengine(
    image_path: Path,
    prompt: str,
    out_mp4: Path,
    api_key: str,
    base_url: str,
    model: str,
) -> Path:
    """Volcengine Ark / 即梦 Seedance I2V API (/api/v3/contents/generations/tasks)."""
    tasks_url = f"{base_url.rstrip('/')}/contents/generations/tasks"
    res = _http_json(
        tasks_url,
        {
            "model": model,
            "content": [
                {"type": "text", "text": f"{prompt} --ratio 9:16 --dur 5"},
                {"type": "image_url", "image_url": {"url": _encode_image_data_uri(image_path)}},
            ],
        },
        api_key=api_key,
    )
    task_id = res.get("id")
    if not task_id:
        raise RuntimeError(f"Volcengine I2V submit failed: {res}")

    for _ in range(120):
        time.sleep(4)
        st = _http_json(f"{tasks_url}/{task_id}", None, api_key=api_key, method="GET")
        status = str(st.get("status", "")).lower()
        if status in ("succeeded", "completed"):
            vid_url = (st.get("content") or {}).get("video_url")
            if vid_url:
                return _download_file(vid_url, out_mp4)
            raise RuntimeError(f"Volcengine task succeeded without video_url: {st}")
        if status in ("failed", "cancelled", "expired"):
            raise RuntimeError(f"Volcengine I2V failed: {st}")
    raise TimeoutError("Volcengine I2V timed out")


def _generate_clip_kling(
    image_path: Path,
    prompt: str,
    out_mp4: Path,
    api_key: str,
    base_url: str,
    model: str,
) -> Path:
    """Kling AI (可灵) Image-to-Video REST API (/v1/videos/image2video)."""
    endpoint = f"{base_url.rstrip('/')}/videos/image2video"
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    res = _http_json(
        endpoint,
        {
            "model_name": model,
            "image": b64,
            "prompt": prompt,
            "duration": "5",
            "aspect_ratio": "9:16",
            "mode": "std",
        },
        api_key=api_key,
    )
    task_id = (res.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError(f"Kling submit returned unexpected payload: {res}")

    for _ in range(120):
        time.sleep(5)
        st = _http_json(f"{endpoint}/{task_id}", None, api_key=api_key, method="GET")
        data = st.get("data") or {}
        status = str(data.get("task_status", "")).lower()
        if status == "succeed":
            vids = (data.get("task_result") or {}).get("videos") or []
            if vids and vids[0].get("url"):
                return _download_file(vids[0]["url"], out_mp4)
            raise RuntimeError(f"Kling succeeded without video URL: {st}")
        if status == "failed":
            raise RuntimeError(f"Kling I2V failed: {st}")
    raise TimeoutError("Kling I2V timed out")


def is_i2v_configured() -> bool:
    return bool(os.getenv("VIDEO_API_KEY", "").strip())


def generate_i2v_scene_clips(
    episode: StoryEpisodeSpec,
    scene_images: Dict[str, Path],
    out_clips_dir: Path,
) -> Dict[str, Path]:
    """Generate real AI video clips for each scene via configured I2V provider.

    Supported env vars:
      VIDEO_API_KEY       - Required bearer token for the I2V service
      VIDEO_API_PROVIDER  - siliconflow (default) | volcengine | kling
      VIDEO_API_BASE_URL  - Optional custom base URL
      VIDEO_MODEL         - Optional model name override
    """
    api_key = os.getenv("VIDEO_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未检测到 VIDEO_API_KEY，无法调用 AI 图生视频 API。")

    provider = os.getenv("VIDEO_API_PROVIDER", "siliconflow").strip().lower()
    defaults = {
        "siliconflow": ("https://api.siliconflow.cn/v1", "Wan-AI/Wan2.1-I2V-14B-720P"),
        "volcengine": ("https://ark.cn-beijing.volces.com/api/v3", "doubao-seedance-1-0-pro-250528"),
        "kling": ("https://api.klingai.com/v1", "kling-v1-6"),
    }
    def_url, def_model = defaults.get(provider, defaults["siliconflow"])
    base_url = os.getenv("VIDEO_API_BASE_URL") or def_url
    model = os.getenv("VIDEO_MODEL") or def_model

    out_clips_dir.mkdir(parents=True, exist_ok=True)
    clips: Dict[str, Path] = {}
    for scene in episode.scenes:
        out_mp4 = out_clips_dir / f"{scene.id}.mp4"
        if out_mp4.exists() and out_mp4.stat().st_size > 10_000:
            clips[scene.id] = out_mp4
            print(f"      - {scene.id}: 复用已生成 AI 视频片段 [{out_mp4.name}]")
            continue

        motion = scene.motion_prompt or scene.image_prompt or scene.narration
        prompt = f"Neo-Chinese dark supernatural ink-wash animation, fluid cinematic motion. {motion}"
        src_img = scene_images[scene.id]
        print(f"      - {scene.id}: 正在调用 {provider} ({model}) 生成动态镜头...")

        if provider == "volcengine":
            _generate_clip_volcengine(src_img, prompt, out_mp4, api_key, base_url, model)
        elif provider == "kling":
            _generate_clip_kling(src_img, prompt, out_mp4, api_key, base_url, model)
        else:
            _generate_clip_siliconflow(src_img, prompt, out_mp4, api_key, base_url, model)
        clips[scene.id] = out_mp4

    return clips


def compose_i2v_video_stream(
    episode: StoryEpisodeSpec,
    audio_results: List[SceneAudioResult],
    scene_clips: Dict[str, Path],
    srt_path: Path,
    out_video_mp4: Path,
) -> Path:
    """Normalize, time-fit, concatenate AI I2V clips to 1080x1920 30fps and burn Douyin safe-zone subtitles."""
    tmp_dir = out_video_mp4.parent / "i2v_norm"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    norm_files: List[Path] = []

    for scene, aud in zip(episode.scenes, audio_results):
        src = scene_clips[scene.id]
        dst = tmp_dir / f"{scene.id}_norm.mp4"
        # Loop clip seamlessly if shorter than narration, scale+crop to 1080x1920 30fps
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-stream_loop",
                "-1",
                "-i",
                str(src),
                "-t",
                f"{aud.duration:.3f}",
                "-vf",
                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "19",
                str(dst),
            ],
            check=True,
        )
        norm_files.append(dst)

    concat_txt = tmp_dir / "clips_concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in norm_files) + "\n",
        encoding="utf-8",
    )
    raw_concat = tmp_dir / "raw_concat.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_txt),
            "-c",
            "copy",
            str(raw_concat),
        ],
        check=True,
    )

    # Burn crisp Chinese serif subtitles in Douyin safe zone
    escaped_srt = str(srt_path.resolve()).replace("\\", "/").replace(":", "\\:")
    style = (
        "FontName=Noto Serif CJK SC,FontSize=15,PrimaryColour=&H00E8F4FA,"
        "OutlineColour=&H000A0A0E,BackColour=&H990A0D12,BorderStyle=3,Outline=2,Shadow=0,"
        "Alignment=2,MarginV=68,MarginL=28,MarginR=44"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(raw_concat),
            "-vf",
            f"subtitles='{escaped_srt}':force_style='{style}'",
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
        ],
        check=True,
    )
    return out_video_mp4
