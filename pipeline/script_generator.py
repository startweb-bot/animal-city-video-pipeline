from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import List, Optional

from .schema import AnimalEpisodeSpec

EPISODES_DIR = Path(__file__).resolve().parent.parent / "episodes"

LLM_SYSTEM_PROMPT = """你是一位爆款抖音「类疯狂动物城风格 · 儿童安全与好习惯 3D 动画」总编剧兼分镜导演。
请根据用户给的儿童习惯/安全主题，输出一个严格的 JSON 对象（不要输出 markdown 代码块之外的任何说明文字），用于驱动 9:16 竖屏多角色配音与 3D 皮克斯 AI 视频流水线。

常驻原创角色（必须从以下角色 ID 选择，保持全系列人设一致）：
- "mili"：小兔安全官米粒（热情温柔、有责任感）
- "aju"：机灵小狐狸阿橘（好奇爱玩、常差点犯错但知错就改）
- "dongdong"：暖心大熊司机咚咚大叔（温和稳重）
- "narrator"：旁白姐姐（串场与结尾互动）

结构规范：
- 共 4 幕 scene，总时长控制在 45~60 秒（每幕 2~3 句生动短对话，语言充满童趣、拟声词和互动感）：
  - 第 1 幕：日常诱惑/差点犯错（overlay: {"kind": "opening_title", "big_title": "《标题》", "subtitle": "🐰 米粒 × 🦊 阿橘 陪你学安全"}）
  - 第 2 幕：及时制止/生动科普为什么危险
  - 第 3 幕：正确做法示范（一二三步骤）
  - 第 4 幕：趣味安全口诀总结 + 奖励星星（overlay: {"kind": "safety_checklist", "card_title": "⭐ 动物城安全小口诀 ⭐", "tips": ["口诀1", "口诀2", "口诀3"]}）
- 每幕必须包含：id, chapter_tag, scene_action("crosswalk_temptation"|"bus_stop_warning"|"green_light_cross"|"star_reward"), characters(数组), dialogues([{"speaker": "aju", "text": "...", "emotion": "excited"}]), image_prompt(英文3D皮克斯画面描述), motion_prompt(英文AI图生视频动作运镜), accent_color, overlay。
- 顶层必填字段：slug, series_tag("动物城安全小课堂"), episode_num, lesson_topic, title(<=30字), douyin_caption, hashtags(数组), cover_title(含\\n两行), cover_subtitle, cover_badge("动物城安全小课堂"), safety_tips(3条数组), cta_text, aigc_declared(true), scenes(数组)。
"""


def list_builtin_episodes() -> List[str]:
    if not EPISODES_DIR.exists():
        return []
    return sorted(p.stem for p in EPISODES_DIR.glob("*.json"))


def load_episode_from_file(path: str | Path) -> AnimalEpisodeSpec:
    p = Path(path)
    if not p.exists():
        candidate = EPISODES_DIR / f"{path}.json"
        if candidate.exists():
            p = candidate
        else:
            available = ", ".join(list_builtin_episodes())
            raise FileNotFoundError(
                f"未找到剧本文件: {path}。当前内置动物城剧本: {available}"
            )
    data = json.loads(p.read_text(encoding="utf-8"))
    return AnimalEpisodeSpec.from_dict(data)


def generate_episode_with_llm(
    topic: str,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> AnimalEpisodeSpec:
    """Generate a new multi-character Animal City kids' safety episode JSON via any OpenAI-compatible LLM."""
    key = api_key or os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    url = (
        base_url
        or os.getenv("LLM_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or "https://api.deepseek.com/v1"
    ).rstrip("/")
    mdl = model or os.getenv("LLM_MODEL") or "deepseek-chat"

    if not key:
        raise RuntimeError(
            "未检测到 LLM_API_KEY（或 OPENAI_API_KEY）。"
            "零成本模式下请直接使用内置剧本：--episode ep01_cross_road 或 --episode ep02_brush_teeth"
        )

    endpoint = f"{url}/chat/completions"
    body = {
        "model": mdl,
        "temperature": 0.75,
        "messages": [
            {"role": "system", "content": LLM_SYSTEM_PROMPT},
            {"role": "user", "content": f"请为以下儿童安全/好习惯主题生成动物城 9:16 动画分镜 JSON：{topic}"},
        ],
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    content = raw["choices"][0]["message"]["content"].strip()
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", content, re.DOTALL)
    json_str = match.group(1) if match else content
    data = json.loads(json_str)
    return AnimalEpisodeSpec.from_dict(data)
