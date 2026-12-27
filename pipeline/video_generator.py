from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from .schema import AnimalEpisodeSpec
from .tts_engine import SceneAudioResult

REPO_ROOT = Path(__file__).resolve().parent.parent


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


def find_local_clip(episode: AnimalEpisodeSpec, clip_ref: str, scene_id: str) -> Optional[Path]:
    """Allow creators to drop AI-generated MP4 clips from 即梦 / 可灵 web UI directly into
    assets/<slug>/clips/<scene_id>.mp4 for automatic multi-voice dubbing, subtitles & Douyin packaging."""
    candidates = []
    if clip_ref:
        candidates += [
            Path(clip_ref),
            REPO_ROOT / clip_ref,
            REPO_ROOT / "assets" / episode.slug / "clips" / clip_ref,
        ]
    candidates.append(REPO_ROOT / "assets" / episode.slug / "clips" / f"{scene_id}.mp4")
    for c in candidates:
        if c.exists() and c.is_file() and c.stat().st_size > 10_000:
            return c.resolve()
    return None


def _generate_clip_volcengine(
    image_path: Path, prompt: str, out_mp4: Path, api_key: str, base_url: str, model: str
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
        raise RuntimeError(f"Volcengine Seedance submit failed: {res}")

    for _ in range(120):
        time.sleep(4)
        st = _http_json(f"{tasks_url}/{task_id}", None, api_key=api_key, method="GET")
        status = str(st.get("status", "")).lower()
        if status in ("succeeded", "completed"):
            vid_url = (st.get("content") or {}).get("video_url")
            if vid_url:
                return _download_file(vid_url, out_mp4)
            raise RuntimeError(f"Seedance task succeeded without video_url: {st}")
        if status in ("failed", "cancelled", "expired"):
            raise RuntimeError(f"Seedance I2V failed: {st}")
    raise TimeoutError("Seedance I2V timed out")


def _generate_clip_kling(
    image_path: Path, prompt: str, out_mp4: Path, api_key: str, base_url: str, model: str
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


def _generate_clip_siliconflow(
    image_path: Path, prompt: str, out_mp4: Path, api_key: str, base_url: str, model: str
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
    raise TimeoutError("SiliconFlow I2V timed out")


def is_i2v_configured() -> bool:
    return bool(os.getenv("VIDEO_API_KEY", "").strip())


def resolve_ai_video_clips(
    episode: AnimalEpisodeSpec,
    scene_images: Dict[str, Path],
    out_clips_dir: Path,
) -> Dict[str, Path]:
    """Resolve local AI video clips OR call configured AI Video API (Volcengine Seedance / Kling / Wan2.1)."""
    out_clips_dir.mkdir(parents=True, exist_ok=True)
    api_key = os.getenv("VIDEO_API_KEY", "").strip()
    provider = os.getenv("VIDEO_API_PROVIDER", "volcengine").strip().lower()
    defaults = {
        "volcengine": ("https://ark.cn-beijing.volces.com/api/v3", "doubao-seedance-1-0-pro-250528"),
        "kling": ("https://api.klingai.com/v1", "kling-v1-6"),
        "siliconflow": ("https://api.siliconflow.cn/v1", "Wan-AI/Wan2.1-I2V-14B-720P"),
    }
    def_url, def_model = defaults.get(provider, defaults["volcengine"])
    base_url = os.getenv("VIDEO_API_BASE_URL") or def_url
    model = os.getenv("VIDEO_MODEL") or def_model

    clips: Dict[str, Path] = {}
    for scene in episode.scenes:
        local_clip = find_local_clip(episode, scene.clip_file, scene.id)
        if local_clip:
            clips[scene.id] = local_clip
            print(f"      - {scene.id}: 导入本地 AI 视频镜头 [{local_clip.name}]")
            continue

        cached = out_clips_dir / f"{scene.id}.mp4"
        if cached.exists() and cached.stat().st_size > 10_000:
            clips[scene.id] = cached
            print(f"      - {scene.id}: 复用已生成 AI 视频片段 [{cached.name}]")
            continue

        if not api_key or scene.id not in scene_images:
            continue

        motion = scene.motion_prompt or scene.image_prompt or "Cute 3D Pixar animated animals smiling and talking gently"
        prompt = f"3D Pixar Disney animated film style, smooth expressive character animation, bright sunny daylight. {motion}"
        print(f"      - {scene.id}: 正在调用 {provider} ({model}) 生成 3D 动物城动画片段...")
        if provider == "kling":
            _generate_clip_kling(scene_images[scene.id], prompt, cached, api_key, base_url, model)
        elif provider == "siliconflow":
            _generate_clip_siliconflow(scene_images[scene.id], prompt, cached, api_key, base_url, model)
        else:
            _generate_clip_volcengine(scene_images[scene.id], prompt, cached, api_key, base_url, model)
        clips[scene.id] = cached

    return clips


def compose_ai_video_stream(
    episode: AnimalEpisodeSpec,
    audio_results: List[SceneAudioResult],
    scene_clips: Dict[str, Path],
    srt_path: Path,
    out_video_mp4: Path,
) -> Path:
    """Normalize, time-fit, concatenate AI video clips to 1080x1920 30fps and burn colorful kid-friendly subtitles."""
    tmp_dir = out_video_mp4.parent / "ai_clips_norm"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    norm_files: List[Path] = []

    for scene, aud in zip(episode.scenes, audio_results):
        src = scene_clips[scene.id]
        dst = tmp_dir / f"{scene.id}_norm.mp4"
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

    escaped_srt = str(srt_path.resolve()).replace("\\", "/").replace(":", "\\:")
    style = (
        "FontName=Noto Sans CJK SC,FontSize=16,Bold=1,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H0026364D,BackColour=&HB016253A,BorderStyle=3,Outline=2,Shadow=0,"
        "Alignment=2,MarginV=72,MarginL=28,MarginR=44"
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
