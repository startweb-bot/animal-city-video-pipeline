from __future__ import annotations

import asyncio
import math
import re
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from .schema import DialogueLine


@dataclass
class CaptionSegment:
    """Timed dialogue subtitle chunk with speaker identity for colorful kids' badges & lip-sync."""

    speaker: str
    speaker_name: str
    badge_emoji: str
    badge_color: str
    text: str
    start: float
    end: float


@dataclass
class SceneAudioResult:
    scene_id: str
    audio_path: Path
    duration: float
    captions: List[CaptionSegment]
    engines: List[str]


def split_kids_captions(text: str, max_chars: int = 15) -> List[str]:
    """Split kid-friendly Chinese dialogue into short, easy-to-read rhythmic lines."""
    raw_parts = [p.strip() for p in re.split(r"[。！？!?；;，,：:—]+", text) if p.strip()]
    break_after = set("了就却而并把让后时但仍再也都很才呀啦呢吧哦嘛")
    chunks: List[str] = []
    for part in raw_parts:
        if len(part) <= max_chars:
            chunks.append(part)
            continue
        rem = part
        while len(rem) > max_chars:
            target = len(rem) // math.ceil(len(rem) / max_chars)
            best = target
            best_dist = 999
            for idx in range(max(4, target - 4), min(len(rem) - 3, target + 5)):
                if rem[idx - 1] in break_after:
                    d = abs(idx - target)
                    if d < best_dist:
                        best_dist = d
                        best = idx
            chunks.append(rem[:best].strip())
            rem = rem[best:].strip()
        if rem:
            chunks.append(rem)
    return chunks or [text.strip()]


def probe_audio_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(res.stdout.strip())


def _synthesize_fallback_wav(text: str, out_wav: Path, base_freq: float = 523.25) -> float:
    sr = 44100
    clean_len = len(re.sub(r"\s+", "", text))
    duration = max(2.0, min(10.0, clean_len / 4.4 + 0.5))
    n_samples = int(sr * duration)
    buf = np.zeros(n_samples, dtype=np.float32)

    tick_len = min(int(sr * 0.16), n_samples)
    t = np.linspace(0, tick_len / sr, tick_len, endpoint=False)
    env = np.exp(-t * 20.0)
    buf[:tick_len] = 0.14 * env * np.sin(2 * np.pi * base_freq * t)

    pcm = np.clip(buf * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return duration


async def _run_edge_tts(text: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await communicate.save(str(out_mp3))


def synthesize_scene_dialogues(
    scene_id: str,
    dialogues: List[DialogueLine],
    cast_bible: Dict[str, Any],
    out_dir: Path,
    min_duration: float = 0.0,
    prefer_offline: bool = False,
) -> SceneAudioResult:
    """Synthesize multi-character cartoon dialogue lines (e.g. Mili bunny + Aju fox + Dongdong bear),
    concatenate them seamlessly into one scene WAV, and return speaker-tagged subtitle timings."""
    out_dir.mkdir(parents=True, exist_ok=True)
    chars = cast_bible.get("characters", {})
    line_wavs: List[Path] = []
    captions: List[CaptionSegment] = []
    engines: List[str] = []
    cursor = 0.0

    for idx, line in enumerate(dialogues):
        cinfo = chars.get(line.speaker, chars.get("narrator", {}))
        voice = cinfo.get("voice", "zh-CN-XiaoxiaoNeural")
        rate = cinfo.get("rate", "+6%")
        pitch = cinfo.get("pitch", "+0Hz")
        sp_name = cinfo.get("name", "旁白")
        emoji = cinfo.get("badge_emoji", "✨")
        color = cinfo.get("badge_color", "#2EA3F2")

        raw_mp3 = out_dir / f"{scene_id}_line{idx:02d}_raw.mp3"
        line_wav = out_dir / f"{scene_id}_line{idx:02d}.wav"
        pad_after = 0.34 if idx < len(dialogues) - 1 else 0.45

        engine = "edge-tts"
        if not prefer_offline:
            try:
                asyncio.run(_run_edge_tts(line.text, voice=voice, rate=rate, pitch=pitch, out_mp3=raw_mp3))
                if raw_mp3.exists() and raw_mp3.stat().st_size > 800:
                    subprocess.run(
                        [
                            "ffmpeg",
                            "-y",
                            "-v",
                            "error",
                            "-i",
                            str(raw_mp3),
                            "-af",
                            f"apad=pad_dur={pad_after:.2f}",
                            "-ar",
                            "44100",
                            "-ac",
                            "1",
                            str(line_wav),
                        ],
                        check=True,
                    )
                else:
                    raise RuntimeError("Empty Edge-TTS output")
            except Exception as exc:
                print(f"[TTS] Edge-TTS failed for {scene_id} line {idx} ({exc}); using offline fallback.")
                engine = "offline-fallback"
                _synthesize_fallback_wav(line.text, line_wav)
        else:
            engine = "offline-fallback"
            _synthesize_fallback_wav(line.text, line_wav)

        engines.append(engine)
        line_wavs.append(line_wav)
        dur = probe_audio_duration(line_wav)

        # Allocate subtitle chunks proportionally inside this line's active speech window
        chunks = split_kids_captions(line.text)
        usable = max(0.45, dur - pad_after - 0.06)
        weights = [max(2, len(c)) for c in chunks]
        total_w = sum(weights)
        l_cur = cursor + 0.05
        for ch, w in zip(chunks, weights):
            seg_d = usable * (w / total_w)
            captions.append(
                CaptionSegment(
                    speaker=line.speaker,
                    speaker_name=sp_name,
                    badge_emoji=emoji,
                    badge_color=color,
                    text=ch,
                    start=l_cur,
                    end=l_cur + seg_d,
                )
            )
            l_cur += seg_d
        cursor += dur

    scene_wav = out_dir / f"{scene_id}.wav"
    if len(line_wavs) == 1:
        scene_wav.write_bytes(line_wavs[0].read_bytes())
    else:
        clist = out_dir / f"{scene_id}_concat.txt"
        clist.write_text(
            "\n".join(f"file '{w.resolve()}'" for w in line_wavs) + "\n",
            encoding="utf-8",
        )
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
                str(clist),
                "-c",
                "copy",
                str(scene_wav),
            ],
            check=True,
        )

    duration = probe_audio_duration(scene_wav)
    if min_duration > duration:
        pad = min_duration - duration
        padded = out_dir / f"{scene_id}_padded.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(scene_wav),
                "-af",
                f"apad=pad_dur={pad:.3f}",
                "-ar",
                "44100",
                "-ac",
                "1",
                str(padded),
            ],
            check=True,
        )
        padded.replace(scene_wav)
        duration = probe_audio_duration(scene_wav)

    return SceneAudioResult(
        scene_id=scene_id,
        audio_path=scene_wav,
        duration=duration,
        captions=captions,
        engines=sorted(set(engines)),
    )
