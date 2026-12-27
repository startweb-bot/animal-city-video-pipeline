from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import List, Optional

from .schema import StoryEpisodeSpec

EPISODES_DIR = Path(__file__).resolve().parent.parent / "episodes"

LLM_SYSTEM_PROMPT = """你是一位爆款抖音「聊斋志异 · 新中式暗黑志怪水墨动画」短视频总编导兼分镜画师。
请根据用户给的聊斋篇目或志怪主题，输出一个严格的 JSON 对象（不要输出 markdown 代码块之外的任何说明文字），用于驱动 9:16 竖屏 AI 绘本动画流水线。

视觉与镜头规范：
- 所有插画统一采用「新中式暗黑志怪水墨风」（宣纸墨韵 + 幽蓝冷月 + 朱砂灯笼/红烛点缀），每个 scene 必须提供精准的英文 `image_prompt`（明确画面主体、构图、光影、气氛，并强调 no text, no watermark）。
- 支持的 `layout`：
  1. "title_banner"：开篇悬疑钩子（仅用于第 1 幕），overlay: {"big_title": "《篇名》", "subtitle": "聊斋志异 · 新中式暗黑志怪动画"}
  2. "illustration"：纯画幅沉浸运镜（适合名场面与高能反转）
  3. "scroll_quote"：古风卷轴警句卡片，overlay: {"badge": "4字标签", "headline": "「6~10字警句」", "quote": "一句台词"}
  4. "climax_beats"：高潮三步快切卡片，overlay: {"beats": [{"num": "一", "title": "四字节点", "desc": "简短说明"}, ...共3条]}
  5. "moral_card"：结尾「异史氏曰」警世收尾，overlay: {"quote": "原文金句", "insight": "两行现代洞察（用\\n换行）", "cta": "点个关注 · 下期讲《xxx》"}
- 支持的 `camera`：zoom_in | zoom_out | pan_left | pan_right | drift_up | dramatic_push
- 支持的 `atmosphere` 数组元素：mist | embers | fireflies | candle_flicker | sacred_sparks
- 支持的 `color_grade`：default | ghostly_cyan | crimson_tension | dawn_mist
- 支持的 `mood`：mystery | eerie | climax | solemn

要求：
- 总计 5 个 scene，总口播字数控制在 210~280 字（约 50~68 秒），前 3 秒必须有强悬疑钩子，结尾有蒲松龄「异史氏曰」余韵与下期预告。
- 必须包含字段：slug(纯英文下划线), series_tag, story_name, seal_text(2~4字), title(<=30字), douyin_caption, hashtags(数组), cover_title(含\\n两行，每行6~9字), cover_subtitle, cover_badge, voice("zh-CN-YunjianNeural"), voice_rate("+4%"), aigc_declared(true), scenes(数组)。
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
    """Generate a new Liaozhai storyboard JSON using any OpenAI-compatible LLM API
    (DeepSeek, Qwen/DashScope, OpenAI, Gemini OpenAI endpoint, Ollama, etc.)."""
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
