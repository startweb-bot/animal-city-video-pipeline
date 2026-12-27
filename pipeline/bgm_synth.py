from __future__ import annotations

import wave
from pathlib import Path
from typing import List

import numpy as np


def _guzheng_pluck(freq: float, dur: float, sr: int) -> np.ndarray:
    """Synthesize a haunting Chinese guzheng / guqin plucked string harmonic tone."""
    n = max(1, int(sr * dur))
    t = np.arange(n, dtype=np.float32) / sr
    # Slight pitch bend at attack (classic guzheng string expressiveness)
    vib = 1.0 + 0.004 * np.sin(2.0 * np.pi * 4.5 * t) * np.minimum(t / 0.35, 1.0)
    phase = 2.0 * np.pi * np.cumsum(freq * vib) / sr
    # Rich odd/even harmonic decay
    wave_sig = (
        0.58 * np.exp(-t * 2.4) * np.sin(phase)
        + 0.28 * np.exp(-t * 4.6) * np.sin(2.0 * phase)
        + 0.14 * np.exp(-t * 8.2) * np.sin(3.0 * phase)
        + 0.06 * np.exp(-t * 13.0) * np.sin(4.0 * phase)
    )
    attack = np.minimum(t / 0.012, 1.0)
    return (attack * wave_sig).astype(np.float32)


def synthesize_liaozhai_bgm(
    total_duration: float,
    scene_boundaries: List[float],
    scene_moods: List[str],
    out_wav: Path,
    sr: int = 44100,
) -> Path:
    """Generate a royalty-free, atmospheric Neo-Chinese supernatural (志怪古风) soundtrack
    in pure NumPy:
      - Deep haunting D-minor pentatonic drone (bamboo xiao / temple resonance)
      - Sparse eerie guzheng plucks (D3 - F3 - G3 - A3 - C4 - D4 - F4)
      - Deep muffled temple drum / heartbeat swell during 'climax' scenes
      - Resonant bronze bell + ink-wind brush transitions between scenes
    """
    n_samples = int(sr * (total_duration + 0.6))
    t = np.arange(n_samples, dtype=np.float32) / sr
    rng = np.random.default_rng(77)

    # 1. Haunting low xiao/erhu atmospheric drone (D2 + A2 + subtle breathing LFO)
    lfo = 0.72 + 0.28 * np.sin(2.0 * np.pi * 0.14 * t)
    breath_noise = rng.standard_normal(n_samples).astype(np.float32)
    # Soft low-pass smoothing for eerie distant wind texture
    kernel = np.ones(48, dtype=np.float32) / 48.0
    wind_tex = np.convolve(breath_noise, kernel, mode="same")
    drone = (
        0.18 * lfo * np.sin(2.0 * np.pi * 73.42 * t)  # D2
        + 0.12 * (1.0 - 0.3 * lfo) * np.sin(2.0 * np.pi * 110.00 * t)  # A2
        + 0.07 * np.sin(2.0 * np.pi * 146.83 * t + 0.3 * np.sin(2.0 * np.pi * 0.25 * t))  # D3
        + 0.05 * np.sin(2.0 * np.pi * 174.61 * t) * np.maximum(0.0, np.sin(2.0 * np.pi * 0.08 * t))  # F3 eerie swell
        + 0.09 * wind_tex * (0.55 + 0.45 * np.sin(2.0 * np.pi * 0.11 * t))
    ).astype(np.float32)

    # 2. Sparse melancholic D-minor pentatonic guzheng melody
    # D3, F3, G3, A3, C4, D4, F4, A4
    melody = [
        (0.3, 293.66, 2.2),   # D4
        (1.6, 220.00, 1.9),   # A3
        (2.8, 261.63, 1.8),   # C4
        (4.1, 174.61, 2.4),   # F3
        (5.7, 196.00, 1.8),   # G3
        (6.9, 220.00, 2.5),   # A3
        (8.8, 349.23, 2.0),   # F4
        (10.1, 293.66, 2.6),  # D4
        (12.2, 220.00, 2.0),  # A3
        (13.6, 146.83, 2.8),  # D3
    ]
    cycle_len = 16.0
    guzheng = np.zeros(n_samples, dtype=np.float32)
    cycle_start = 0.0
    while cycle_start < total_duration:
        for offset, freq, dur in melody:
            onset = cycle_start + offset
            if onset >= total_duration:
                break
            s_i = int(onset * sr)
            pluck = _guzheng_pluck(freq, dur, sr)
            end_i = min(n_samples, s_i + len(pluck))
            guzheng[s_i:end_i] += 0.24 * pluck[: end_i - s_i]
        cycle_start += cycle_len

    # 3. Tense temple drum pulse & eerie dissonant shimmer during 'climax' or 'eerie' scenes
    tension = np.zeros(n_samples, dtype=np.float32)
    for idx, start_t in enumerate(scene_boundaries):
        end_t = scene_boundaries[idx + 1] if idx + 1 < len(scene_boundaries) else total_duration
        mood = scene_moods[idx] if idx < len(scene_moods) else "mystery"
        if mood in ("climax", "eerie"):
            step = 1.15 if mood == "climax" else 1.85
            cur = start_t + 0.15
            while cur < end_t - 0.3:
                s_i = int(cur * sr)
                d_len = min(int(0.45 * sr), n_samples - s_i)
                if d_len > 10:
                    dt = np.arange(d_len, dtype=np.float32) / sr
                    f_sweep = 68.0 * np.exp(-dt * 14.0) + 38.0
                    phase = 2.0 * np.pi * np.cumsum(f_sweep) / sr
                    gain = 0.28 if mood == "climax" else 0.14
                    tension[s_i : s_i + d_len] += gain * np.exp(-dt * 9.5) * np.sin(phase)
                cur += step
            # Eerie high tritone shimmer at start of climax scene
            if mood == "climax":
                s_i = int(start_t * sr)
                sh_len = min(int(2.2 * sr), n_samples - s_i)
                if sh_len > 10:
                    st = np.arange(sh_len, dtype=np.float32) / sr
                    env = np.minimum(st / 0.2, 1.0) * np.exp(-st * 1.1)
                    shimmer = 0.08 * env * (
                        np.sin(2.0 * np.pi * 622.25 * st) + 0.7 * np.sin(2.0 * np.pi * 880.0 * st)
                    )
                    tension[s_i : s_i + sh_len] += shimmer

    # 4. Resonant ancient temple bell + soft wind swoosh at each scene boundary
    sfx = np.zeros(n_samples, dtype=np.float32)
    for idx, bnd in enumerate(scene_boundaries):
        if idx == 0:
            continue
        s_i = int(bnd * sr)
        if 0 <= s_i < n_samples:
            b_len = min(int(1.6 * sr), n_samples - s_i)
            bt = np.arange(b_len, dtype=np.float32) / sr
            # Inharmonic bronze bell partials (very atmospheric for Liaozhai)
            bell = (
                0.55 * np.exp(-bt * 2.2) * np.sin(2.0 * np.pi * 293.66 * bt)
                + 0.30 * np.exp(-bt * 3.6) * np.sin(2.0 * np.pi * 589.5 * bt)
                + 0.15 * np.exp(-bt * 6.0) * np.sin(2.0 * np.pi * 876.0 * bt)
            )
            sfx[s_i : s_i + b_len] += 0.16 * np.minimum(bt / 0.015, 1.0) * bell

    mix = drone + guzheng + tension + sfx
    fade_in = min(int(0.8 * sr), n_samples)
    fade_out = min(int(1.8 * sr), n_samples)
    mix[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    mix[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)

    peak = float(np.max(np.abs(mix))) + 1e-6
    mix = (mix / peak) * 0.65

    pcm = np.clip(mix * 32767, -32768, 32767).astype(np.int16)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav
