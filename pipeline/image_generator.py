from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import urllib.request
from pathlib import Path
from typing import Dict, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .schema import StoryEpisodeSpec, StorySceneSpec

REPO_ROOT = Path(__file__).resolve().parent.parent


def _resolve_existing_image(episode: StoryEpisodeSpec, image_ref: str) -> Optional[Path]:
    if not image_ref:
        return None
    candidates = [
        Path(image_ref),
        REPO_ROOT / image_ref,
        REPO_ROOT / "assets" / episode.slug / image_ref,
    ]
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
    """Call an OpenAI-compatible /images/generations endpoint (SiliconFlow FLUX/Kolors,
    OpenAI gpt-image-1 / dall-e-3, Doubao/Volcengine, etc.) and save the resulting image."""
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

    item = None
    if "data" in body and body["data"]:
        item = body["data"][0]
    elif "images" in body and body["images"]:
        item = body["images"][0]
    if not item:
        raise RuntimeError(f"Image API returned unexpected response: {list(body.keys())}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if "b64_json" in item and item["b64_json"]:
        out_path.write_bytes(base64.b64decode(item["b64_json"]))
        return out_path
    if "url" in item and item["url"]:
        with urllib.request.urlopen(item["url"], timeout=120) as img_resp:
            out_path.write_bytes(img_resp.read())
        return out_path
    raise RuntimeError("Image API response contained neither b64_json nor url.")


def generate_procedural_ink_wash(
    seed_key: str,
    out_path: Path,
    mood: str = "mystery",
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Atmospheric Neo-Chinese ink-wash mountain/moon/lantern backdrop fallback.
    Ensures the pipeline can render handsome guofeng storyboards even completely offline
    when no IMAGE_API_KEY is configured and no pre-rendered art exists for a brand-new topic."""
    h = int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(h)

    y_g = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x_g = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    # Deep midnight ink-wash gradient with subtle xuan paper grain
    if mood == "climax":
        r = 16.0 + 26.0 * (1.0 - y_g) + 18.0 * np.exp(-((x_g - 0.5) ** 2 + (y_g - 0.45) ** 2) / 0.08)
        g = 14.0 + 16.0 * (1.0 - y_g)
        b = 22.0 + 24.0 * y_g
    elif mood == "solemn":
        r = 14.0 + 18.0 * (1.0 - y_g)
        g = 24.0 + 24.0 * (1.0 - y_g)
        b = 30.0 + 28.0 * (1.0 - y_g)
    else:
        r = 10.0 + 14.0 * (1.0 - y_g)
        g = 20.0 + 26.0 * (1.0 - y_g)
        b = 28.0 + 34.0 * (1.0 - y_g)

    # Subtle fibrous xuan rice paper grain
    grain = rng.normal(0.0, 4.2, size=(height // 2, width // 2)).astype(np.float32)
    grain_img = Image.fromarray(np.clip(grain + 128, 0, 255).astype(np.uint8)).resize(
        (width, height), Image.Resampling.BILINEAR
    )
    grain_arr = (np.asarray(grain_img, dtype=np.float32) - 128.0) * 0.65

    arr = np.stack(
        [
            np.clip(r + grain_arr, 0, 255),
            np.clip(g + grain_arr, 0, 255),
            np.clip(b + grain_arr, 0, 255),
        ],
        axis=-1,
    ).astype(np.uint8)
    canvas = Image.fromarray(arr, mode="RGB").convert("RGBA")

    # Pale cyan-ivory moon + misty halo
    moon_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    md = ImageDraw.Draw(moon_layer)
    mx = int(width * (0.28 + 0.44 * float(rng.random())))
    my = int(height * (0.16 + 0.10 * float(rng.random())))
    mr = int(66 + 26 * float(rng.random()))
    md.ellipse([mx - mr * 3, my - mr * 3, mx + mr * 3, my + mr * 3], fill=(132, 198, 206, 48))
    md.ellipse([mx - mr * 2, my - mr * 2, mx + mr * 2, my + mr * 2], fill=(176, 224, 226, 75))
    moon_layer = moon_layer.filter(ImageFilter.GaussianBlur(radius=38))
    canvas = Image.alpha_composite(canvas, moon_layer)

    moon_disc = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    mdd = ImageDraw.Draw(moon_disc)
    mdd.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(224, 240, 238, 225))
    if mood == "solemn":
        # Crescent moon cut-out
        mdd.ellipse([mx - int(mr * 0.55), my - int(mr * 1.05), mx + int(mr * 1.25), my + int(mr * 0.75)], fill=(18, 30, 38, 235))
    moon_disc = moon_disc.filter(ImageFilter.GaussianBlur(radius=2))
    canvas = Image.alpha_composite(canvas, moon_disc)

    # Layered Chinese ink-wash mountain silhouettes
    xs = np.linspace(0, width, 160)
    layer_specs = [
        (0.50, 95, (24, 38, 44, 150), 6),
        (0.62, 115, (15, 24, 30, 195), 3),
        (0.75, 130, (8, 13, 18, 235), 1),
    ]
    for idx_l, (base_y_ratio, amp, color, blur_r) in enumerate(layer_specs):
        mlayer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        d = ImageDraw.Draw(mlayer)
        p1, p2, p3 = float(rng.uniform(0, 6.28)), float(rng.uniform(0, 6.28)), float(rng.uniform(0, 6.28))
        pts = [(0, height)]
        for xv in xs:
            nx = xv / width
            yv = (
                height * base_y_ratio
                + amp * 0.55 * math.sin(nx * 5.2 + p1)
                + amp * 0.30 * math.sin(nx * 11.7 + p2)
                + amp * 0.15 * math.cos(nx * 23.0 + p3)
            )
            pts.append((float(xv), float(yv)))
        pts.append((width, height))
        d.polygon(pts, fill=color)
        if blur_r > 1:
            mlayer = mlayer.filter(ImageFilter.GaussianBlur(radius=blur_r))
        canvas = Image.alpha_composite(canvas, mlayer)

        # Mist ribbon between ridges
        mist = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        mdraw = ImageDraw.Draw(mist)
        my_band = int(height * (base_y_ratio + 0.08))
        mdraw.ellipse([-180, my_band - 90, width + 180, my_band + 120], fill=(162, 204, 206, 28 + idx_l * 6))
        mist = mist.filter(ImageFilter.GaussianBlur(radius=54))
        canvas = Image.alpha_composite(canvas, mist)

    # Warm vermilion lantern / candle glow accent
    lantern = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lantern)
    lx = int(width * (0.35 + 0.30 * float(rng.random())))
    ly = int(height * 0.64)
    ld.ellipse([lx - 180, ly - 180, lx + 180, ly + 180], fill=(214, 68, 48, 80))
    ld.ellipse([lx - 70, ly - 70, lx + 70, ly + 70], fill=(248, 146, 78, 120))
    lantern = lantern.filter(ImageFilter.GaussianBlur(radius=46))
    canvas = Image.alpha_composite(canvas, lantern)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, quality=94)
    return out_path


def resolve_scene_images(
    episode: StoryEpisodeSpec,
    out_art_dir: Path,
    force_regenerate: bool = False,
    offline_art: bool = False,
) -> Dict[str, Path]:
    """Ensure every scene in the episode has a ready-to-render 9:16 artwork file.

    Priority order:
      1. Pre-generated / curated local artwork specified in scene.image_file (unless force_regenerate=True)
      2. Cached generated artwork in out_art_dir/<scene.id>.jpg
      3. AI image generation via OpenAI-compatible Images API (IMAGE_API_KEY / IMAGE_BASE_URL / IMAGE_MODEL)
      4. Procedural Neo-Chinese ink-wash mountain/moon/lantern artwork fallback
    """
    out_art_dir.mkdir(parents=True, exist_ok=True)
    api_key = os.getenv("IMAGE_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    base_url = os.getenv("IMAGE_BASE_URL") or "https://api.siliconflow.cn/v1"
    model = os.getenv("IMAGE_MODEL") or "black-forest-labs/FLUX.1-schnell"
    size = os.getenv("IMAGE_SIZE") or "768x1344"

    resolved: Dict[str, Path] = {}
    for scene in episode.scenes:
        if not force_regenerate:
            local = _resolve_existing_image(episode, scene.image_file)
            if local is not None:
                resolved[scene.id] = local
                print(f"      - {scene.id}: 使用本地国风插画 [{local.name}]")
                continue

        cached = out_art_dir / f"{scene.id}.jpg"
        if cached.exists() and not force_regenerate:
            resolved[scene.id] = cached
            print(f"      - {scene.id}: 复用已生成分镜画 [{cached.name}]")
            continue

        full_prompt = f"{episode.art_style_prompt} {scene.image_prompt}".strip()
        if api_key and not offline_art and scene.image_prompt:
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
                print(f"      - {scene.id}: AI 绘图 API 生成成功 [{model}]")
                continue
            except Exception as exc:
                print(f"      - {scene.id}: AI 绘图 API 调用失败 ({exc})，自动回退水墨程序化绘景")

        generate_procedural_ink_wash(
            seed_key=f"{episode.slug}:{scene.id}:{scene.chapter_tag}",
            out_path=cached,
            mood=scene.mood,
        )
        resolved[scene.id] = cached
        print(f"      - {scene.id}: 使用内置新中式水墨程序化绘景 [offline-ink]")

    return resolved


def resolve_cover_image(episode: StoryEpisodeSpec, scene_images: Dict[str, Path]) -> Path:
    """Resolve the hero illustration for the 9:16 Douyin cover."""
    if episode.cover_image:
        if episode.cover_image in scene_images:
            return scene_images[episode.cover_image]
        local = _resolve_existing_image(episode, episode.cover_image)
        if local is not None:
            return local
    # Fallback: prefer a climax scene if present, else first scene
    for scene in episode.scenes:
        if scene.mood == "climax" and scene.id in scene_images:
            return scene_images[scene.id]
    first_id = episode.scenes[0].id
    return scene_images[first_id]
