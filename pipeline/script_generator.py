from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import List, Optional

from .schema import StoryEpisodeSpec

EPISODES_DIR = Path(__file__).resolve().parent.parent / "episodes"

LLM_SYSTEM_PROMPT = """你是一位爆款抖音「聊斋志异 · 新中式水墨皮影动画」短视频总编导兼分镜师。
请根据用户给的聊斋篇目或志怪主题，输出一个严格的 JSON 对象（不要输出 markdown 代码块之外的任何说明文字），用于驱动 9:16 竖屏双模式动画流水线（默认 2D 水墨皮影骨骼动画，亦支持 AI 图生视频 I2V）。

每个 scene 必须指定：
- `animation_type`（2D 水墨皮影骨骼动作模板）：
  - "alley_encounter": 寒夜书生提红灯笼漫步 + 白衣美人水袖飘动与鬼影闪现
  - "taoist_warning": 老道士挥舞拂尘剑指警告 + 书生周身幽蓝死气缠绕
  - "window_peek_reveal": 推镜穿过破窗棂 + 烛火下青面厉鬼执笔动态画眉涂唇 + 墙上巨影呼吸
  - "exorcism_battle": 拂尘金光镇门 → 木门爆碎 → 老道士桃木剑气斩妖化烟三段动作戏
  - "dawn_moral": 黎明月洞门孤亭 + 残烛青烟袅袅 + 朱砂印章落下收尾
  - "mountain_climb": 书生提灯夜登墨山拜访仙师
  - "wall_walk": 念咒穿墙灵光涌动
- `image_prompt`：英文静帧画风提示词（用于 AI 绘图与 I2V 首帧，强调 no text, no watermark）
- `motion_prompt`：英文动态运镜与角色动作提示词（用于可灵 / Wan2.1 / 即梦 I2V 视频模型）
- `layout`："title_banner" | "illustration" | "scroll_quote" | "climax_beats" | "moral_card"
- `atmosphere` 数组：["mist", "embers", "fireflies", "candle_flicker", "sacred_sparks"]
- `mood`："mystery" | "eerie" | "climax" | "solemn"

要求：
- 总计 5 个 scene，总口播字数控制在 210~280 字（约 55~70 秒），前 3 秒有强悬疑钩子，结尾有蒲松龄「异史氏曰」警世收尾与下期预告。
- 必须包含字段：slug, series_tag, story_name, seal_text(2~4字), title(<=30字), douyin_caption, hashtags(数组), cover_title(含\\n两行), cover_subtitle, cover_badge, voice("zh-CN-YunjianNeural"), voice_rate("+10%"), aigc_declared(true), scenes(数组)。
"""


def list_builtin_episodes() -> List[str]:
    if not EPISODES_DIR.exists():
        return []
    return sorted(p.stem for p in EPISODES_DIR.glob("*.json"))


def load_episode_from_file(path: str | Path) -> StoryEpisodeSpec:
    p = Path(path)
    if not p.exists():
        candidate = EPISODES_DIR / f"{path}.json"
        if candidate.exists():
            p = candidate
        else:
            available = ", ".join(list_builtin_episodes())
            raise FileNotFoundError(
                f"未找到剧本文件: {path}。当前内置聊斋剧本: {available}"
            )
    data = json.loads(p.read_text(encoding="utf-8"))
    return StoryEpisodeSpec.from_dict(data)


def generate_episode_with_llm(
    topic: str,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> StoryEpisodeSpec:
    """Generate a new Liaozhai storyboard JSON using any OpenAI-compatible LLM API."""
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
            "零成本模式下请直接使用内置剧本：--episode huapi 或 --episode laoshan_daoshi"
        )

    endpoint = f"{url}/chat/completions"
    body = {
        "model": mdl,
        "temperature": 0.75,
        "messages": [
            {"role": "system", "content": LLM_SYSTEM_PROMPT},
            {"role": "user", "content": f"请为以下聊斋/中式志怪故事生成 9:16 动画分镜 JSON：{topic}"},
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
    return StoryEpisodeSpec.from_dict(data)
