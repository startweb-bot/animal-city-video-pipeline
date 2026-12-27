from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

CAST_FILE = Path(__file__).resolve().parent.parent / "characters" / "cast.json"


@dataclass
class DialogueLine:
    """Single spoken dialogue line assigned to a character in cast.json."""

    speaker: str  # mili | aju | dongdong | narrator
    text: str
    emotion: str = "happy"  # happy | excited | worried | proud | gentle


@dataclass
class AnimalSceneSpec:
    """Single scene in a 9:16 Animal City kids' safety/habit animation."""

    id: str
    chapter_tag: str
    scene_action: str = "crosswalk_temptation"  # crosswalk_temptation | bus_stop_warning | green_light_cross | star_reward | brush_battle
    characters: List[str] = field(default_factory=lambda: ["mili", "aju"])
    dialogues: List[DialogueLine] = field(default_factory=list)
    image_prompt: str = ""  # Extra 3D Pixar scene description (combined automatically with cast.json!)
    motion_prompt: str = ""  # Motion cue for Seedance / Kling / Wan2.1 AI Video API
    image_file: str = ""  # Optional local 3D keyframe image
    clip_file: str = ""  # Optional local AI-generated MP4 clip (e.g. from Jimeng / Kling web UI)
    accent_color: str = "#FF7A33"
    duration_hint: float = 0.0
    overlay: Dict[str, Any] = field(default_factory=dict)  # e.g. safety tips card / title card


@dataclass
class AnimalEpisodeSpec:
    """Complete Animal City kids' animation episode spec."""

    slug: str
    series_tag: str
    episode_num: str
    lesson_topic: str
    title: str
    douyin_caption: str
    hashtags: List[str]
    cover_title: str
    cover_subtitle: str
    cover_badge: str = "动物城安全小课堂"
    safety_tips: List[str] = field(default_factory=list)
    cta_text: str = "点赞收藏，陪宝贝养成好习惯！"
    aigc_declared: bool = True
    scenes: List[AnimalSceneSpec] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AnimalEpisodeSpec":
        scenes: List[AnimalSceneSpec] = []
        for i, s in enumerate(data.get("scenes", [])):
            raw_dials = s.get("dialogues", [])
            if not raw_dials and s.get("narration"):
                raw_dials = [{"speaker": "narrator", "text": s["narration"], "emotion": "happy"}]
            dialogues = [
                DialogueLine(
                    speaker=d.get("speaker", "narrator"),
                    text=d["text"],
                    emotion=d.get("emotion", "happy"),
                )
                for d in raw_dials
            ]
            scenes.append(
                AnimalSceneSpec(
                    id=s.get("id", f"scene_{i + 1:02d}"),
                    chapter_tag=s.get("chapter_tag", f"第{i + 1}幕"),
                    scene_action=s.get("scene_action", "crosswalk_temptation"),
                    characters=list(s.get("characters", ["mili", "aju"])),
                    dialogues=dialogues,
                    image_prompt=s.get("image_prompt", ""),
                    motion_prompt=s.get("motion_prompt", ""),
                    image_file=s.get("image_file", ""),
                    clip_file=s.get("clip_file", ""),
                    accent_color=s.get("accent_color", "#FF7A33"),
                    duration_hint=float(s.get("duration_hint", 0.0)),
                    overlay=dict(s.get("overlay", {})),
                )
            )
        return cls(
            slug=data["slug"],
            series_tag=data.get("series_tag", "动物城安全小课堂"),
            episode_num=data.get("episode_num", "第01集"),
            lesson_topic=data.get("lesson_topic", data["title"]),
            title=data["title"],
            douyin_caption=data.get("douyin_caption", data["title"]),
            hashtags=list(data.get("hashtags", ["儿童安全教育", "儿童动画", "育儿启蒙", "动物城小课堂", "早教动画"])),
            cover_title=data.get("cover_title", data["title"]),
            cover_subtitle=data.get("cover_subtitle", ""),
            cover_badge=data.get("cover_badge", "动物城安全小课堂"),
            safety_tips=list(data.get("safety_tips", [])),
            cta_text=data.get("cta_text", "点赞收藏，陪宝贝养成好习惯！"),
            aigc_declared=bool(data.get("aigc_declared", True)),
            scenes=scenes,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slug": self.slug,
            "series_tag": self.series_tag,
            "episode_num": self.episode_num,
            "lesson_topic": self.lesson_topic,
            "title": self.title,
            "douyin_caption": self.douyin_caption,
            "hashtags": self.hashtags,
            "cover_title": self.cover_title,
            "cover_subtitle": self.cover_subtitle,
            "cover_badge": self.cover_badge,
            "safety_tips": self.safety_tips,
            "cta_text": self.cta_text,
            "aigc_declared": self.aigc_declared,
            "scenes": [
                {
                    "id": s.id,
                    "chapter_tag": s.chapter_tag,
                    "scene_action": s.scene_action,
                    "characters": s.characters,
                    "dialogues": [
                        {"speaker": d.speaker, "text": d.text, "emotion": d.emotion}
                        for d in s.dialogues
                    ],
                    "image_prompt": s.image_prompt,
                    "motion_prompt": s.motion_prompt,
                    "image_file": s.image_file,
                    "clip_file": s.clip_file,
                    "accent_color": s.accent_color,
                    "duration_hint": s.duration_hint,
                    "overlay": s.overlay,
                }
                for s in self.scenes
            ],
        }


def load_cast_bible() -> Dict[str, Any]:
    if CAST_FILE.exists():
        return json.loads(CAST_FILE.read_text(encoding="utf-8"))
    return {"world_style": "3D Pixar animated film style", "characters": {}}


def build_consistent_pixar_prompt(scene: AnimalSceneSpec, cast: Dict[str, Any]) -> str:
    """Compose a character-consistent 3D Pixar prompt by injecting exact cast descriptions."""
    world = cast.get("world_style", "")
    chars = cast.get("characters", {})
    char_descs = [
        chars[cid]["visual_prompt"]
        for cid in scene.characters
        if cid in chars and chars[cid].get("visual_prompt")
    ]
    parts = [world]
    if char_descs:
        parts.append("Featuring characters: " + "; ".join(char_descs) + ".")
    if scene.image_prompt:
        parts.append(scene.image_prompt)
    return " ".join(p.strip() for p in parts if p.strip())
