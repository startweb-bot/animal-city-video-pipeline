from __future__ import annotations

import base64
import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

from .schema import AnimalEpisodeSpec, build_consistent_pixar_prompt

REPO_ROOT = Path(__file__).resolve().parent.parent


def _find_local_image(episode: AnimalEpisodeSpec, image_ref: str, scene_id: str) -> Optional[Path]:
    candidates = []
    if image_ref:
        candidates += [
            Path(image_ref),
            REPO_ROOT / image_ref,
            REPO_ROOT / "assets" / episode.slug / "keyframes" / image_ref,
            REPO_ROOT / "assets" / episode.slug / image_ref,
        ]
    for ext in ("jpg", "jpeg", "png", "webp"):
        candidates.append(REPO_ROOT / "assets" / episode.slug / "keyframes" / f"{scene_id}.{ext}")
    for c in candidates:
        if c.exists() and c.is_file():
            return c.resolve()
    return None


def _call_openai_compatible_image_api(
    prompt: str,
    out_path: Path,
    api_key: str,
    base_url: str,
    model: str,
    size: str = "768x1344",
) -> Path:
    """Call an OpenAI-compatible /images/generations API (SiliconFlow FLUX/Kolors,
    Volcengine Ark Doubao Seedream, OpenAI gpt-image-1, etc.)."""
    endpoint = f"{base_url.rstrip('/')}/images/generations"
    payload = {
        "model": model,
        "prompt": prompt,
        "size": size,
        "n": 1,
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    item = (body.get("data") or body.get("images") or [None])[0]
    if not item:
        raise RuntimeError(f"Image API returned unexpected payload: {list(body.keys())}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if item.get("b64_json"):
        out_path.write_bytes(base64.b64decode(item["b64_json"]))
        return out_path
    if item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=120) as img_resp:
            out_path.write_bytes(img_resp.read())
        return out_path
    raise RuntimeError("Image API response contained neither b64_json nor url.")


def resolve_pixar_keyframes(
    episode: AnimalEpisodeSpec,
    cast_bible: Dict[str, Any],
    out_art_dir: Path,
    force_regenerate: bool = False,
) -> Dict[str, Path]:
    """Resolve or generate consistent 3D Pixar 9:16 keyframes for each scene.

    Priority:
      1. Curated / user-dropped local keyframe in assets/<slug>/keyframes/<scene_id>.jpg|png
      2. Cached generated image in out_art_dir/<scene_id>.jpg
      3. Online Image Generation API (IMAGE_API_KEY + IMAGE_BASE_URL + IMAGE_MODEL)
         e.g. Volcengine Seedream / SiliconFlow FLUX / OpenAI gpt-image-1
    Returns a dict of available scene_id -> Path (missing scenes can fall back to cartoon_preview stage).
    """
    out_art_dir.mkdir(parents=True, exist_ok=True)
    api_key = os.getenv("IMAGE_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    base_url = os.getenv("IMAGE_BASE_URL") or "https://api.siliconflow.cn/v1"
    model = os.getenv("IMAGE_MODEL") or "black-forest-labs/FLUX.1-schnell"
    size = os.getenv("IMAGE_SIZE") or "768x1344"

    resolved: Dict[str, Path] = {}
    for scene in episode.scenes:
        if not force_regenerate:
            local = _find_local_image(episode, scene.image_file, scene.id)
            if local:
                resolved[scene.id] = local
                print(f"      - {scene.id}: 使用本地 3D 分镜首帧 [{local.name}]")
                continue

        cached = out_art_dir / f"{scene.id}.jpg"
        if cached.exists() and not force_regenerate:
            resolved[scene.id] = cached
            print(f"      - {scene.id}: 复用已生成 3D 分镜图 [{cached.name}]")
            continue

        if api_key:
            full_prompt = build_consistent_pixar_prompt(scene, cast_bible)
            try:
                _call_openai_compatible_image_api(
                    prompt=full_prompt,
                    out_path=cached,
                    api_key=api_key,
                    base_url=base_url,
                    model=model,
                    size=size,
                )
                resolved[scene.id] = cached
                print(f"      - {scene.id}: 3D 皮克斯分镜图生成成功 [{model}]")
            except Exception as exc:
                print(f"      - {scene.id}: 绘图 API 调用失败 ({exc})")

    return resolved
