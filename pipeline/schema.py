from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class StorySceneSpec:
    """Single animated scene in a 9:16 Liaozhai vertical short video."""

    id: str
    chapter_tag: str
    narration: str
    animation_type: str = "alley_encounter"  # alley_encounter | taoist_warning | window_peek_reveal | exorcism_battle | dawn_moral | mountain_climb | moon_magic | wall_walk
    image_prompt: str = ""
    motion_prompt: str = ""  # Motion instruction for AI Image-to-Video (I2V) APIs (Wan2.1 / Kling / Seedance)
    image_file: str = ""  # Optional local keyframe artwork path
    layout: str = "illustration"  # illustration | title_banner | scroll_quote | climax_beats | moral_card
    camera: str = "zoom_in"
    focus_box: List[float] = field(default_factory=lambda: [0.0, 0.0, 1.0, 1.0])
    atmosphere: List[str] = field(default_factory=lambda: ["mist"])
    color_grade: str = "default"
    mood: str = "mystery"  # mystery | eerie | climax | solemn
    accent_color: str = "#C83E37"
    duration_hint: float = 0.0  # 0 = auto from TTS audio duration
    overlay: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StoryEpisodeSpec:
    """Complete Liaozhai animated episode definition for Puppet 2D, AI I2V, TTS, and Douyin upload."""

    slug: str
    series_tag: str
    story_name: str
    seal_text: str
    title: str
    douyin_caption: str
    hashtags: List[str]
    cover_title: str
    cover_subtitle: str
    cover_badge: str = "聊斋志异 · 水墨动画"
    cover_image: str = ""
    cover_scene: str = ""  # Optional scene id to render animated puppet cover from
    art_style_prompt: str = (
        "Neo-Chinese dark supernatural ink-wash shadow-puppet animation style (新中式暗黑志怪水墨皮影动画), "
        "vertical 9:16 cinematic composition, aged xuan rice paper texture, obsidian-indigo shadows, "
        "ghostly cyan moonlight, vermilion crimson lantern accents, strictly no text, no watermark."
    )
    voice: str = "zh-CN-YunjianNeural"
    voice_rate: str = "+10%"
    aigc_declared: bool = True
    scenes: List[StorySceneSpec] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StoryEpisodeSpec":
        scenes = [
            StorySceneSpec(
                id=s.get("id", f"scene_{i + 1:02d}"),
                chapter_tag=s.get("chapter_tag", f"第{i + 1}幕"),
                narration=s["narration"],
                animation_type=s.get("animation_type", "alley_encounter"),
                image_prompt=s.get("image_prompt", ""),
                motion_prompt=s.get("motion_prompt", ""),
                image_file=s.get("image_file", ""),
                layout=s.get("layout", "illustration"),
                camera=s.get("camera", "zoom_in"),
                focus_box=list(s.get("focus_box", [0.0, 0.0, 1.0, 1.0])),
                atmosphere=list(s.get("atmosphere", ["mist"])),
                color_grade=s.get("color_grade", "default"),
                mood=s.get("mood", "mystery"),
                accent_color=s.get("accent_color", "#C83E37"),
                duration_hint=float(s.get("duration_hint", 0.0)),
                overlay=dict(s.get("overlay", {})),
            )
            for i, s in enumerate(data.get("scenes", []))
        ]
        return cls(
            slug=data["slug"],
            series_tag=data.get("series_tag", "聊斋异闻录"),
            story_name=data.get("story_name", data["title"]),
            seal_text=data.get("seal_text", "聊斋志异"),
            title=data["title"],
            douyin_caption=data.get("douyin_caption", data["title"]),
            hashtags=list(data.get("hashtags", ["聊斋志异", "中式志怪", "国风动画", "水墨动画", "民间故事"])),
            cover_title=data.get("cover_title", data["title"]),
            cover_subtitle=data.get("cover_subtitle", ""),
            cover_badge=data.get("cover_badge", "聊斋志异 · 水墨动画"),
            cover_image=data.get("cover_image", ""),
            cover_scene=data.get("cover_scene", ""),
            art_style_prompt=data.get(
                "art_style_prompt",
                "Neo-Chinese dark supernatural ink-wash shadow-puppet animation style, vertical 9:16, "
                "xuan paper grain, obsidian ink shadows, ghostly cyan moonlight, vermilion crimson accents.",
            ),
            voice=data.get("voice", "zh-CN-YunjianNeural"),
            voice_rate=data.get("voice_rate", "+10%"),
            aigc_declared=bool(data.get("aigc_declared", True)),
            scenes=scenes,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "series_tag": self.series_tag,
            "story_name": self.story_name,
            "seal_text": self.seal_text,
            "title": self.title,
            "douyin_caption": self.douyin_caption,
            "hashtags": self.hashtags,
            "cover_title": self.cover_title,
            "cover_subtitle": self.cover_subtitle,
            "cover_badge": self.cover_badge,
            "cover_image": self.cover_image,
            "cover_scene": self.cover_scene,
            "art_style_prompt": self.art_style_prompt,
            "voice": self.voice,
            "voice_rate": self.voice_rate,
            "aigc_declared": self.aigc_declared,
            "scenes": [
                {
                    "id": s.id,
                    "chapter_tag": s.chapter_tag,
                    "narration": s.narration,
                    "animation_type": s.animation_type,
                    "image_prompt": s.image_prompt,
                    "motion_prompt": s.motion_prompt,
                    "image_file": s.image_file,
                    "layout": s.layout,
                    "camera": s.camera,
                    "focus_box": s.focus_box,
                    "atmosphere": s.atmosphere,
                    "color_grade": s.color_grade,
                    "mood": s.mood,
                    "accent_color": s.accent_color,
                    "duration_hint": s.duration_hint,
                    "overlay": s.overlay,
                }
                for s in self.scenes
            ],
        }
