from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from playwright.sync_api import sync_playwright

from .schema import StoryEpisodeSpec
from .tts_engine import SceneAudioResult

WIDTH = 1080
HEIGHT = 1920
FPS = 30
STAGE_HTML = Path(__file__).resolve().parent / "puppet_stage.html"


def _file_to_data_uri(path: Optional[Path]) -> str:
    if path is None or not path.exists():
        return ""
    ext = path.suffix.lower().lstrip(".") or "jpeg"
    if ext == "jpg":
        ext = "jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{ext};base64,{b64}"


def build_timeline_payload(
    episode: StoryEpisodeSpec,
    audio_results: List[SceneAudioResult],
    scene_images: Optional[Dict[str, Path]] = None,
    cover_image: Optional[Path] = None,
) -> Dict:
    """Build deterministic timeline JSON with embedded painted ink-wash backdrops."""
    scenes_payload = []
    cursor = 0.0
    for scene, aud in zip(episode.scenes, audio_results):
        img_path = (scene_images or {}).get(scene.id)
        scenes_payload.append(
            {
                "spec": {
                    "id": scene.id,
                    "chapter_tag": scene.chapter_tag,
                    "animation_type": scene.animation_type,
                    "image_url": _file_to_data_uri(img_path),
                    "layout": scene.layout,
                    "atmosphere": scene.atmosphere,
                    "mood": scene.mood,
                    "accent_color": scene.accent_color,
                    "overlay": scene.overlay,
                },
                "start": round(cursor, 4),
                "duration": round(aud.duration, 4),
                "captions": [
                    {"text": c.text, "start": round(c.start, 4), "end": round(c.end, 4)}
                    for c in aud.captions
                ],
            }
        )
        cursor += aud.duration
    return {
        "episode": {
            "slug": episode.slug,
            "series_tag": episode.series_tag,
            "story_name": episode.story_name,
            "seal_text": episode.seal_text,
            "title": episode.title,
            "cover_title": episode.cover_title,
            "cover_subtitle": episode.cover_subtitle,
            "cover_badge": episode.cover_badge,
            "cover_image_url": _file_to_data_uri(cover_image),
        },
        "total_duration": round(cursor, 4),
        "scenes": scenes_payload,
    }


class PuppetVideoRenderer:
    """Renders 1080x1920 30fps hybrid Painted Ink-Wash + Multi-Layer 2.5D & Battle FX animation
    via Playwright headless Chromium + HTML5 Canvas 2D piped directly into FFmpeg."""

    def __init__(self, episode: StoryEpisodeSpec) -> None:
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
            mid_f = int(round((sc["start"] + sc["duration"] * 0.45) * FPS))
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

            # Render high-CTR cover with live candle glow & ink framing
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
                        print(f"      - 水墨动态渲染进度: {f_idx}/{total_frames} 帧 ({pct:.0f}%)")
            finally:
                proc.stdin.close()
                rc = proc.wait()
                browser.close()
                if rc != 0:
                    raise RuntimeError(f"FFmpeg animated video encoding failed with exit code {rc}")
