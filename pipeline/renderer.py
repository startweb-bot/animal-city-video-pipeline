from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from .schema import StoryEpisodeSpec, StorySceneSpec
from .tts_engine import CaptionSegment, SceneAudioResult

WIDTH = 1080
HEIGHT = 1920
FPS = 30

# Douyin 9:16 UI safe zone (avoids top status bar, right engagement icons, bottom caption area)
SAFE_LEFT = 64
SAFE_RIGHT = 952
SAFE_CENTER_X = (SAFE_LEFT + SAFE_RIGHT) // 2  # 508
SAFE_WIDTH = SAFE_RIGHT - SAFE_LEFT  # 888


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    s = hex_color.lstrip("#")
    if len(s) != 6:
        return (200, 62, 55)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    r, g, b = hex_to_rgb(hex_color)
    return (r, g, b, alpha)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_sine(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * t)


class FontManager:
    """Cross-platform CJK Serif (宋体), Kaiti (楷体), and Sans font resolver."""

    def __init__(self) -> None:
        self._cache: Dict[Tuple[str, int], ImageFont.FreeTypeFont] = {}
        self.serif_bold = self._find_font(
            [
                ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 2),
                ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 0),
                ("/System/Library/Fonts/Songti.ttc", 0),
                ("C:/Windows/Fonts/simsun.ttc", 0),
                ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
            ]
        )
        self.serif_reg = self._find_font(
            [
                ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 2),
                ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 0),
                ("/usr/share/fonts/truetype/arphic/uming.ttc", 0),
                ("/System/Library/Fonts/Songti.ttc", 0),
                ("C:/Windows/Fonts/simsun.ttc", 0),
                ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
            ]
        )
        self.kai = self._find_font(
            [
                ("/usr/share/fonts/truetype/arphic/ukai.ttc", 0),
                ("/System/Library/Fonts/STHeiti Medium.ttc", 0),
                ("C:/Windows/Fonts/simkai.ttf", 0),
                ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 2),
            ]
        )
        self.sans_bold = self._find_font(
            [
                ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
                ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 2),
                ("/System/Library/Fonts/PingFang.ttc", 2),
                ("C:/Windows/Fonts/msyhbd.ttc", 0),
            ]
        )

    @staticmethod
    def _find_font(candidates: List[Tuple[str, int]]) -> Tuple[Optional[str], int]:
        for path, idx in candidates:
            if Path(path).exists():
                try:
                    ImageFont.truetype(path, 28, index=idx)
                    return path, idx
                except Exception:
                    try:
                        ImageFont.truetype(path, 28, index=0)
                        return path, 0
                    except Exception:
                        continue
        return None, 0

    def get(self, style: str, size: int) -> ImageFont.FreeTypeFont:
        key = (style, size)
        if key in self._cache:
            return self._cache[key]
        mapping = {
            "serif_bold": self.serif_bold,
            "serif": self.serif_reg,
            "kai": self.kai,
            "sans_bold": self.sans_bold,
        }
        path, idx = mapping.get(style, self.serif_bold)
        font = ImageFont.truetype(path, size, index=idx) if path else ImageFont.load_default()
        self._cache[key] = font
        return font


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> Tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def _draw_text_shadow(
    draw: ImageDraw.ImageDraw,
    pos: Tuple[float, float],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int, int],
    shadow_alpha: int = 210,
    offset: int = 3,
) -> None:
    x, y = pos
    draw.text((x + offset, y + offset), text, font=font, fill=(6, 8, 12, shadow_alpha))
    draw.text((x - 1, y - 1), text, font=font, fill=(6, 8, 12, shadow_alpha // 2))
    draw.text((x, y), text, font=font, fill=fill)


def _wrap_chinese_lines(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int
) -> List[str]:
    lines: List[str] = []
    for raw_line in text.split("\n"):
        cur = ""
        for ch in raw_line:
            cand = cur + ch
            w, _ = _text_size(draw, cand, font)
            if w > max_width and cur:
                lines.append(cur)
                cur = ch
            else:
                cur = cand
        if cur:
            lines.append(cur)
    return lines


def _build_vignette_overlay() -> Image.Image:
    """Pre-compute cinematic dark ink top/bottom/edge vignette for 1080x1920."""
    y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]

    # Radial edge darkening
    dx = (x - 0.5) * 1.9
    dy = (y - 0.48) * 1.35
    rad = np.clip(np.sqrt(dx * dx + dy * dy) - 0.52, 0.0, 1.0)
    alpha = (rad ** 1.6) * 165.0

    # Top header readability band
    top_band = np.clip((0.20 - y) / 0.20, 0.0, 1.0) ** 1.4 * 145.0
    # Bottom subtitle & Douyin UI safety band
    bot_band = np.clip((y - 0.64) / 0.36, 0.0, 1.0) ** 1.35 * 205.0

    total_a = np.clip(np.maximum(alpha, np.maximum(top_band, bot_band)), 0, 225).astype(np.uint8)
    rgba = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
    rgba[..., 0] = 7
    rgba[..., 1] = 10
    rgba[..., 2] = 14
    rgba[..., 3] = total_a
    return Image.fromarray(rgba, mode="RGBA")


def _build_mist_sprite(width: int = 1600, height: int = 440, seed: int = 11) -> Image.Image:
    """Pre-render a soft drifting ink-mist ribbon sprite."""
    rng = random.Random(seed)
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for _ in range(18):
        cx = rng.randint(100, width - 100)
        cy = rng.randint(100, height - 100)
        rx = rng.randint(140, 320)
        ry = rng.randint(55, 130)
        a = rng.randint(14, 34)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(176, 212, 214, a))
    return img.filter(ImageFilter.GaussianBlur(radius=46))


def _apply_color_grade(img: Image.Image, grade: str) -> Image.Image:
    """Apply subtle cinematic Neo-Chinese mood color grading to a scene's base artwork."""
    if grade == "default":
        return ImageEnhance.Contrast(img).enhance(1.04)

    arr = np.asarray(img, dtype=np.float32)
    if grade == "ghostly_cyan":
        # Cooler haunted moonlight teal tint with slightly deeper contrast
        arr[..., 0] = np.clip(arr[..., 0] * 0.80, 0, 255)
        arr[..., 1] = np.clip(arr[..., 1] * 1.04 + 5.0, 0, 255)
        arr[..., 2] = np.clip(arr[..., 2] * 1.15 + 10.0, 0, 255)
    elif grade == "crimson_tension":
        # Dramatic dark ink with heightened crimson-gold energy
        arr[..., 0] = np.clip(arr[..., 0] * 1.16 + 8.0, 0, 255)
        arr[..., 1] = np.clip(arr[..., 1] * 0.88, 0, 255)
        arr[..., 2] = np.clip(arr[..., 2] * 0.86, 0, 255)
    elif grade == "dawn_mist":
        # Slightly lifted misty indigo-jade dawn tones
        arr[..., 0] = np.clip(arr[..., 0] * 0.94 + 6.0, 0, 255)
        arr[..., 1] = np.clip(arr[..., 1] * 1.02 + 8.0, 0, 255)
        arr[..., 2] = np.clip(arr[..., 2] * 1.06 + 10.0, 0, 255)

    out = Image.fromarray(arr.astype(np.uint8), mode="RGB")
    return ImageEnhance.Contrast(out).enhance(1.06)


def _prepare_scene_canvas(image_path: Path, focus_box: List[float], color_grade: str) -> Image.Image:
    """Load artwork, crop to optional normalized focus_box preserving 9:16 ratio,
    apply color grade, and upscale to 1320x2346 overscan canvas for silky Ken Burns motion."""
    img = Image.open(image_path).convert("RGB")
    iw, ih = img.size

    if len(focus_box) == 4 and focus_box != [0.0, 0.0, 1.0, 1.0]:
        x0 = max(0.0, min(0.95, float(focus_box[0])))
        y0 = max(0.0, min(0.95, float(focus_box[1])))
        x1 = max(x0 + 0.05, min(1.0, float(focus_box[2])))
        y1 = max(y0 + 0.05, min(1.0, float(focus_box[3])))
        img = img.crop((int(x0 * iw), int(y0 * ih), int(x1 * iw), int(y1 * ih)))
        iw, ih = img.size

    # Fit-cover crop to exact 9:16 aspect ratio
    target_ar = WIDTH / HEIGHT
    cur_ar = iw / ih
    if cur_ar > target_ar:
        new_w = int(ih * target_ar)
        left = (iw - new_w) // 2
        img = img.crop((left, 0, left + new_w, ih))
    elif cur_ar < target_ar:
        new_h = int(iw / target_ar)
        top = (ih - new_h) // 2
        img = img.crop((0, top, iw, top + new_h))

    # Overscan 1.24x for smooth Ken Burns panning/zooming without upscaling blur
    overscan_w = int(WIDTH * 1.24)
    overscan_h = int(HEIGHT * 1.24)
    img = img.resize((overscan_w, overscan_h), Image.Resampling.LANCZOS)
    return _apply_color_grade(img, color_grade)


def _sample_ken_burns(
    canvas: Image.Image, camera: str, progress: float, shake_px: Tuple[float, float] = (0.0, 0.0)
) -> Image.Image:
    """Extract a 1080x1920 viewport from the overscanned canvas using smooth camera motion."""
    cw, ch = canvas.size
    p = ease_in_out_sine(progress)
    lin_p = max(0.0, min(1.0, progress))

    if camera == "zoom_in":
        zoom = 1.02 + 0.14 * lin_p
        cx, cy = 0.50, 0.49 - 0.02 * p
    elif camera == "zoom_out":
        zoom = 1.16 - 0.13 * lin_p
        cx, cy = 0.50, 0.50
    elif camera == "pan_left":
        zoom = 1.12
        cx, cy = 0.55 - 0.10 * p, 0.48
    elif camera == "pan_right":
        zoom = 1.12
        cx, cy = 0.45 + 0.10 * p, 0.48
    elif camera == "drift_up":
        zoom = 1.12
        cx, cy = 0.50, 0.55 - 0.10 * p
    elif camera == "dramatic_push":
        zoom = 1.01 + 0.21 * ease_out_cubic(lin_p)
        cx, cy = 0.50, 0.50 + 0.02 * p
    else:
        zoom = 1.06 + 0.08 * lin_p
        cx, cy = 0.50, 0.50

    vw = cw / zoom
    vh = ch / zoom
    x0 = cx * cw - vw * 0.5 + shake_px[0]
    y0 = cy * ch - vh * 0.5 + shake_px[1]
    x0 = max(0.0, min(cw - vw, x0))
    y0 = max(0.0, min(ch - vh, y0))

    crop = canvas.crop((x0, y0, x0 + vw, y0 + vh))
    return crop.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)


def _draw_red_seal(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    size: int = 58,
    alpha: int = 230,
) -> None:
    """Draw a traditional Chinese vermilion ink seal (朱砂印章)."""
    seal_col = (186, 44, 38, alpha)
    ink_white = (248, 240, 226, alpha)
    draw.rounded_rectangle([x, y, x + size, y + size], radius=8, fill=seal_col, outline=(228, 102, 86, alpha), width=2)
    draw.rounded_rectangle([x + 4, y + 4, x + size - 4, y + size - 4], radius=5, outline=(248, 228, 210, int(alpha * 0.65)), width=1)

    chars = list(text[:4])
    if len(chars) <= 2:
        lh = size / max(1, len(chars))
        for idx, ch in enumerate(chars):
            cx = x + size / 2
            cy = y + (idx + 0.5) * lh
            draw.text((cx, cy), ch, font=font, fill=ink_white, anchor="mm")
    else:
        # 2x2 traditional seal layout (right-to-left top-to-bottom)
        positions = [(1, 0), (1, 1), (0, 0), (0, 1)]
        cell = (size - 12) / 2
        for ch, (col, row) in zip(chars, positions):
            cx = x + 6 + (col + 0.5) * cell
            cy = y + 6 + (row + 0.5) * cell
            draw.text((cx, cy), ch, font=font, fill=ink_white, anchor="mm")


def _draw_antique_corner_frame(draw: ImageDraw.ImageDraw, alpha: int = 110) -> None:
    """Delicate Chinese scroll corner brackets framing the vertical video."""
    m = 36
    L = 42
    col = (212, 184, 134, alpha)
    w = 2
    # Top-left
    draw.line([(m, m + L), (m, m), (m + L, m)], fill=col, width=w)
    # Top-right
    draw.line([(WIDTH - m - L, m), (WIDTH - m, m), (WIDTH - m, m + L)], fill=col, width=w)
    # Bottom-left
    draw.line([(m, HEIGHT - m - L), (m, HEIGHT - m), (m + L, HEIGHT - m)], fill=col, width=w)
    # Bottom-right
    draw.line([(WIDTH - m - L, HEIGHT - m), (WIDTH - m, HEIGHT - m), (WIDTH - m, HEIGHT - m - L)], fill=col, width=w)


class LiaozhaiRenderer:
    """Renders 1080x1920 30fps Neo-Chinese dark supernatural ink-wash animated storybooks."""

    def __init__(self, episode: StoryEpisodeSpec, fonts: FontManager) -> None:
        self.episode = episode
        self.fonts = fonts
        self.vignette = _build_vignette_overlay()
        self.mist_a = _build_mist_sprite(1600, 420, seed=17)
        self.mist_b = _build_mist_sprite(1600, 380, seed=43)

        # Deterministic particle pools for atmospheric embers / ghostly fireflies
        rng = random.Random(2026)
        self.particles = [
            {
                "x": rng.uniform(0, WIDTH),
                "y": rng.uniform(0, HEIGHT),
                "vx": rng.uniform(-16, 16),
                "vy": rng.uniform(-52, -16),
                "r": rng.uniform(2.0, 5.5),
                "phase": rng.uniform(0, math.tau),
                "speed": rng.uniform(1.2, 3.2),
            }
            for _ in range(34)
        ]

    def _draw_atmosphere(self, frame: Image.Image, scene: StorySceneSpec, t_global: float) -> Image.Image:
        effects = set(scene.atmosphere)
        overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))

        # 1. Drifting ink mist near bottom & mid-lower edges
        if "mist" in effects:
            shift_a = int((t_global * 26.0) % 520)
            shift_b = int((t_global * 18.0) % 520)
            overlay.alpha_composite(self.mist_a, dest=(-shift_a, HEIGHT - 540))
            overlay.alpha_composite(self.mist_b, dest=(-520 + shift_b, 140))

        draw = ImageDraw.Draw(overlay)

        # 2. Floating embers / fireflies / sacred golden sparks
        if "embers" in effects or "fireflies" in effects or "sacred_sparks" in effects:
            is_sacred = "sacred_sparks" in effects
            is_firefly = "fireflies" in effects and not is_sacred
            for idx, pt in enumerate(self.particles):
                if not is_sacred and idx >= 24:
                    continue
                vy = pt["vy"] * (1.8 if is_sacred else (0.55 if is_firefly else 1.0))
                px = (pt["x"] + pt["vx"] * t_global + math.sin(t_global * 1.4 + pt["phase"]) * 28.0) % WIDTH
                py = (pt["y"] + vy * t_global) % HEIGHT
                twinkle = 0.45 + 0.55 * math.sin(t_global * pt["speed"] + pt["phase"])
                r = pt["r"] * (1.3 if is_sacred else 1.0)

                if is_sacred:
                    glow_col = (246, 178, 72, int(95 * twinkle))
                    core_col = (255, 232, 168, int(235 * twinkle))
                elif is_firefly:
                    glow_col = (94, 214, 218, int(85 * twinkle))
                    core_col = (206, 250, 248, int(215 * twinkle))
                else:
                    glow_col = (224, 78, 48, int(95 * twinkle))
                    core_col = (255, 198, 120, int(225 * twinkle))

                draw.ellipse([px - r * 3.0, py - r * 3.0, px + r * 3.0, py + r * 3.0], fill=glow_col)
                draw.ellipse([px - r, py - r, px + r, py + r], fill=core_col)

        # 3. Candlelight warm crimson flicker wash
        if "candle_flicker" in effects:
            flicker = 0.5 + 0.5 * math.sin(t_global * 11.5) * math.cos(t_global * 4.7)
            a = int(14 + 20 * flicker)
            draw.rectangle([0, 0, WIDTH, HEIGHT], fill=(168, 34, 24, a))

        return Image.alpha_composite(frame, overlay)

    def _draw_header_chrome(
        self,
        draw: ImageDraw.ImageDraw,
        scene: StorySceneSpec,
        scene_idx: int,
        total_scenes: int,
        global_progress: float,
    ) -> None:
        _draw_antique_corner_frame(draw, alpha=95)

        # Top slim ink-gold story progress hairline
        bar_y = 66
        bar_w = SAFE_WIDTH
        draw.line([(SAFE_LEFT, bar_y), (SAFE_LEFT + bar_w, bar_y)], fill=(255, 255, 255, 42), width=3)
        fill_w = int(bar_w * max(0.0, min(1.0, global_progress)))
        if fill_w > 0:
            draw.line([(SAFE_LEFT, bar_y), (SAFE_LEFT + fill_w, bar_y)], fill=hex_to_rgba(scene.accent_color, 230), width=4)

        # Top-left vermilion seal + series & chapter badge (within Douyin safe zone, below status bar)
        seal_x, seal_y = SAFE_LEFT, 106
        _draw_red_seal(
            draw,
            x=seal_x,
            y=seal_y,
            text=self.episode.seal_text,
            font=self.fonts.get("serif_bold", 21),
            size=58,
            alpha=230,
        )

        series_font = self.fonts.get("serif", 25)
        chap_font = self.fonts.get("serif_bold", 34)
        _draw_text_shadow(draw, (seal_x + 74, seal_y - 2), self.episode.series_tag, series_font, (218, 198, 162, 230))
        _draw_text_shadow(draw, (seal_x + 74, seal_y + 28), scene.chapter_tag, chap_font, (248, 242, 230, 248))

        # Subtle scene step dots on top-right of safe area
        step_font = self.fonts.get("serif", 24)
        step_txt = f"{scene_idx + 1} / {total_scenes}"
        sw, _ = _text_size(draw, step_txt, step_font)
        _draw_text_shadow(draw, (SAFE_RIGHT - sw, seal_y + 14), step_txt, step_font, (212, 196, 168, 190))

    def _draw_scene_overlay(
        self, draw: ImageDraw.ImageDraw, scene: StorySceneSpec, local_t: float, duration: float
    ) -> None:
        layout = scene.layout
        ov = scene.overlay or {}

        if layout == "title_banner":
            # Dramatic opening title calligraphy banner (visible 0.2s -> 3.8s, smooth fade out)
            if local_t > 4.2:
                return
            fade_in = ease_out_cubic(min(1.0, max(0.0, (local_t - 0.15) / 0.55)))
            fade_out = 1.0 - ease_out_cubic(min(1.0, max(0.0, (local_t - 3.3) / 0.75)))
            vis = fade_in * fade_out
            if vis <= 0.02:
                return

            a = int(245 * vis)
            cy = 420 - int(18 * (1.0 - fade_in))
            # Soft translucent dark ink scroll band
            draw.rounded_rectangle(
                [SAFE_LEFT + 34, cy - 92, SAFE_RIGHT - 34, cy + 122],
                radius=14,
                fill=(10, 14, 20, int(172 * vis)),
                outline=(206, 174, 122, int(140 * vis)),
                width=2,
            )
            title_txt = ov.get("big_title", f"《{self.episode.story_name}》")
            sub_txt = ov.get("subtitle", "聊斋志异 · 新中式暗黑志怪动画")
            t_font = self.fonts.get("serif_bold", 78)
            s_font = self.fonts.get("kai", 34)
            tw, _ = _text_size(draw, title_txt, t_font)
            sw, _ = _text_size(draw, sub_txt, s_font)
            _draw_text_shadow(draw, (SAFE_CENTER_X - tw / 2, cy - 68), title_txt, t_font, (250, 243, 228, a))
            draw.line(
                [(SAFE_CENTER_X - 150, cy + 36), (SAFE_CENTER_X + 150, cy + 36)],
                fill=hex_to_rgba(scene.accent_color, int(210 * vis)),
                width=2,
            )
            _draw_text_shadow(draw, (SAFE_CENTER_X - sw / 2, cy + 52), sub_txt, s_font, (226, 204, 168, a))

        elif layout == "scroll_quote":
            # Haunting Taoist warning / dialogue scroll card in upper-middle safe area
            vis = ease_out_cubic(min(1.0, local_t / 0.55))
            a = int(245 * vis)
            box_top = 340 - int(16 * (1.0 - vis))
            box_bot = box_top + 290
            x0, x1 = SAFE_LEFT + 28, SAFE_RIGHT - 28

            draw.rounded_rectangle(
                [x0, box_top, x1, box_bot],
                radius=16,
                fill=(9, 15, 22, int(196 * vis)),
                outline=(122, 198, 202, int(145 * vis)),
                width=2,
            )
            draw.rounded_rectangle(
                [x0 + 8, box_top + 8, x1 - 8, box_bot - 8],
                radius=12,
                outline=(212, 182, 128, int(85 * vis)),
                width=1,
            )
            badge = ov.get("badge", "道士示警")
            headline = ov.get("headline", "「周身缠满死气」")
            quote = ov.get("quote", "你定是招惹了不干净的东西！")

            b_font = self.fonts.get("serif_bold", 28)
            h_font = self.fonts.get("serif_bold", 54)
            q_font = self.fonts.get("kai", 36)

            bw, bh = _text_size(draw, badge, b_font)
            bx = SAFE_CENTER_X - (bw + 36) / 2
            draw.rounded_rectangle(
                [bx, box_top + 24, bx + bw + 36, box_top + 24 + bh + 14],
                radius=6,
                fill=hex_to_rgba(scene.accent_color, int(220 * vis)),
            )
            draw.text((bx + 18, box_top + 30), badge, font=b_font, fill=(252, 244, 232, a))

            hw, _ = _text_size(draw, headline, h_font)
            _draw_text_shadow(draw, (SAFE_CENTER_X - hw / 2, box_top + 96), headline, h_font, (158, 236, 238, a))

            qw, _ = _text_size(draw, quote, q_font)
            _draw_text_shadow(draw, (SAFE_CENTER_X - qw / 2, box_top + 188), quote, q_font, (246, 238, 224, a))

        elif layout == "climax_beats":
            # Progressive 3-beat dramatic climax card lighting up as narration advances
            beats = ov.get("beats", [])
            if not beats:
                return
            vis = ease_out_cubic(min(1.0, local_t / 0.45))
            progress = max(0.0, min(1.0, local_t / max(0.1, duration)))
            active_count = min(len(beats), int(progress * len(beats)) + 1)

            x0, x1 = SAFE_LEFT + 32, SAFE_RIGHT - 32
            y_start = 310
            row_h = 122
            title_font = self.fonts.get("serif_bold", 42)
            sub_font = self.fonts.get("serif", 28)

            for idx, item in enumerate(beats[:3]):
                y0 = y_start + idx * (row_h + 18)
                lit = idx < active_count
                is_current = idx == active_count - 1
                item_vis = vis if lit else vis * 0.35
                bg_a = int((202 if is_current else 150) * item_vis)
                border_col = (
                    (238, 174, 78, int(235 * vis))
                    if is_current
                    else (196, 168, 128, int(115 * item_vis))
                )
                draw.rounded_rectangle(
                    [x0, y0, x1, y0 + row_h],
                    radius=14,
                    fill=(14, 12, 16, bg_a),
                    outline=border_col,
                    width=3 if is_current else 1,
                )
                # Left vermilion/gold numeral badge
                num_col = (204, 56, 44, int(235 * item_vis)) if lit else (72, 64, 60, int(160 * vis))
                draw.rounded_rectangle([x0 + 18, y0 + 22, x0 + 96, y0 + row_h - 22], radius=10, fill=num_col)
                num_txt = item.get("num", str(idx + 1))
                draw.text(
                    (x0 + 57, y0 + row_h / 2),
                    num_txt,
                    font=title_font,
                    fill=(252, 242, 224, int(245 * item_vis)),
                    anchor="mm",
                )

                main_txt = item.get("title", "")
                desc_txt = item.get("desc", "")
                _draw_text_shadow(
                    draw,
                    (x0 + 118, y0 + 20),
                    main_txt,
                    title_font,
                    (254, 232, 178, int(250 * item_vis)) if is_current else (238, 230, 218, int(230 * item_vis)),
                )
                _draw_text_shadow(
                    draw,
                    (x0 + 118, y0 + 74),
                    desc_txt,
                    sub_font,
                    (214, 202, 186, int(220 * item_vis)),
                )

        elif layout == "moral_card":
            # Poetic classical Pu Songling quote ("异史氏曰") + CTA card
            vis = ease_out_cubic(min(1.0, local_t / 0.65))
            a = int(248 * vis)
            x0, x1 = SAFE_LEFT + 22, SAFE_RIGHT - 22
            y0 = 300 - int(14 * (1.0 - vis))
            y1 = y0 + 508

            draw.rounded_rectangle(
                [x0, y0, x1, y1],
                radius=18,
                fill=(10, 15, 20, int(198 * vis)),
                outline=(212, 182, 130, int(155 * vis)),
                width=2,
            )
            draw.rounded_rectangle(
                [x0 + 10, y0 + 10, x1 - 10, y1 - 10],
                radius=13,
                outline=(212, 182, 130, int(75 * vis)),
                width=1,
            )

            # Classic red seal centered at top of card
            _draw_red_seal(
                draw,
                x=SAFE_CENTER_X - 36,
                y=y0 + 30,
                text="异史氏曰",
                font=self.fonts.get("serif_bold", 22),
                size=72,
                alpha=int(238 * vis),
            )

            quote = ov.get("quote", "「愚哉世人！\n明明妖也，而以为美。」")
            insight = ov.get("insight", "真正可怕的从不是披着画皮的鬼，\n而是明知虚妄，却仍不肯醒来的人心。")
            cta = ov.get("cta", "点个关注 · 下期讲《劳山道士》穿墙术")

            q_font = self.fonts.get("serif_bold", 44)
            i_font = self.fonts.get("kai", 34)
            c_font = self.fonts.get("serif_bold", 30)

            q_lines = _wrap_chinese_lines(draw, quote, q_font, (x1 - x0) - 64)
            cy = y0 + 126
            for ln in q_lines[:2]:
                lw, _ = _text_size(draw, ln, q_font)
                _draw_text_shadow(draw, (SAFE_CENTER_X - lw / 2, cy), ln, q_font, (246, 224, 178, a))
                cy += 60

            draw.line(
                [(SAFE_CENTER_X - 180, cy + 12), (SAFE_CENTER_X + 180, cy + 12)],
                fill=hex_to_rgba(scene.accent_color, int(205 * vis)),
                width=2,
            )
            cy += 36

            for ln in insight.split("\n")[:2]:
                lw, _ = _text_size(draw, ln, i_font)
                _draw_text_shadow(draw, (SAFE_CENTER_X - lw / 2, cy), ln, i_font, (236, 232, 222, a))
                cy += 50

            # Bottom CTA pill inside the moral card
            cw, ch_h = _text_size(draw, cta, c_font)
            px = SAFE_CENTER_X - (cw + 56) / 2
            py = y1 - 84
            draw.rounded_rectangle(
                [px, py, px + cw + 56, py + ch_h + 24],
                radius=99,
                fill=hex_to_rgba(scene.accent_color, int(225 * vis)),
            )
            draw.text((SAFE_CENTER_X, py + (ch_h + 24) / 2), cta, font=c_font, fill=(252, 245, 234, a), anchor="mm")

    def _draw_subtitles(
        self, draw: ImageDraw.ImageDraw, captions: List[CaptionSegment], local_t: float, accent_color: str
    ) -> None:
        active: Optional[CaptionSegment] = None
        for cap in captions:
            if cap.start <= local_t <= cap.end:
                active = cap
                break
        if active is None:
            return

        seg_t = local_t - active.start
        seg_dur = max(0.15, active.end - active.start)
        fade = min(1.0, seg_t / 0.12) * min(1.0, (active.end - local_t) / 0.10)
        fade = max(0.0, min(1.0, fade))

        sub_font = self.fonts.get("serif_bold", 48)
        lines = _wrap_chinese_lines(draw, active.text, sub_font, SAFE_WIDTH - 64)[:2]
        line_h = 62
        total_h = len(lines) * line_h
        max_lw = max(_text_size(draw, ln, sub_font)[0] for ln in lines)

        # Placed safely at y ~ 1435 (above Douyin's bottom caption zone, clear of right icons)
        center_y = 1445
        box_w = min(SAFE_WIDTH, max_lw + 76)
        box_h = total_h + 36
        bx0 = SAFE_CENTER_X - box_w / 2
        by0 = center_y - box_h / 2

        draw.rounded_rectangle(
            [bx0, by0, bx0 + box_w, by0 + box_h],
            radius=16,
            fill=(8, 10, 14, int(198 * fade)),
            outline=(212, 184, 134, int(115 * fade)),
            width=2,
        )

        # Subtle vermilion accent progress underline
        prog = max(0.0, min(1.0, seg_t / seg_dur))
        line_x0 = bx0 + 28
        line_x1 = bx0 + 28 + (box_w - 56) * prog
        draw.line([(line_x0, by0 + box_h - 6), (line_x1, by0 + box_h - 6)], fill=hex_to_rgba(accent_color, int(225 * fade)), width=3)

        ty = by0 + 16
        for ln in lines:
            lw, _ = _text_size(draw, ln, sub_font)
            _draw_text_shadow(
                draw,
                (SAFE_CENTER_X - lw / 2, ty),
                ln,
                sub_font,
                (250, 244, 232, int(252 * fade)),
                shadow_alpha=int(230 * fade),
                offset=3,
            )
            ty += line_h

    def _render_single_frame(
        self,
        canvas: Image.Image,
        scene: StorySceneSpec,
        scene_idx: int,
        total_scenes: int,
        captions: List[CaptionSegment],
        local_t: float,
        scene_dur: float,
        global_t: float,
        total_dur: float,
    ) -> Image.Image:
        progress = max(0.0, min(1.0, local_t / max(0.01, scene_dur)))
        shake = (0.0, 0.0)
        if scene.mood == "climax" and "candle_flicker" in scene.atmosphere:
            # Subtle eerie handheld tremor during reveal climax
            shake = (math.sin(global_t * 17.0) * 2.2, math.cos(global_t * 13.0) * 1.8)

        base = _sample_ken_burns(canvas, scene.camera, progress, shake_px=shake).convert("RGBA")
        frame = self._draw_atmosphere(base, scene, global_t)
        frame = Image.alpha_composite(frame, self.vignette)

        ui_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(ui_layer)
        self._draw_header_chrome(draw, scene, scene_idx, total_scenes, global_t / max(0.01, total_dur))
        self._draw_scene_overlay(draw, scene, local_t, scene_dur)
        self._draw_subtitles(draw, captions, local_t, scene.accent_color)

        return Image.alpha_composite(frame, ui_layer).convert("RGB")

    def render_video_stream(
        self,
        audio_results: List[SceneAudioResult],
        scene_images: Dict[str, Path],
        out_video_mp4: Path,
        preview_frames_dir: Optional[Path] = None,
    ) -> Path:
        out_video_mp4.parent.mkdir(parents=True, exist_ok=True)
        if preview_frames_dir:
            preview_frames_dir.mkdir(parents=True, exist_ok=True)

        total_dur = sum(a.duration for a in audio_results)
        total_scenes = len(self.episode.scenes)
        xfade_frames = int(FPS * 0.45)  # 0.45s smooth cinematic ink crossfade

        # Pre-prepare overscanned & color-graded canvases for all scenes
        canvases: List[Image.Image] = [
            _prepare_scene_canvas(scene_images[sc.id], sc.focus_box, sc.color_grade)
            for sc in self.episode.scenes
        ]

        cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-vcodec",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{WIDTH}x{HEIGHT}",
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
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        global_frame = 0
        prev_tail_arr: Optional[np.ndarray] = None

        try:
            for s_idx, (scene, aud, canvas) in enumerate(zip(self.episode.scenes, audio_results, canvases)):
                n_frames = max(1, int(round(aud.duration * FPS)))
                preview_target = int(n_frames * 0.48)

                for f_idx in range(n_frames):
                    local_t = f_idx / FPS
                    global_t = global_frame / FPS
                    img = self._render_single_frame(
                        canvas=canvas,
                        scene=scene,
                        scene_idx=s_idx,
                        total_scenes=total_scenes,
                        captions=aud.captions,
                        local_t=local_t,
                        scene_dur=aud.duration,
                        global_t=global_t,
                        total_dur=total_dur,
                    )

                    # Opening fade-in from ink black on Scene 0
                    if s_idx == 0 and f_idx < 14:
                        alpha = f_idx / 14.0
                        arr = (np.asarray(img, dtype=np.float32) * alpha).astype(np.uint8)
                        out_bytes = arr.tobytes()
                    # Smooth crossfade dissolve from previous scene's final frame
                    elif s_idx > 0 and prev_tail_arr is not None and f_idx < xfade_frames:
                        w = ease_in_out_sine(f_idx / max(1, xfade_frames))
                        cur_arr = np.asarray(img, dtype=np.float32)
                        blended = (prev_tail_arr * (1.0 - w) + cur_arr * w).astype(np.uint8)
                        out_bytes = blended.tobytes()
                    # Closing fade-out to ink black on last scene
                    elif s_idx == total_scenes - 1 and f_idx >= n_frames - 18:
                        rem = max(0.0, (n_frames - 1 - f_idx) / 18.0)
                        arr = (np.asarray(img, dtype=np.float32) * rem).astype(np.uint8)
                        out_bytes = arr.tobytes()
                    else:
                        out_bytes = img.tobytes()

                    if f_idx == n_frames - 1:
                        prev_tail_arr = np.asarray(img, dtype=np.float32)

                    if preview_frames_dir and f_idx == preview_target:
                        img.save(preview_frames_dir / f"{s_idx + 1:02d}_{scene.id}.jpg", quality=90)

                    proc.stdin.write(out_bytes)
                    global_frame += 1
        finally:
            proc.stdin.close()
            rc = proc.wait()
            if rc != 0:
                raise RuntimeError(f"FFmpeg video encoding failed with exit code {rc}")

        return out_video_mp4

    def render_cover(self, cover_image_path: Path, out_jpg: Path) -> Path:
        """Render a high-CTR 1080x1920 9:16 Douyin cover in Neo-Chinese supernatural ink-wash style."""
        canvas = _prepare_scene_canvas(cover_image_path, [0.0, 0.0, 1.0, 1.0], "default")
        base = _sample_ken_burns(canvas, "zoom_in", 0.35).convert("RGBA")

        # Deeper dramatic top & bottom gradient scrim for unmistakable mobile feed readability
        y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
        top_a = np.clip((0.36 - y) / 0.36, 0.0, 1.0) ** 1.35 * 225.0
        bot_a = np.clip((y - 0.62) / 0.38, 0.0, 1.0) ** 1.35 * 238.0
        scrim = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
        scrim[..., 0] = 8
        scrim[..., 1] = 10
        scrim[..., 2] = 15
        scrim[..., 3] = np.clip(np.maximum(top_a, bot_a), 0, 240).astype(np.uint8)
        frame = Image.alpha_composite(base, Image.fromarray(scrim, mode="RGBA"))

        ui = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        draw = ImageDraw.Draw(ui)
        _draw_antique_corner_frame(draw, alpha=165)

        # Top-left badge pill
        badge_font = self.fonts.get("serif_bold", 34)
        bw, bh = _text_size(draw, self.episode.cover_badge, badge_font)
        draw.rounded_rectangle(
            [74, 128, 74 + bw + 44, 128 + bh + 22],
            radius=10,
            fill=(186, 44, 38, 236),
            outline=(244, 198, 146, 170),
            width=2,
        )
        draw.text((96, 138), self.episode.cover_badge, font=badge_font, fill=(252, 245, 234, 255))

        # Top-right classic red seal
        _draw_red_seal(
            draw,
            x=WIDTH - 166,
            y=118,
            text=self.episode.seal_text,
            font=self.fonts.get("serif_bold", 28),
            size=88,
            alpha=238,
        )

        # Massive expressive Songti title in upper third (safe from bottom Douyin text)
        title_font = self.fonts.get("serif_bold", 96)
        title_lines = self.episode.cover_title.split("\n")
        ty = 258
        for idx, line in enumerate(title_lines[:3]):
            lw, _ = _text_size(draw, line, title_font)
            color = (252, 244, 228, 255) if idx == 0 else (248, 206, 126, 255)
            # Crisp multi-pass ink drop shadow
            for dx, dy in [(-4, 4), (4, 4), (0, 6), (5, 7)]:
                draw.text(((WIDTH - lw) / 2 + dx, ty + dy), line, font=title_font, fill=(6, 8, 12, 235))
            draw.text(((WIDTH - lw) / 2, ty), line, font=title_font, fill=color)
            ty += 118

        # Bottom story name + hook subtitle ribbon
        sub_font = self.fonts.get("kai", 44)
        sub_txt = self.episode.cover_subtitle or f"《{self.episode.story_name}》· 新中式暗黑志怪水墨动画"
        sw, sh = _text_size(draw, sub_txt, sub_font)
        pill_w = min(WIDTH - 108, sw + 74)
        px0 = (WIDTH - pill_w) / 2
        py0 = HEIGHT - 330
        draw.rounded_rectangle(
            [px0, py0, px0 + pill_w, py0 + sh + 36],
            radius=16,
            fill=(10, 14, 20, 215),
            outline=(218, 184, 128, 180),
            width=2,
        )
        _draw_text_shadow(draw, ((WIDTH - sw) / 2, py0 + 16), sub_txt, sub_font, (248, 240, 224, 255))

        final_cover = Image.alpha_composite(frame, ui).convert("RGB")
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        final_cover.save(out_jpg, quality=94)
        return out_jpg
