from __future__ import annotations

import asyncio
import math
import re
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import List

import numpy as np


@dataclass
class CaptionSegment:
    """Timed subtitle chunk relative to the start of its scene (in seconds)."""

    text: str
    start: float
    end: float


@dataclass
class SceneAudioResult:
    scene_id: str
    audio_path: Path
    duration: float
    captions: List[CaptionSegment]
    engine: str


def split_chinese_captions(text: str, max_chars: int = 16) -> List[str]:
    """Split Chinese storytelling narration into rhythmic Douyin-style subtitle chunks."""
    raw_parts = [p.strip() for p in re.split(r"[。！？!?；;，,：:—\-]+", text) if p.strip()]
    break_after = set("了就却而并把让后时但仍再也都很才竟乃便")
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
            for idx in range(max(4, target - 4), min(len(rem) - 4, target + 5)):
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


def allocate_caption_timings(
    chunks: List[str], total_duration: float, lead_in: float = 0.12, lead_out: float = 0.22
) -> List[CaptionSegment]:
    """Distribute subtitle timestamps proportionally by character weight."""
    usable = max(0.6, total_duration - lead_in - lead_out)
    weights = [max(2, len(c)) for c in chunks]
    total_w = sum(weights)
    cursor = lead_in
    out: List[CaptionSegment] = []
    for chunk, w in zip(chunks, weights):
        seg_dur = usable * (w / total_w)
        out.append(CaptionSegment(text=chunk, start=cursor, end=cursor + seg_dur))
        cursor += seg_dur
    return out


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


def _synthesize_fallback_wav(text: str, out_wav: Path) -> float:
    """Offline fallback when edge-tts is unreachable: sized to natural Chinese
    storytelling cadence (~4.2 chars/sec) with a gentle guzheng pluck cue."""
    sr = 44100
    clean_len = len(re.sub(r"\s+", "", text))
    duration = max(4.0, min(16.0, clean_len / 4.2 + 0.8))
    n_samples = int(sr * duration)
    buf = np.zeros(n_samples, dtype=np.float32)

    tick_len = min(int(sr * 0.25), n_samples)
    t = np.linspace(0, tick_len / sr, tick_len, endpoint=False)
    env = np.exp(-t * 14.0)
    buf[:tick_len] = 0.12 * env * (np.sin(2 * np.pi * 293.66 * t) + 0.5 * np.sin(2 * np.pi * 587.33 * t))

    pcm = np.clip(buf * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return duration


async def _run_edge_tts(text: str, voice: str, rate: str, out_mp3: Path) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_mp3))


def synthesize_scene_audio(
    scene_id: str,
    narration: str,
    out_dir: Path,
    voice: str = "zh-CN-YunjianNeural",
    rate: str = "+4%",
    min_duration: float = 0.0,
    prefer_offline: bool = False,
) -> SceneAudioResult:
    """Synthesize Chinese storytelling TTS with Edge-TTS (zero-cost) and graceful offline fallback."""
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_mp3 = out_dir / f"{scene_id}_raw.mp3"
    final_wav = out_dir / f"{scene_id}.wav"

    engine = "edge-tts"
    if not prefer_offline:
        try:
            asyncio.run(_run_edge_tts(narration, voice=voice, rate=rate, out_mp3=raw_mp3))
            if raw_mp3.exists() and raw_mp3.stat().st_size > 1000:
                # 44.1kHz mono WAV with slight cinematic breathing pause (0.48s)
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(raw_mp3),
                        "-af",
                        "apad=pad_dur=0.48",
                        "-ar",
                        "44100",
                        "-ac",
                        "1",
                        str(final_wav),
                    ],
                    check=True,
                )
            else:
                raise RuntimeError("Empty Edge-TTS output")
        except Exception as exc:
            print(f"[TTS] Edge-TTS unavailable for {scene_id} ({exc}); using offline fallback.")
            engine = "offline-fallback"
            _synthesize_fallback_wav(narration, final_wav)
    else:
        engine = "offline-fallback"
        _synthesize_fallback_wav(narration, final_wav)

    duration = probe_audio_duration(final_wav)
    if min_duration > duration:
        pad = min_duration - duration
        padded_wav = out_dir / f"{scene_id}_padded.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(final_wav),
                "-af",
                f"apad=pad_dur={pad:.3f}",
                "-ar",
                "44100",
                "-ac",
                "1",
                str(padded_wav),
            ],
            check=True,
        )
        padded_wav.replace(final_wav)
        duration = probe_audio_duration(final_wav)

    chunks = split_chinese_captions(narration)
    captions = allocate_caption_timings(chunks, duration)
    return SceneAudioResult(
        scene_id=scene_id,
        audio_path=final_wav,
        duration=duration,
        captions=captions,
        engine=engine,
    )
