from __future__ import annotations

import wave
from pathlib import Path
from typing import List

import numpy as np


def _marimba_note(freq: float, dur: float, sr: int) -> np.ndarray:
    """Warm playful wooden marimba / xylophone note for kids' animation BGM."""
    n = max(1, int(sr * dur))
    t = np.arange(n, dtype=np.float32) / sr
    sig = (
        0.70 * np.exp(-t * 6.5) * np.sin(2.0 * np.pi * freq * t)
        + 0.22 * np.exp(-t * 16.0) * np.sin(2.0 * np.pi * (freq * 4.0) * t)
        + 0.08 * np.exp(-t * 24.0) * np.sin(2.0 * np.pi * (freq * 2.0) * t)
    )
    attack = np.minimum(t / 0.008, 1.0)
    return (attack * sig).astype(np.float32)


def synthesize_animal_city_bgm(
    total_duration: float,
    scene_boundaries: List[float],
    out_wav: Path,
    sr: int = 44100,
    bpm: float = 118.0,
) -> Path:
    """Generate a cheerful, upbeat, 100% royalty-free Pixar-style kids' animation soundtrack
    in pure NumPy:
      - Sunny C-major marimba melody (C5 - E5 - G5 - A5 - G5 - E5 - D5 - G4)
      - Bouncy pizzicato upright bassline (C3 - G2 - A2 - F2)
      - Warm soft glockenspiel chords & light wood-shaker groove
      - Playful rising cartoon chime SFX on each scene transition!
    """
    n_samples = int(sr * (total_duration + 0.6))
    beat = 60.0 / bpm
    rng = np.random.default_rng(2026)

    # 1. Cheerful bouncing C-major marimba melody (8-beat playful motif)
    # C5=523.25, D5=587.33, E5=659.25, F5=698.46, G5=783.99, A5=880.00
    melody = [
        (0.0, 523.25, 0.35),
        (0.5, 659.25, 0.35),
        (1.0, 783.99, 0.45),
        (1.5, 659.25, 0.30),
        (2.0, 880.00, 0.45),
        (2.5, 783.99, 0.40),
        (3.0, 659.25, 0.55),
        (4.0, 698.46, 0.35),
        (4.5, 659.25, 0.35),
        (5.0, 587.33, 0.45),
        (5.5, 523.25, 0.35),
        (6.0, 587.33, 0.45),
        (6.5, 659.25, 0.35),
        (7.0, 523.25, 0.65),
    ]
    bar2_dur = 8.0 * beat
    marimba = np.zeros(n_samples, dtype=np.float32)
    cur = 0.0
    while cur < total_duration:
        for b_off, freq, dur in melody:
            onset = cur + b_off * beat
            if onset >= total_duration:
                break
            s_i = int(onset * sr)
            note = _marimba_note(freq, dur, sr)
            e_i = min(n_samples, s_i + len(note))
            marimba[s_i:e_i] += 0.24 * note[: e_i - s_i]
        cur += bar2_dur

    # 2. Bouncy pizzicato bass & warm sunny pad chords (C - G - Am - F)
    bass_roots = [130.81, 98.00, 110.00, 87.31]  # C3, G2, A2, F2
    chords = [
        (261.63, 329.63, 392.00),  # C
        (196.00, 246.94, 293.66),  # G
        (220.00, 261.63, 329.63),  # Am
        (174.61, 220.00, 261.63),  # F
    ]
    bass_pad = np.zeros(n_samples, dtype=np.float32)
    b_idx = 0
    b_time = 0.0
    while b_time < total_duration:
        chord_i = (b_idx // 2) % len(chords)
        # Bouncy pizzicato bass on every beat
        s_i = int(b_time * sr)
        f_bass = bass_roots[chord_i] * (1.5 if b_idx % 2 == 1 else 1.0)
        b_len = min(int(0.28 * sr), n_samples - s_i)
        if b_len > 8:
            bt = np.arange(b_len, dtype=np.float32) / sr
            env = np.minimum(bt / 0.01, 1.0) * np.exp(-bt * 9.0)
            bass_pad[s_i : s_i + b_len] += 0.22 * env * np.sin(2.0 * np.pi * f_bass * bt)

        # Warm ukulele strum on off-beats
        off_i = int((b_time + beat * 0.5) * sr)
        if off_i < n_samples:
            u_len = min(int(0.22 * sr), n_samples - off_i)
            ut = np.arange(u_len, dtype=np.float32) / sr
            u_env = np.exp(-ut * 12.0)
            strum = sum(np.sin(2.0 * np.pi * f * ut) for f in chords[chord_i]) / 3.0
            bass_pad[off_i : off_i + u_len] += 0.11 * u_env * strum

            # Light playful shaker
            h_len = min(int(0.03 * sr), n_samples - off_i)
            ht = np.arange(h_len, dtype=np.float32) / sr
            noise = np.diff(rng.standard_normal(h_len).astype(np.float32), prepend=0.0)
            bass_pad[off_i : off_i + h_len] += 0.025 * np.exp(-ht * 95.0) * noise

        b_time += beat
        b_idx += 1

    # 3. Playful sparkling glockenspiel chime SFX at each scene transition
    sfx = np.zeros(n_samples, dtype=np.float32)
    for idx, bnd in enumerate(scene_boundaries):
        if idx == 0:
            continue
        for step, f_chime in enumerate([523.25, 659.25, 783.99, 1046.50]):
            s_i = int((bnd + step * 0.06) * sr)
            if 0 <= s_i < n_samples:
                c_len = min(int(0.26 * sr), n_samples - s_i)
                ct = np.arange(c_len, dtype=np.float32) / sr
                sfx[s_i : s_i + c_len] += 0.11 * np.exp(-ct * 14.0) * np.sin(2.0 * np.pi * f_chime * ct)

    mix = marimba + bass_pad + sfx
    fade_in = min(int(0.45 * sr), n_samples)
    fade_out = min(int(1.2 * sr), n_samples)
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
