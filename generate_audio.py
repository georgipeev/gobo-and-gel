"""Studio-warm stereo theatrical soundtrack & SFX generator for Gobo & Gel.

Generates 6 long (~58-68s), multi-section (A -> A' -> B -> C) stereo chamber
and orchestral theater loops using NumPy vectorized synthesis:
- 32 kHz true stereo (16-bit PCM) with subtle left/right orchestra staging
- Warm physical/additive acoustic voices (felt piano/harp, velvet string ensemble
  with delayed vibrato, mellow wooden flute, warm Baroque pipe organ, cello pizzicato)
- True circular stereo FFT convolution concert-hall reverb (zero metallic comb ringing
  and mathematically seamless loop wrap!)
- Warm analog spectral tilt & low-end body (eliminates tinny harsh highs)
- Organic micro-timing & dynamic phrase humanization
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
import numpy as np

SAMPLE_RATE = 32000
OUT_DIR = Path(__file__).resolve().parent / "static" / "assets" / "audio"


def midi_to_freq(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def write_stereo_wav(filename: str, left: np.ndarray, right: np.ndarray, target_peak: float = 0.80) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / filename

    # Gentle warm tape-style soft saturation + clean peak normalization
    l_arr = np.tanh(left * 1.15)
    r_arr = np.tanh(right * 1.15)
    peak = float(max(np.max(np.abs(l_arr)), np.max(np.abs(r_arr)), 1e-6))
    scale = target_peak / peak
    l_int = np.clip(l_arr * scale * 32767.0, -32767, 32767).astype("<i2")
    r_int = np.clip(r_arr * scale * 32767.0, -32767, 32767).astype("<i2")

    interleaved = np.empty(l_int.size * 2, dtype="<i2")
    interleaved[0::2] = l_int
    interleaved[1::2] = r_int

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(interleaved.tobytes())


def _pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power stereo pan (-1.0 = left, 0.0 = center, +1.0 = right)."""
    ang = (max(-1.0, min(1.0, pan)) + 1.0) * 0.25 * math.pi
    return math.cos(ang), math.sin(ang)


def _mix_circular(left: np.ndarray, right: np.ndarray, start_s: float, sig: np.ndarray, pan: float = 0.0) -> None:
    """Mix a mono signal into stereo buffers with circular loop wraparound."""
    n_total = left.size
    gl, gr = _pan_gains(pan)
    i0 = int(round(start_s * SAMPLE_RATE)) % n_total
    m = sig.size
    if m == 0:
        return
    if i0 + m <= n_total:
        left[i0 : i0 + m] += sig * gl
        right[i0 : i0 + m] += sig * gr
    else:
        first = n_total - i0
        left[i0:] += sig[:first] * gl
        right[i0:] += sig[:first] * gr
        rem = m - first
        if rem <= n_total:
            left[:rem] += sig[first:] * gl
            right[:rem] += sig[first:] * gr


def _mix_linear(left: np.ndarray, right: np.ndarray, start_s: float, sig: np.ndarray, pan: float = 0.0) -> None:
    """Mix mono signal into stereo buffers without wrap (for one-shot SFX)."""
    n_total = left.size
    gl, gr = _pan_gains(pan)
    i0 = int(round(start_s * SAMPLE_RATE))
    if i0 >= n_total or i0 + sig.size <= 0:
        return
    src0 = max(0, -i0)
    dst0 = max(0, i0)
    count = min(sig.size - src0, n_total - dst0)
    if count > 0:
        seg = sig[src0 : src0 + count]
        left[dst0 : dst0 + count] += seg * gl
        right[dst0 : dst0 + count] += seg * gr


def _warm_spectral_filter(buf: np.ndarray, low_shelf_db: float = 2.8, cutoff_hz: float = 2600.0) -> np.ndarray:
    """FFT velvet mastering EQ: warm low body + smooth acoustic high-frequency rolloff."""
    n = buf.size
    spec = np.fft.rfft(buf)
    freqs = np.fft.rfftfreq(n, d=1.0 / SAMPLE_RATE)

    # Gentle high-pass below 32 Hz (remove sub-rumble / DC)
    hp = freqs / np.sqrt(freqs * freqs + 32.0 * 32.0)

    # Warm low-body shelf below ~240 Hz
    low_boost = 10.0 ** (low_shelf_db / 20.0)
    shelf = 1.0 + (low_boost - 1.0) / (1.0 + (freqs / 240.0) ** 2)

    # Smooth 2nd-order velvet low-pass rolloff (eliminates ALL tinny harshness!)
    lp = 1.0 / np.sqrt(1.0 + (freqs / cutoff_hz) ** 3.2)

    return np.fft.irfft(spec * hp * shelf * lp, n=n)


def apply_concert_hall_reverb(
    left: np.ndarray,
    right: np.ndarray,
    rt60: float = 2.1,
    wet: float = 0.34,
    seed: int = 101,
) -> tuple[np.ndarray, np.ndarray]:
    """True stereo circular FFT convolution concert-hall reverb.

    Decorrelated left/right velvet-damped hall impulse responses give spacious,
    warm theater acoustics with zero metallic comb ringing and seamless loop wrap.
    """
    rng = np.random.default_rng(seed)
    n = left.size
    ir_len = min(n, int(rt60 * 1.15 * SAMPLE_RATE))
    t = np.arange(ir_len, dtype=np.float64) / SAMPLE_RATE

    def build_ir(ch_rng: np.random.Generator) -> np.ndarray:
        # Smoothly decaying diffuse velvet tail
        decay = np.exp(-6.9 * t / rt60)
        # Soft pre-delay onset (~24ms) so dry attacks stay clear
        onset = np.clip((t - 0.018) / 0.045, 0.0, 1.0)
        noise = ch_rng.standard_normal(ir_len) * decay * onset

        # Early theater wall reflections (gentle, non-metallic)
        for d_s, amp in [(0.029, 0.24), (0.047, 0.18), (0.071, 0.14), (0.098, 0.10)]:
            idx = int(d_s * SAMPLE_RATE)
            if idx < ir_len:
                noise[idx] += amp

        # Warm dark hall absorption: damp reverb highs above ~1,750 Hz
        sp = np.fft.rfft(noise, n=n)
        freqs = np.fft.rfftfreq(n, d=1.0 / SAMPLE_RATE)
        hall_lp = 1.0 / (1.0 + (freqs / 1750.0) ** 2.2)
        hall_hp = freqs / np.sqrt(freqs * freqs + 75.0 * 75.0)
        ir = np.fft.irfft(sp * hall_lp * hall_hp, n=n)
        norm = np.sqrt(np.sum(ir * ir)) + 1e-9
        return ir / norm

    ir_l = build_ir(rng)
    ir_r = build_ir(np.random.default_rng(seed + 77))

    # Cross-fed stereo diffusion for realistic concert hall width
    spec_l = np.fft.rfft(left)
    spec_r = np.fft.rfft(right)
    spec_irl = np.fft.rfft(ir_l)
    spec_irr = np.fft.rfft(ir_r)

    wet_l = np.fft.irfft(spec_l * spec_irl * 0.78 + spec_r * spec_irr * 0.28, n=n)
    wet_r = np.fft.irfft(spec_r * spec_irr * 0.78 + spec_l * spec_irl * 0.28, n=n)

    out_l = left * (1.0 - wet * 0.35) + wet_l * wet
    out_r = right * (1.0 - wet * 0.35) + wet_r * wet

    # Final warm studio mastering EQ
    return _warm_spectral_filter(out_l, low_shelf_db=3.0, cutoff_hz=2550.0), _warm_spectral_filter(
        out_r, low_shelf_db=3.0, cutoff_hz=2550.0
    )


# ------------------------------------------------------------------
# WARM ACOUSTIC INSTRUMENTS (Vectorized NumPy)
# ------------------------------------------------------------------

def synth_harp_or_piano(midi: float, dur_s: float, vol: float = 0.20, warmth: float = 0.75) -> np.ndarray:
    """Warm felt piano / concert harp voice (soft rounded hammer/finger pluck)."""
    freq = midi_to_freq(midi)
    tail = min(2.4, max(0.7, dur_s * 1.35))
    n = int(tail * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE

    # Soft rounded felt onset (~14ms) -> zero clicking or metallic snap
    att = 1.0 - np.exp(-t / 0.008)
    rel_mask = np.where(t > dur_s, np.exp(-(t - dur_s) / 0.32), 1.0)
    decay = np.exp(-t * (1.35 / max(0.55, dur_s * 0.75)))
    env = att * decay * rel_mask

    # Pitch-adaptive warmth: higher notes have fewer overtones (never shrill!)
    bright = max(0.15, (1.0 - warmth * 0.55) * (1.0 - max(0.0, (midi - 62.0) / 42.0)))

    # Dual subtly detuned unison strings for rich wooden chorus
    w1 = 2.0 * math.pi * freq
    w2 = 2.0 * math.pi * (freq * 1.0014)
    sig = (
        0.62 * np.sin(w1 * t)
        + 0.38 * np.sin(w2 * t + 0.4)
        + (0.30 * bright) * np.exp(-t * 2.8) * np.sin(2.0 * w1 * t)
        + (0.11 * bright) * np.exp(-t * 5.2) * np.sin(3.0 * w1 * t)
        + (0.04 * bright) * np.exp(-t * 8.5) * np.sin(4.0 * w1 * t)
    )
    return sig * env * vol


def synth_velvet_strings(
    midi: float,
    dur_s: float,
    vol: float = 0.14,
    vibrato_hz: float = 4.4,
    slow_bow: float = 0.38,
) -> np.ndarray:
    """Lush 4-voice chamber string ensemble (cello / viola / violin) with delayed vibrato."""
    freq = midi_to_freq(midi)
    pad_dur = dur_s + 0.35
    n = int(pad_dur * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE

    att = min(slow_bow, dur_s * 0.42)
    rel = min(0.45, pad_dur * 0.35)
    env = np.ones(n, dtype=np.float64)
    att_n = max(1, int(att * SAMPLE_RATE))
    env[:att_n] = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0, 1, att_n))
    rel_n = max(1, int(rel * SAMPLE_RATE))
    env[-rel_n:] *= 0.5 + 0.5 * np.cos(math.pi * np.linspace(0, 1, rel_n))

    # Delayed natural vibrato (blooms gently after ~0.35s)
    vib_depth = 0.0042 * np.clip((t - 0.28) / 0.55, 0.0, 1.0)
    vib = 1.0 + vib_depth * np.sin(2.0 * math.pi * vibrato_hz * t)

    # Rich dark wooden harmonic profile (strongly rolled off above 4th harmonic)
    detunes = [0.9965, 0.9990, 1.0012, 1.0036]
    phases_0 = [0.0, 1.3, 2.7, 4.1]
    acc = np.zeros(n, dtype=np.float64)
    for dt_mul, ph0 in zip(detunes, phases_0):
        ph = ph0 + 2.0 * math.pi * freq * dt_mul * np.cumsum(vib) / SAMPLE_RATE
        # Soft bowed warmth (low cello notes get slightly more 2nd/3rd woody harmonic)
        h2 = 0.34 if midi < 60 else 0.24
        h3 = 0.14 if midi < 60 else 0.08
        h4 = 0.05 if midi < 55 else 0.02
        acc += np.sin(ph) + h2 * np.sin(2.0 * ph) + h3 * np.sin(3.0 * ph) + h4 * np.sin(4.0 * ph)

    return (acc * 0.24) * env * vol


def synth_wood_flute(midi: float, dur_s: float, vol: float = 0.14, rng: np.random.Generator | None = None) -> np.ndarray:
    """Warm wooden concert flute / low whistle (mellow, breathy, never piercing)."""
    freq = midi_to_freq(midi)
    n = int((dur_s + 0.18) * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE

    att = min(0.11, dur_s * 0.28)
    rel = min(0.20, dur_s * 0.35)
    env = np.ones(n, dtype=np.float64)
    att_n = max(1, int(att * SAMPLE_RATE))
    env[:att_n] = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0, 1, att_n))
    rel_n = max(1, int(rel * SAMPLE_RATE))
    env[-rel_n:] *= 0.5 + 0.5 * np.cos(math.pi * np.linspace(0, 1, rel_n))

    vib_depth = 0.0052 * np.clip((t - 0.20) / 0.45, 0.0, 1.0)
    vib = 1.0 + vib_depth * np.sin(2.0 * math.pi * 4.9 * t)
    ph = 2.0 * math.pi * freq * np.cumsum(vib) / SAMPLE_RATE

    sig = 0.86 * np.sin(ph) + 0.14 * np.sin(2.0 * ph) + 0.03 * np.sin(3.0 * ph)
    if rng is not None:
        # Tiny warm breath cushion during note onset
        breath = rng.standard_normal(n) * 0.015 * np.exp(-t * 4.5)
        sig += breath
    return sig * env * vol


def synth_warm_organ(midi: float, dur_s: float, vol: float = 0.14) -> np.ndarray:
    """Deep, mellow Parisian cathedral pipe organ (16'+8'+4' velvet flutes, zero screech)."""
    freq = midi_to_freq(midi)
    n = int((dur_s + 0.22) * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE

    env = np.ones(n, dtype=np.float64)
    att_n = max(1, int(0.095 * SAMPLE_RATE))
    env[:att_n] = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0, 1, att_n))
    rel_n = max(1, int(0.24 * SAMPLE_RATE))
    env[-rel_n:] *= 0.5 + 0.5 * np.cos(math.pi * np.linspace(0, 1, rel_n))

    # Gentle wind-chest pitch drift
    wind = 1.0 + 0.0012 * np.sin(2.0 * math.pi * 0.7 * t)
    ph = 2.0 * math.pi * freq * np.cumsum(wind) / SAMPLE_RATE
    ph2 = 2.0 * math.pi * (freq * 1.0018) * np.cumsum(wind) / SAMPLE_RATE

    sig = (
        0.48 * np.sin(0.5 * ph)     # 16' sub-bass body
        + 0.62 * np.sin(ph)          # 8' warm principal
        + 0.28 * np.sin(ph2 + 0.7)   # chorused second rank
        + 0.20 * np.sin(2.0 * ph)    # 4' flute
        + 0.06 * np.sin(3.0 * ph)    # soft nazard warmth
    )
    return sig * 0.55 * env * vol


def synth_mellow_celesta(midi: float, dur_s: float, vol: float = 0.10) -> np.ndarray:
    """Soft felt-mallet celesta chime (warm pure overtone, zero harsh tinkling)."""
    freq = midi_to_freq(midi)
    n = int(min(2.2, max(0.8, dur_s * 1.4)) * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    att = 1.0 - np.exp(-t / 0.010)
    env = att * np.exp(-t * 2.4)
    w = 2.0 * math.pi * freq
    sig = 0.88 * np.sin(w * t) + 0.14 * np.exp(-t * 6.5) * np.sin(2.0 * w * t)
    return sig * env * vol


def synth_soft_drum(midi: float, vol: float = 0.18) -> np.ndarray:
    """Deep warm orchestral timpani / bodhran skin thump."""
    freq = midi_to_freq(midi)
    dur_s = 1.15
    n = int(dur_s * SAMPLE_RATE)
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    f_curve = freq * (1.0 + 0.06 * np.exp(-16.0 * t))
    ph = 2.0 * math.pi * np.cumsum(f_curve) / SAMPLE_RATE
    env = (1.0 - np.exp(-t / 0.012)) * np.exp(-3.4 * t)
    sig = 0.82 * np.sin(ph) + 0.18 * np.sin(1.5 * ph) * np.exp(-7.5 * t)
    return sig * env * vol


def _human(rng: np.random.Generator, beat_t: float, jitter_s: float = 0.014) -> float:
    return beat_t + float(rng.uniform(-jitter_s, jitter_s))


# ------------------------------------------------------------------
# 6 LONG, LUSH MULTI-SECTION THEATER SCORES (~58–68 SECONDS EACH)
# ------------------------------------------------------------------

def gen_cue1_romeo_juliet() -> None:
    """Cue 1 — Verona Moonlight Nocturne (64.9s, 3/4 at 74 BPM, D major / B minor).
    Form: A (Intimate Harp Intro) -> A' (Romantic Melody) -> B (G/Em/F#m Swell) -> C (Hushed Nocturne).
    """
    rng = np.random.default_rng(1001)
    bpm = 74.0
    beat = 60.0 / bpm
    bars = 28  # 84 beats ≈ 68.1 seconds!
    n = int(bars * 3 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    # 28-bar harmonic journey (A: 8 bars, A': 8 bars, B: 8 bars, C: 4-bar tender coda)
    prog = [
        # Section A (warm evening courtyard)
        (38, [50, 57, 62, 66]),  # D
        (35, [47, 54, 59, 62]),  # Bm
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 61, 64]),  # A
        (38, [50, 57, 62, 66]),  # D
        (42, [49, 54, 57, 61]),  # F#m
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 61, 64]),  # A
        # Section A' (lyrical main theme enters)
        (38, [50, 57, 62, 66]),  # D
        (35, [47, 54, 59, 62]),  # Bm
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 61, 64]),  # A
        (35, [47, 54, 59, 62]),  # Bm
        (40, [47, 52, 55, 59]),  # Em
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 61, 64]),  # A7
        # Section B (passionate Verona balcony swell)
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 61, 64]),  # A
        (42, [49, 54, 57, 61]),  # F#m
        (35, [47, 54, 59, 62]),  # Bm
        (40, [47, 52, 55, 59]),  # Em
        (45, [52, 57, 61, 64]),  # A
        (38, [50, 57, 62, 66]),  # D
        (38, [50, 57, 62, 66]),  # D
        # Section C (quiet moonlight harp breathing interlude -> smooth cadence back to D)
        (35, [47, 54, 59, 62]),  # Bm
        (43, [50, 55, 59, 62]),  # G
        (40, [47, 52, 55, 59]),  # Em
        (45, [52, 57, 61, 64]),  # A
    ]

    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 3 * beat
        is_coda = bar >= 24
        is_swell = 16 <= bar < 24
        str_vol = 0.09 if is_coda else (0.14 if is_swell else 0.11)

        # Warm cello bass foundation (panned gently left)
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 3 * beat, vol=str_vol * 1.15), pan=-0.35)
        # Mid viola chord cushion (panned softly right)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 3 * beat, vol=str_vol * 0.65), pan=0.28)
        if is_swell:
            _mix_circular(L, R, t0, synth_velvet_strings(ch[3], 3 * beat, vol=0.075), pan=0.45)

        # Rolling Venetian harp / felt-piano arpeggio (gentle dynamic phrasing)
        arp = [ch[0], ch[1], ch[2], ch[3], ch[2], ch[1]] if not is_coda else [ch[0], ch[2], ch[3]]
        step_beats = 0.5 if not is_coda else 1.0
        for s_idx, m in enumerate(arp):
            dyn = 0.85 + 0.25 * math.sin(math.pi * s_idx / max(1, len(arp)))
            vol = (0.13 if not is_coda else 0.11) * dyn
            _mix_circular(
                L,
                R,
                _human(rng, t0 + s_idx * step_beats * beat),
                synth_harp_or_piano(m, 1.5 * beat, vol=vol, warmth=0.82),
                pan=0.22 - 0.12 * (s_idx % 2),
            )

    # Expressive melody across A', B, and gentle echo in C (leaving A open & atmospheric!)
    melody = [
        # Gentle intro motif in bars 4-7
        (12, 66, 2.0, 0.12), (14, 69, 1.0, 0.11),
        (15, 68, 2.0, 0.11), (17, 64, 1.0, 0.10),
        (18, 67, 2.0, 0.12), (20, 66, 1.0, 0.11),
        (21, 64, 2.8, 0.10),
        # Section A' full romantic melody (bars 8-15)
        (24, 74, 2.0, 0.15), (26, 73, 1.0, 0.13),
        (27, 71, 2.0, 0.15), (29, 69, 1.0, 0.13),
        (30, 71, 1.5, 0.14), (31.5, 74, 0.5, 0.12), (32, 76, 1.0, 0.15),
        (33, 73, 2.7, 0.14),
        (36, 71, 1.5, 0.14), (37.5, 74, 0.5, 0.13), (38, 78, 1.0, 0.15),
        (39, 76, 2.0, 0.15), (41, 74, 1.0, 0.13),
        (42, 71, 2.0, 0.14), (44, 69, 1.0, 0.12),
        (45, 73, 2.6, 0.13),
        # Section B soaring balcony duet (bars 16-23)
        (48, 79, 2.0, 0.16), (50, 78, 1.0, 0.14),
        (51, 76, 2.0, 0.15), (53, 73, 1.0, 0.13),
        (54, 74, 2.0, 0.15), (56, 76, 1.0, 0.14),
        (57, 78, 2.6, 0.16),
        (60, 76, 1.5, 0.15), (61.5, 74, 0.5, 0.13), (62, 71, 1.0, 0.14),
        (63, 73, 2.0, 0.14), (65, 69, 1.0, 0.12),
        (66, 74, 4.5, 0.15),
        # Section C tender flute whisper (bars 24-27)
        (72, 71, 2.5, 0.10), (75, 67, 2.5, 0.10), (78, 69, 2.5, 0.09), (81, 69, 2.5, 0.09),
    ]
    for b, m, dur, v in melody:
        t0 = _human(rng, b * beat, 0.016)
        if b >= 48 and b < 72:
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=v * 0.95), pan=-0.12)
        else:
            _mix_circular(L, R, t0, synth_wood_flute(m, dur * beat, vol=v, rng=rng), pan=-0.08)
        _mix_circular(L, R, t0, synth_harp_or_piano(m - 12, dur * beat, vol=v * 0.45, warmth=0.88), pan=0.18)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.3, wet=0.36, seed=11)
    write_stereo_wav("cue1_romeo_juliet.wav", L, R)


def gen_cue2_midsummer() -> None:
    """Cue 2 — Enchanted Woodland Nocturne (60.0s, 6/8 at 84 dotted-quarter? 96 BPM, Em / G major)."""
    rng = np.random.default_rng(2002)
    bpm = 96.0
    beat = 60.0 / bpm
    bars = 32  # 32 bars of 3 beats (96 beats = 60.0 seconds!)
    n = int(bars * 3 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: twilight forest opening
        (40, [52, 59, 64, 67]),  # Em
        (43, [50, 55, 59, 62]),  # G
        (36, [48, 55, 60, 64]),  # C
        (38, [50, 57, 62, 66]),  # D
        (40, [52, 59, 64, 67]),  # Em
        (36, [48, 55, 60, 64]),  # C
        (45, [52, 57, 60, 64]),  # Am
        (47, [54, 59, 63, 66]),  # B
        # A': woodland melody
        (40, [52, 59, 64, 67]),  # Em
        (43, [50, 55, 59, 62]),  # G
        (36, [48, 55, 60, 64]),  # C
        (38, [50, 57, 62, 66]),  # D
        (40, [52, 59, 64, 67]),  # Em
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 60, 64]),  # Am
        (38, [50, 57, 62, 66]),  # D
        # B: warm sunlit glade in G major
        (43, [50, 55, 59, 62]),  # G
        (38, [50, 57, 62, 66]),  # D
        (40, [52, 59, 64, 67]),  # Em
        (47, [54, 59, 62, 66]),  # Bm
        (36, [48, 55, 60, 64]),  # C
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 60, 64]),  # Am
        (38, [50, 57, 62, 66]),  # D
        # C: hushed firefly interlude
        (36, [48, 55, 60, 64]),  # C
        (40, [52, 59, 64, 67]),  # Em
        (36, [48, 55, 60, 64]),  # C
        (43, [50, 55, 59, 62]),  # G
        (45, [52, 57, 60, 64]),  # Am
        (40, [52, 59, 64, 67]),  # Em
        (45, [52, 57, 60, 64]),  # Am
        (47, [54, 59, 63, 66]),  # B
    ]

    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 3 * beat
        hushed = bar >= 24
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 3 * beat, vol=0.10 if hushed else 0.13), pan=-0.32)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 3 * beat, vol=0.065), pan=0.35)

        # Gentle rippling woodland harp
        steps = [ch[0], ch[1], ch[2], ch[3], ch[2], ch[1]] if not hushed else [ch[0], ch[2], ch[3]]
        dt = 0.5 if not hushed else 1.0
        for k, m in enumerate(steps):
            _mix_circular(
                L,
                R,
                _human(rng, t0 + k * dt * beat),
                synth_harp_or_piano(m, 1.3 * beat, vol=0.11 if not hushed else 0.09, warmth=0.84),
                pan=0.25 if k % 2 == 0 else -0.18,
            )

        # Occasional soft muffled celesta fairy shimmer (never constant, never shrill!)
        if bar % 2 == 1 and not hushed:
            _mix_circular(L, R, _human(rng, t0 + 1.5 * beat), synth_mellow_celesta(ch[3] + 12, 1.8 * beat, vol=0.065), pan=0.48)
        elif hushed and bar % 2 == 0:
            _mix_circular(L, R, _human(rng, t0 + 2.0 * beat), synth_mellow_celesta(ch[2] + 12, 2.0 * beat, vol=0.055), pan=-0.42)

    flute_notes = [
        # Section A' lyrical woodland flute (bars 8-15)
        (24, 71, 1.5), (25.5, 74, 0.5), (26, 76, 1.0),
        (27, 74, 2.0), (29, 71, 1.0),
        (30, 72, 1.5), (31.5, 71, 0.5), (32, 69, 1.0),
        (33, 66, 2.6),
        (36, 71, 1.5), (37.5, 74, 0.5), (38, 76, 1.0),
        (39, 79, 2.0), (41, 76, 1.0),
        (42, 74, 1.5), (43.5, 72, 0.5), (44, 71, 1.0),
        (45, 69, 2.6),
        # Section B warm pastoral dance in G (bars 16-23)
        (48, 79, 2.0), (50, 78, 1.0),
        (51, 74, 2.0), (53, 71, 1.0),
        (54, 76, 2.0), (56, 74, 1.0),
        (57, 71, 2.6),
        (60, 72, 1.5), (61.5, 74, 0.5), (62, 76, 1.0),
        (63, 74, 2.0), (65, 71, 1.0),
        (66, 69, 2.0), (68, 71, 1.0),
        (69, 74, 2.6),
        # Section C soft distant echo (bars 28-31)
        (84, 72, 2.5), (87, 71, 2.5), (90, 69, 2.5), (93, 66, 2.5),
    ]
    for b, m, dur in flute_notes:
        _mix_circular(L, R, _human(rng, b * beat), synth_wood_flute(m, dur * beat, vol=0.135, rng=rng), pan=-0.06)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.2, wet=0.35, seed=22)
    write_stereo_wav("cue2_midsummer.wav", L, R)


def gen_cue3_hamlet() -> None:
    """Cue 3 — Elsinore Renaissance Pavane (60.0s, 4/4 at 64 BPM, A minor)."""
    rng = np.random.default_rng(3003)
    bpm = 64.0
    beat = 60.0 / bpm
    bars = 16  # 64 beats = 60.0 seconds!
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: brooding castle night
        (33, [45, 52, 57, 60]),  # Am
        (29, [45, 53, 57, 60]),  # F
        (31, [47, 55, 59, 62]),  # G
        (28, [44, 52, 56, 59]),  # E
        # A': solemn string pavane
        (33, [45, 52, 57, 60]),  # Am
        (38, [50, 53, 57, 62]),  # Dm
        (31, [47, 55, 59, 62]),  # G
        (36, [48, 52, 55, 60]),  # C
        # B: noble melancholy in F / Dm / E
        (29, [45, 53, 57, 60]),  # F
        (36, [48, 52, 55, 60]),  # C
        (38, [50, 53, 57, 62]),  # Dm
        (33, [45, 52, 57, 60]),  # Am
        # C: mist on the battlements
        (29, [45, 53, 57, 60]),  # F
        (38, [50, 53, 57, 62]),  # Dm
        (28, [44, 52, 56, 59]),  # E
        (28, [44, 52, 56, 59]),  # E
    ]

    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 4 * beat
        sparse = bar < 4 or bar >= 12
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 4 * beat, vol=0.16, slow_bow=0.55), pan=-0.30)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 4 * beat, vol=0.085, slow_bow=0.55), pan=0.25)
        if not sparse:
            _mix_circular(L, R, t0, synth_velvet_strings(ch[2], 4 * beat, vol=0.075, slow_bow=0.55), pan=0.40)

        # Warm Renaissance acoustic lute voicings (soft, woody, never tinny!)
        lute_steps = [(0.0, ch[0]), (1.0, ch[2]), (2.0, ch[1]), (3.0, ch[3])] if not sparse else [(0.0, ch[0]), (2.0, ch[2])]
        for off, m in lute_steps:
            _mix_circular(L, R, _human(rng, t0 + off * beat), synth_harp_or_piano(m, 1.8 * beat, vol=0.12, warmth=0.88), pan=0.28)

        # Deep muffled midnight watch-tower bell on bars 0, 8, 12
        if bar in (0, 8, 12):
            _mix_circular(L, R, t0, synth_mellow_celesta(57 if bar != 12 else 52, 3.6 * beat, vol=0.08), pan=-0.45)

    melody = [
        # A': solemn viola/cello line (bars 4-7)
        (16, 69, 2.0), (18, 67, 1.0), (19, 65, 1.0),
        (20, 62, 2.5), (22.5, 65, 1.5),
        (24, 67, 2.0), (26, 71, 1.0), (27, 69, 1.0),
        (28, 67, 3.6),
        # B: haunting upper register (bars 8-11)
        (32, 69, 2.0), (34, 72, 1.5), (35.5, 71, 0.5),
        (36, 67, 2.5), (38.5, 64, 1.5),
        (40, 65, 2.0), (42, 69, 1.5), (43.5, 67, 0.5),
        (44, 64, 3.6),
        # C: fading sigh on the ramparts (bars 12-15)
        (48, 65, 3.0), (52, 62, 3.0), (56, 64, 3.0), (60, 68, 3.5),
    ]
    for b, m, dur in melody:
        t0 = _human(rng, b * beat)
        _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.145, slow_bow=0.35), pan=-0.08)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.6, wet=0.40, seed=33)
    write_stereo_wav("cue3_hamlet.wav", L, R)


def gen_cue4_tempest() -> None:
    """Cue 4 — Prospero's Sea (60.0s, 4/4 at 80 BPM, C minor / Eb major)."""
    rng = np.random.default_rng(4004)
    bpm = 80.0
    beat = 60.0 / bpm
    bars = 20  # 80 beats = 60.0 seconds!
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: rolling ocean swell
        (36, [48, 55, 60, 63]),  # Cm
        (32, [44, 51, 56, 60]),  # Ab
        (34, [46, 53, 58, 62]),  # Bb
        (31, [43, 50, 55, 59]),  # G
        # A': tempest strings enter
        (36, [48, 55, 60, 63]),  # Cm
        (32, [44, 51, 56, 60]),  # Ab
        (29, [48, 53, 56, 60]),  # Fm
        (31, [43, 50, 55, 59]),  # G
        # B: majestic horizon in Eb major
        (39, [51, 55, 58, 63]),  # Eb
        (34, [46, 53, 58, 62]),  # Bb
        (36, [48, 55, 60, 63]),  # Cm
        (32, [44, 51, 56, 60]),  # Ab
        (29, [48, 53, 56, 60]),  # Fm
        (34, [46, 53, 58, 62]),  # Bb
        (39, [51, 55, 58, 63]),  # Eb
        (31, [43, 50, 55, 59]),  # G
        # C: calm island lagoon interlude
        (32, [44, 51, 56, 60]),  # Ab
        (36, [48, 55, 60, 63]),  # Cm
        (29, [48, 53, 56, 60]),  # Fm
        (31, [43, 50, 55, 59]),  # G
    ]

    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 4 * beat
        calm = bar >= 16
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 4 * beat, vol=0.16 if not calm else 0.12), pan=-0.28)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[2], 4 * beat, vol=0.08), pan=0.30)

        # Distant rolling ocean timpani (gentle low-end heartbeat)
        if not calm:
            _mix_circular(L, R, t0, synth_soft_drum(bass, vol=0.14), pan=-0.15)
            if bar % 2 == 1:
                _mix_circular(L, R, t0 + 2.5 * beat, synth_soft_drum(bass, vol=0.09), pan=-0.15)

        # Sweeping wave harp figures
        wave = [ch[0], ch[1], ch[2], ch[3], ch[2], ch[1], ch[2], ch[3]] if not calm else [ch[0], ch[2], ch[3], ch[2]]
        dt = 0.5 if not calm else 1.0
        for k, m in enumerate(wave):
            pan_sweep = -0.35 + 0.70 * (k / max(1, len(wave) - 1))
            _mix_circular(L, R, _human(rng, t0 + k * dt * beat), synth_harp_or_piano(m, 1.4 * beat, vol=0.105, warmth=0.84), pan=pan_sweep)

    melody = [
        # A' theme (bars 4-7)
        (16, 72, 2.0), (18, 74, 1.0), (19, 75, 1.0),
        (20, 72, 2.0), (22, 68, 2.0),
        (24, 69, 2.0), (26, 72, 1.0), (27, 74, 1.0),
        (28, 71, 3.6),
        # B soaring maritime theme in Eb (bars 8-15)
        (32, 75, 2.5), (34.5, 77, 1.5),
        (36, 74, 2.5), (38.5, 70, 1.5),
        (40, 72, 2.0), (42, 75, 2.0),
        (44, 72, 3.5),
        (48, 68, 2.0), (50, 72, 2.0),
        (52, 70, 2.0), (54, 74, 2.0),
        (56, 75, 3.5), (60, 74, 3.5),
        # C quiet flute over island shore (bars 16-19)
        (64, 72, 3.2), (68, 67, 3.2), (72, 68, 3.2), (76, 71, 3.4),
    ]
    for b, m, dur in melody:
        t0 = _human(rng, b * beat)
        if b >= 64:
            _mix_circular(L, R, t0, synth_wood_flute(m, dur * beat, vol=0.125, rng=rng), pan=0.05)
        else:
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.145), pan=0.0)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.4, wet=0.38, seed=44)
    write_stereo_wav("cue4_tempest.wav", L, R)


def gen_cue5_macbeth() -> None:
    """Cue 5 — Highland Mist (61.7s, 4/4 at 70 BPM, D Dorian)."""
    rng = np.random.default_rng(5005)
    bpm = 70.0
    beat = 60.0 / bpm
    bars = 18  # 72 beats ≈ 61.7 seconds!
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    # Continuous velvety Highland cello fifth-drone (D2 + A2) with slow breathing swell
    for bar in range(bars):
        t0 = bar * 4 * beat
        # Subtle chord shifts in Section B (bars 8-13), drone returns in C
        root = 38
        fifth = 45
        if bar in (8, 9):
            root, fifth = 36, 43  # C + G
        elif bar in (10, 11):
            root, fifth = 34, 41  # Bb + F
        elif bar == 12:
            root, fifth = 36, 43  # C + G

        _mix_circular(L, R, t0, synth_velvet_strings(root, 4.3 * beat, vol=0.145, slow_bow=0.65), pan=-0.35)
        _mix_circular(L, R, t0, synth_velvet_strings(fifth, 4.3 * beat, vol=0.105, slow_bow=0.65), pan=0.32)

        # Warm muted Highland bodhran pulse (drops out during misty intro/coda)
        if 4 <= bar < 14:
            _mix_circular(L, R, t0, synth_soft_drum(38, vol=0.15), pan=-0.10)
            _mix_circular(L, R, t0 + 2.0 * beat, synth_soft_drum(38, vol=0.09), pan=-0.10)
            if bar % 2 == 1:
                _mix_circular(L, R, t0 + 3.5 * beat, synth_soft_drum(45, vol=0.08), pan=0.10)

        # Sparse Celtic harp harmonics
        harp_notes = [50, 57, 62] if root == 38 else ([48, 55, 60] if root == 36 else [46, 53, 58])
        for idx, m in enumerate(harp_notes):
            _mix_circular(L, R, _human(rng, t0 + idx * 1.25 * beat), synth_harp_or_piano(m, 2.2 * beat, vol=0.105, warmth=0.86), pan=0.22)

    # Haunting Dorian wooden flute melody across A', B, and C
    melody = [
        # Bars 2-3: lone opening whistle call
        (8, 62, 2.5), (10.5, 65, 1.5), (12, 69, 3.6),
        # Bars 4-7: A' lament
        (16, 69, 2.0), (18, 72, 1.5), (19.5, 71, 0.5),
        (20, 69, 2.0), (22, 67, 2.0),
        (24, 65, 2.0), (26, 64, 1.0), (27, 62, 1.0),
        (28, 62, 3.6),
        # Bars 8-13: B moorland swell
        (32, 72, 2.5), (34.5, 74, 1.5),
        (36, 72, 2.0), (38, 67, 2.0),
        (40, 69, 2.5), (42.5, 65, 1.5),
        (44, 67, 3.6),
        (48, 67, 2.0), (50, 69, 2.0),
        (52, 65, 1.5), (53.5, 64, 0.5), (54, 62, 2.0),
        # Bars 14-17: C quiet fading mist
        (58, 69, 3.0), (62, 65, 3.0), (66, 62, 4.5),
    ]
    for b, m, dur in melody:
        t0 = _human(rng, b * beat)
        _mix_circular(L, R, t0, synth_wood_flute(m, dur * beat, vol=0.15, rng=rng), pan=-0.04)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.7, wet=0.40, seed=55)
    write_stereo_wav("cue5_macbeth.wav", L, R)


def gen_cue6_phantom() -> None:
    """Cue 6 — Paris Opera Nocturne (64.6s, 3/4 at 78 BPM, D minor).
    Grand warm pipe organ + romantic cello/violin waltz + candlelit felt-piano interlude.
    """
    rng = np.random.default_rng(6006)
    bpm = 78.0
    beat = 60.0 / bpm
    bars = 28  # 84 beats ≈ 64.6 seconds!
    n = int(bars * 3 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: Grand dark Opera House organ entrance (bars 0-7)
        (38, [50, 53, 57, 62]),  # Dm
        (38, [50, 53, 57, 62]),  # Dm
        (36, [48, 52, 55, 60]),  # C
        (34, [46, 50, 53, 58]),  # Bb
        (33, [45, 49, 52, 57]),  # A
        (34, [46, 50, 53, 58]),  # Bb
        (31, [46, 50, 55, 58]),  # Gm
        (33, [45, 49, 55, 57]),  # A7
        # A': Sweeping romantic strings join waltz (bars 8-15)
        (38, [50, 53, 57, 62]),  # Dm
        (36, [48, 52, 55, 60]),  # C
        (34, [46, 50, 53, 58]),  # Bb
        (33, [45, 49, 52, 57]),  # A
        (31, [46, 50, 55, 58]),  # Gm
        (38, [50, 53, 57, 62]),  # Dm
        (33, [45, 49, 52, 57]),  # A
        (38, [50, 53, 57, 62]),  # Dm
        # B: Soaring F major / Bb operatic aria (bars 16-23)
        (41, [53, 57, 60, 65]),  # F
        (36, [48, 52, 55, 60]),  # C
        (38, [50, 53, 57, 62]),  # Dm
        (33, [45, 52, 57, 60]),  # Am
        (34, [46, 50, 53, 58]),  # Bb
        (41, [53, 57, 60, 65]),  # F
        (31, [46, 50, 55, 58]),  # Gm
        (33, [45, 49, 55, 57]),  # A7
        # C: Intimate candlelit chandelier piano & cello interlude (bars 24-27)
        (38, [50, 53, 57, 62]),  # Dm
        (34, [46, 50, 53, 58]),  # Bb
        (31, [46, 50, 55, 58]),  # Gm
        (33, [45, 49, 55, 57]),  # A7
    ]

    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 3 * beat
        is_coda = bar >= 24
        is_organ = bar < 16

        if is_organ:
            _mix_circular(L, R, t0, synth_warm_organ(bass, 3.0 * beat, vol=0.14), pan=-0.18)
            _mix_circular(L, R, t0, synth_warm_organ(ch[1], 2.8 * beat, vol=0.07), pan=0.22)
        else:
            _mix_circular(L, R, t0, synth_velvet_strings(bass, 3.1 * beat, vol=0.15 if not is_coda else 0.11), pan=-0.28)
            _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 3.1 * beat, vol=0.08 if not is_coda else 0.06), pan=0.30)

        # Graceful 3/4 theater waltz felt-piano / harp pulse
        waltz = [ch[0], ch[2], ch[3]]
        for step, m in enumerate(waltz):
            v = 0.11 if step == 0 else 0.085
            _mix_circular(L, R, _human(rng, t0 + step * beat), synth_harp_or_piano(m, 1.3 * beat, vol=v, warmth=0.85), pan=0.26 if step != 1 else -0.15)

    motif = [
        # Bars 0-7: iconic chromatic Gothic organ descent
        (0, 74, 2.0), (2, 73, 0.5), (2.5, 72, 0.5),
        (3, 71, 0.5), (3.5, 70, 0.5), (4, 69, 2.0),
        (6, 72, 2.0), (8, 70, 1.0),
        (9, 69, 2.0), (11, 67, 1.0),
        (12, 69, 1.5), (13.5, 73, 1.5),
        (15, 74, 2.0), (17, 70, 1.0),
        (18, 70, 2.0), (20, 69, 1.0),
        (21, 69, 2.6),
        # Bars 8-15: soaring string waltz
        (24, 74, 2.0), (26, 77, 1.0),
        (27, 76, 2.0), (29, 72, 1.0),
        (30, 74, 2.0), (32, 70, 1.0),
        (33, 69, 2.6),
        (36, 70, 1.5), (37.5, 74, 0.5), (38, 77, 1.0),
        (39, 76, 2.0), (41, 74, 1.0),
        (42, 73, 2.5), (45, 74, 2.8),
        # Bars 16-23: grand F-major operatic chorus
        (48, 77, 2.0), (50, 76, 1.0),
        (51, 72, 2.0), (53, 74, 1.0),
        (54, 74, 2.0), (56, 72, 1.0),
        (57, 69, 2.6),
        (60, 70, 2.0), (62, 74, 1.0),
        (63, 77, 2.0), (65, 76, 1.0),
        (66, 74, 2.0), (68, 70, 1.0),
        (69, 73, 2.8),
        # Bars 24-27: hushed chandelier piano echo
        (72, 74, 2.5), (75, 70, 2.5), (78, 67, 2.5), (81, 69, 2.6),
    ]
    for b, m, dur in motif:
        t0 = _human(rng, b * beat)
        if b < 24:
            _mix_circular(L, R, t0, synth_warm_organ(m, dur * beat, vol=0.115), pan=0.04)
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.095), pan=-0.10)
        elif b < 72:
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.145), pan=-0.06)
        else:
            _mix_circular(L, R, t0, synth_harp_or_piano(m, dur * beat, vol=0.13, warmth=0.88), pan=0.0)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.8, wet=0.40, seed=66)
    write_stereo_wav("cue6_phantom.wav", L, R)


# ------------------------------------------------------------------
# ACT II SOUNDTRACKS (CUES 7–12 — ~60s STEREO CONCERT-HALL LOOPS)
# ------------------------------------------------------------------

def gen_cue7_oz() -> None:
    """Cue 7 — Emerald City Waltz (60.0s, 3/4 at 84 BPM, F major — whimsical & bright)."""
    rng = np.random.default_rng(7007)
    bpm = 84.0
    beat = 60.0 / bpm
    bars = 28  # 84 beats = 60.0s
    n = int(bars * 3 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: sunny Emerald Road waltz
        (41, [53, 57, 60, 65]), (43, [55, 58, 62, 67]), (36, [48, 55, 60, 64]), (41, [53, 57, 60, 65]),
        (46, [53, 58, 62, 65]), (41, [53, 57, 60, 65]), (43, [55, 58, 62, 67]), (36, [48, 55, 60, 64]),
        # A': lyrical flute melody
        (41, [53, 57, 60, 65]), (45, [52, 57, 60, 64]), (46, [53, 58, 62, 65]), (36, [48, 55, 60, 64]),
        (38, [50, 53, 57, 62]), (43, [55, 58, 62, 67]), (36, [48, 55, 60, 64]), (41, [53, 57, 60, 65]),
        # B: sparkling crystal spires in Bb / Dm / C
        (46, [53, 58, 62, 65]), (36, [48, 55, 60, 64]), (45, [52, 57, 60, 64]), (38, [50, 53, 57, 62]),
        (43, [55, 58, 62, 67]), (36, [48, 55, 60, 64]), (41, [53, 57, 60, 65]), (41, [53, 57, 60, 65]),
        # C: dreamy poppy-field interlude
        (46, [53, 58, 62, 65]), (41, [53, 57, 60, 65]), (43, [55, 58, 62, 67]), (36, [48, 55, 60, 64]),
    ]
    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 3 * beat
        coda = bar >= 24
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 3 * beat, vol=0.12 if not coda else 0.095), pan=-0.30)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 3 * beat, vol=0.065), pan=0.28)
        for s_i, m in enumerate([ch[0], ch[2], ch[3]]):
            _mix_circular(L, R, _human(rng, t0 + s_i * beat), synth_harp_or_piano(m, 1.35 * beat, vol=0.115 if s_i == 0 else 0.09, warmth=0.82), pan=0.22 if s_i != 1 else -0.18)
        if bar % 2 == 1:
            _mix_circular(L, R, _human(rng, t0 + 2 * beat), synth_mellow_celesta(ch[3] + 12, 1.6 * beat, vol=0.06), pan=0.45)

    mel = [
        (24, 65, 2.0), (26, 69, 1.0), (27, 72, 2.0), (29, 76, 1.0),
        (30, 74, 2.0), (32, 70, 1.0), (33, 72, 2.6),
        (36, 74, 1.5), (37.5, 72, 0.5), (38, 69, 1.0), (39, 70, 2.0), (41, 67, 1.0),
        (42, 69, 2.0), (44, 67, 1.0), (45, 65, 2.6),
        (48, 74, 2.0), (50, 77, 1.0), (51, 76, 2.0), (53, 72, 1.0),
        (54, 72, 2.0), (56, 69, 1.0), (57, 74, 2.6),
        (60, 70, 2.0), (62, 74, 1.0), (63, 72, 2.0), (65, 67, 1.0), (66, 69, 4.5),
        (72, 70, 2.5), (75, 69, 2.5), (78, 67, 2.5), (81, 67, 2.5),
    ]
    for b, m, dur in mel:
        _mix_circular(L, R, _human(rng, b * beat), synth_wood_flute(m, dur * beat, vol=0.14, rng=rng), pan=-0.05)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.1, wet=0.34, seed=71)
    write_stereo_wav("cue7_oz.wav", L, R)


def gen_cue8_cyrano() -> None:
    """Cue 8 — Parisian Chamber Minuet (60.0s, 3/4 at 84 BPM, G major / E minor)."""
    rng = np.random.default_rng(8008)
    bpm = 84.0
    beat = 60.0 / bpm
    bars = 28
    n = int(bars * 3 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        (43, [55, 59, 62, 67]), (40, [52, 55, 59, 64]), (36, [48, 55, 60, 64]), (38, [50, 57, 62, 66]),
        (43, [55, 59, 62, 67]), (47, [54, 59, 62, 66]), (36, [48, 55, 60, 64]), (38, [50, 57, 62, 66]),
        (43, [55, 59, 62, 67]), (40, [52, 55, 59, 64]), (45, [52, 57, 60, 64]), (38, [50, 57, 62, 66]),
        (43, [55, 59, 62, 67]), (36, [48, 55, 60, 64]), (38, [50, 57, 62, 66]), (43, [55, 59, 62, 67]),
        # B: poetic balcony serenade in Em / C / D
        (40, [52, 55, 59, 64]), (47, [54, 59, 62, 66]), (36, [48, 55, 60, 64]), (43, [55, 59, 62, 67]),
        (45, [52, 57, 60, 64]), (40, [52, 55, 59, 64]), (36, [48, 55, 60, 64]), (38, [50, 57, 62, 66]),
        # C: quiet lute & cello cadence
        (40, [52, 55, 59, 64]), (36, [48, 55, 60, 64]), (45, [52, 57, 60, 64]), (38, [50, 57, 62, 66]),
    ]
    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 3 * beat
        coda = bar >= 24
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 3 * beat, vol=0.13 if not coda else 0.10), pan=-0.34)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 3 * beat, vol=0.065), pan=0.30)
        arp = [ch[0], ch[1], ch[2], ch[3], ch[2], ch[1]] if not coda else [ch[0], ch[2], ch[3]]
        dt = 0.5 if not coda else 1.0
        for s_i, m in enumerate(arp):
            _mix_circular(L, R, _human(rng, t0 + s_i * dt * beat), synth_harp_or_piano(m, 1.25 * beat, vol=0.11, warmth=0.80), pan=0.20)

    mel = [
        (24, 71, 1.5), (25.5, 74, 0.5), (26, 79, 1.0), (27, 76, 2.0), (29, 71, 1.0),
        (30, 72, 1.5), (31.5, 74, 0.5), (32, 76, 1.0), (33, 74, 2.6),
        (36, 79, 2.0), (38, 76, 1.0), (39, 74, 2.0), (41, 72, 1.0),
        (42, 71, 1.5), (43.5, 69, 0.5), (44, 67, 1.0), (45, 71, 2.6),
        (48, 76, 2.0), (50, 79, 1.0), (51, 78, 2.0), (53, 74, 1.0),
        (54, 76, 2.0), (56, 72, 1.0), (57, 71, 2.6),
        (60, 72, 2.0), (62, 76, 1.0), (63, 74, 2.0), (65, 71, 1.0),
        (66, 72, 2.0), (68, 69, 1.0), (69, 74, 2.8),
        (72, 71, 2.5), (75, 72, 2.5), (78, 69, 2.5), (81, 69, 2.5),
    ]
    for b, m, dur in mel:
        t0 = _human(rng, b * beat)
        if 48 <= b < 72:
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.14), pan=-0.08)
        else:
            _mix_circular(L, R, t0, synth_wood_flute(m, dur * beat, vol=0.135, rng=rng), pan=-0.06)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.2, wet=0.35, seed=82)
    write_stereo_wav("cue8_cyrano.wav", L, R)


def gen_cue9_nutcracker() -> None:
    """Cue 9 — Sugarplum Chamber Dance (60.0s, 4/4 at 80 BPM, E minor / C major)."""
    rng = np.random.default_rng(9009)
    bpm = 80.0
    beat = 60.0 / bpm
    bars = 20  # 80 beats = 60.0s
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: delicate snow-globe celesta & pizzicato
        (40, [52, 55, 59, 64]), (36, [48, 52, 55, 60]), (45, [52, 57, 60, 64]), (47, [54, 59, 63, 66]),
        (40, [52, 55, 59, 64]), (43, [50, 55, 59, 62]), (36, [48, 52, 55, 60]), (47, [54, 59, 63, 66]),
        # B: warm Land of Sweets strings in C / G / Am / Em
        (36, [48, 52, 55, 60]), (43, [50, 55, 59, 62]), (45, [52, 57, 60, 64]), (40, [52, 55, 59, 64]),
        (41, [53, 57, 60, 65]), (36, [48, 52, 55, 60]), (38, [50, 53, 57, 62]), (47, [54, 59, 63, 66]),
        # C: quiet music-box winter lullaby
        (40, [52, 55, 59, 64]), (36, [48, 52, 55, 60]), (45, [52, 57, 60, 64]), (47, [54, 59, 63, 66]),
    ]
    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 4 * beat
        warm_b = 8 <= bar < 16
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 4 * beat, vol=0.14 if warm_b else 0.105), pan=-0.32)
        if warm_b:
            _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 4 * beat, vol=0.075), pan=0.28)
        # Soft harp/pizzicato walking pulse
        for step, m in enumerate([ch[0], ch[2], ch[1], ch[3]]):
            _mix_circular(L, R, _human(rng, t0 + step * beat), synth_harp_or_piano(m, 1.2 * beat, vol=0.11, warmth=0.86), pan=-0.22 + step * 0.15)
        # Gentle celesta droplets (never bright/harsh)
        if bar < 8 or bar >= 16:
            for k, m in enumerate([ch[3], ch[2], ch[1], ch[3]]):
                if k % 2 == 0 or bar >= 4:
                    _mix_circular(L, R, _human(rng, t0 + (k + 0.5) * beat), synth_mellow_celesta(m + 12, 1.5 * beat, vol=0.072), pan=0.36 if k % 2 == 0 else -0.32)

    mel = [
        (16, 76, 1.0), (17, 79, 1.0), (18, 76, 1.0), (19, 75, 1.0),
        (20, 74, 1.5), (21.5, 76, 0.5), (22, 72, 2.0),
        (24, 71, 1.5), (25.5, 72, 0.5), (26, 74, 1.0), (27, 71, 1.0),
        (28, 71, 3.4),
        (32, 72, 2.0), (34, 76, 2.0), (36, 74, 2.0), (38, 79, 2.0),
        (40, 76, 2.0), (42, 72, 2.0), (44, 71, 3.5),
        (48, 77, 2.0), (50, 76, 2.0), (52, 72, 2.0), (54, 74, 2.0),
        (56, 74, 2.0), (58, 72, 2.0), (60, 71, 3.6),
    ]
    for b, m, dur in mel:
        _mix_circular(L, R, _human(rng, b * beat), synth_wood_flute(m, dur * beat, vol=0.135, rng=rng), pan=0.04)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.3, wet=0.36, seed=93)
    write_stereo_wav("cue9_nutcracker.wav", L, R)


def gen_cue10_faust() -> None:
    """Cue 10 — Alchemist's Nocturne (60.0s, 4/4 at 64 BPM, C minor)."""
    rng = np.random.default_rng(1010)
    bpm = 64.0
    beat = 60.0 / bpm
    bars = 16  # 64 beats = 60.0s
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        (36, [48, 55, 60, 63]), (32, [44, 51, 56, 60]), (31, [43, 50, 55, 59]), (36, [48, 55, 60, 63]),
        (36, [48, 55, 60, 63]), (29, [48, 53, 56, 60]), (32, [44, 51, 56, 60]), (31, [43, 50, 55, 59]),
        # B: dark Romantic organ & cello swell
        (39, [51, 55, 58, 63]), (32, [44, 51, 56, 60]), (34, [46, 53, 58, 62]), (36, [48, 55, 60, 63]),
        # C: candlelit study felt-piano meditation
        (29, [48, 53, 56, 60]), (32, [44, 51, 56, 60]), (31, [43, 50, 55, 59]), (31, [43, 50, 55, 59]),
    ]
    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 4 * beat
        organ_b = 8 <= bar < 12
        if organ_b:
            _mix_circular(L, R, t0, synth_warm_organ(bass, 4.0 * beat, vol=0.14), pan=-0.15)
            _mix_circular(L, R, t0, synth_warm_organ(ch[1], 3.8 * beat, vol=0.07), pan=0.22)
        else:
            _mix_circular(L, R, t0, synth_velvet_strings(bass, 4.1 * beat, vol=0.155, slow_bow=0.55), pan=-0.30)
            _mix_circular(L, R, t0, synth_velvet_strings(ch[2], 4.1 * beat, vol=0.075, slow_bow=0.55), pan=0.32)

        for idx, m in enumerate([ch[0], ch[1], ch[2], ch[3]]):
            _mix_circular(L, R, _human(rng, t0 + idx * beat), synth_harp_or_piano(m, 1.9 * beat, vol=0.115, warmth=0.88), pan=0.25 - idx * 0.14)

    mel = [
        (16, 72, 2.0), (18, 71, 1.0), (19, 72, 1.0), (20, 68, 2.5), (22.5, 67, 1.5),
        (24, 68, 2.0), (26, 72, 1.5), (27.5, 74, 0.5), (28, 71, 3.6),
        (32, 75, 2.5), (34.5, 74, 1.5), (36, 72, 2.5), (38.5, 68, 1.5),
        (40, 70, 2.0), (42, 74, 2.0), (44, 72, 3.6),
        (48, 68, 3.0), (52, 67, 3.0), (56, 65, 3.0), (60, 67, 3.5),
    ]
    for b, m, dur in mel:
        _mix_circular(L, R, _human(rng, b * beat), synth_velvet_strings(m, dur * beat, vol=0.145), pan=-0.06)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.7, wet=0.40, seed=104)
    write_stereo_wav("cue10_faust.wav", L, R)


def gen_cue11_swan_lake() -> None:
    """Cue 11 — Moonlit Lake Adagio (64.0s, 4/4 at 60 BPM, B minor — lush ballet adagio)."""
    rng = np.random.default_rng(1111)
    bpm = 60.0
    beat = 60.0 / bpm
    bars = 16  # 64 beats = 64.0s
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        (35, [47, 54, 59, 62]), (40, [52, 55, 59, 64]), (42, [49, 54, 58, 61]), (35, [47, 54, 59, 62]),
        (35, [47, 54, 59, 62]), (43, [50, 55, 59, 62]), (40, [52, 55, 59, 64]), (42, [49, 54, 58, 61]),
        # B: soaring D major / G / Em swan flight
        (38, [50, 57, 62, 66]), (45, [52, 57, 61, 64]), (35, [47, 54, 59, 62]), (43, [50, 55, 59, 62]),
        # C: glassy lakeside harp reflection
        (40, [52, 55, 59, 64]), (35, [47, 54, 59, 62]), (43, [50, 55, 59, 62]), (42, [49, 54, 58, 61]),
    ]
    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 4 * beat
        coda = bar >= 12
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 4.2 * beat, vol=0.155 if not coda else 0.11, slow_bow=0.55), pan=-0.30)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 4.2 * beat, vol=0.085 if not coda else 0.06, slow_bow=0.55), pan=0.30)
        # Shimmering Romantic ballet harp triplets across the water
        arp = [ch[0], ch[1], ch[2], ch[3], ch[2], ch[1], ch[2], ch[3]]
        for k, m in enumerate(arp):
            _mix_circular(L, R, _human(rng, t0 + k * 0.5 * beat), synth_harp_or_piano(m, 1.5 * beat, vol=0.11 if not coda else 0.095, warmth=0.86), pan=-0.32 + k * 0.09)

    # Expressive solo flute/oboe Swan motif
    mel = [
        (4, 78, 2.5), (6.5, 74, 0.75), (7.25, 71, 0.75), (8, 73, 2.5), (10.5, 71, 1.5), (12, 71, 3.6),
        (16, 78, 2.0), (18, 76, 1.0), (19, 74, 1.0), (20, 76, 2.0), (22, 74, 1.0), (23, 71, 1.0),
        (24, 72, 2.0), (26, 71, 2.0), (28, 70, 3.6),
        (32, 74, 2.0), (34, 78, 1.0), (35, 81, 1.0), (36, 79, 2.5), (38.5, 76, 1.5),
        (40, 78, 2.0), (42, 74, 2.0), (44, 71, 3.6),
        (48, 76, 3.0), (52, 74, 3.0), (56, 71, 3.0), (60, 70, 3.6),
    ]
    for b, m, dur in mel:
        t0 = _human(rng, b * beat)
        if 32 <= b < 48:
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.145), pan=-0.04)
        else:
            _mix_circular(L, R, t0, synth_wood_flute(m, dur * beat, vol=0.145, rng=rng), pan=0.05)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.8, wet=0.40, seed=115)
    write_stereo_wav("cue11_swan_lake.wav", L, R)


def gen_cue12_othello() -> None:
    """Cue 12 — Venetian Grand Canal Concerto (64.0s, 4/4 at 75 BPM, D minor -> D major)."""
    rng = np.random.default_rng(1212)
    bpm = 75.0
    beat = 60.0 / bpm
    bars = 20  # 80 beats = 64.0s
    n = int(bars * 4 * beat * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)

    prog = [
        # A: Noble Venetian Baroque concerto opening
        (38, [50, 57, 62, 65]), (34, [46, 53, 58, 62]), (36, [48, 55, 60, 64]), (33, [45, 52, 57, 61]),
        (38, [50, 57, 62, 65]), (43, [50, 55, 58, 62]), (34, [46, 53, 58, 62]), (33, [45, 52, 57, 61]),
        # B: Dramatic Grand Canal climax (organ + full strings + timpani)
        (41, [53, 57, 60, 65]), (36, [48, 55, 60, 64]), (38, [50, 57, 62, 65]), (34, [46, 53, 58, 62]),
        (43, [50, 55, 58, 62]), (38, [50, 57, 62, 65]), (33, [45, 52, 57, 61]), (38, [50, 57, 62, 66]),  # Picardy D major glow!
        # C: Lantern-lit canal reflections returning to Dm
        (34, [46, 53, 58, 62]), (43, [50, 55, 58, 62]), (38, [50, 57, 62, 65]), (33, [45, 52, 57, 61]),
    ]
    for bar, (bass, ch) in enumerate(prog):
        t0 = bar * 4 * beat
        grand = 8 <= bar < 16
        coda = bar >= 16
        _mix_circular(L, R, t0, synth_velvet_strings(bass, 4.1 * beat, vol=0.16 if not coda else 0.115), pan=-0.30)
        _mix_circular(L, R, t0, synth_velvet_strings(ch[1], 4.1 * beat, vol=0.085 if not coda else 0.06), pan=0.28)
        if grand:
            _mix_circular(L, R, t0, synth_warm_organ(bass, 3.8 * beat, vol=0.11), pan=0.0)
            _mix_circular(L, R, t0, synth_soft_drum(bass, vol=0.15), pan=-0.12)
            if bar % 2 == 1:
                _mix_circular(L, R, t0 + 2.0 * beat, synth_soft_drum(bass, vol=0.10), pan=0.12)

        # Venetian continuo harp arpeggio
        seq = [ch[0], ch[2], ch[1], ch[3], ch[2], ch[0], ch[1], ch[3]] if not coda else [ch[0], ch[2], ch[3], ch[1]]
        dt = 0.5 if not coda else 1.0
        for k, m in enumerate(seq):
            _mix_circular(L, R, _human(rng, t0 + k * dt * beat), synth_harp_or_piano(m, 1.4 * beat, vol=0.105, warmth=0.84), pan=0.26 if k % 2 == 0 else -0.22)

    mel = [
        (16, 74, 2.0), (18, 76, 1.0), (19, 77, 1.0), (20, 74, 2.0), (22, 70, 2.0),
        (24, 70, 2.0), (26, 74, 1.5), (27.5, 72, 0.5), (28, 73, 3.6),
        (32, 77, 2.0), (34, 79, 1.0), (35, 81, 1.0), (36, 79, 2.0), (38, 76, 2.0),
        (40, 77, 2.0), (42, 74, 2.0), (44, 70, 3.5),
        (48, 74, 2.0), (50, 77, 2.0), (52, 76, 2.0), (54, 74, 2.0),
        (56, 73, 2.5), (58.5, 76, 1.5), (60, 78, 3.8),  # Radiant D-major F# climax
        (64, 74, 3.0), (68, 70, 3.0), (72, 69, 3.0), (76, 69, 3.5),
    ]
    for b, m, dur in mel:
        t0 = _human(rng, b * beat)
        if b >= 64:
            _mix_circular(L, R, t0, synth_wood_flute(m, dur * beat, vol=0.13, rng=rng), pan=-0.05)
        else:
            _mix_circular(L, R, t0, synth_velvet_strings(m, dur * beat, vol=0.15), pan=-0.05)

    L, R = apply_concert_hall_reverb(L, R, rt60=2.6, wet=0.38, seed=126)
    write_stereo_wav("cue12_othello.wav", L, R)


# ------------------------------------------------------------------
# CRISP, WARM THEATER BOOTH SFX (Stereo 32 kHz)
# ------------------------------------------------------------------

def gen_sfx() -> None:
    rng = np.random.default_rng(777)

    # 1. Dimmer switch tactile mechanical clack
    dur = 0.09
    t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
    s1 = np.sin(2 * math.pi * 480 * t) * np.exp(-85 * t) * 0.55
    s2 = np.where(t > 0.015, np.sin(2 * math.pi * 960 * np.maximum(0, t - 0.015)) * np.exp(-115 * np.maximum(0, t - 0.015)), 0) * 0.45
    n1 = rng.standard_normal(t.size) * 0.14 * np.exp(-95 * t)
    sig = _warm_spectral_filter(s1 + s2 + n1, low_shelf_db=1.0, cutoff_hz=3200.0)
    write_stereo_wav("sfx_switch.wav", sig, sig, target_peak=0.68)

    # 2. Brass rail smooth slide + warm detent click
    dur = 0.15
    t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
    slide = rng.standard_normal(t.size) * 0.08 * np.sin(math.pi * np.minimum(1.0, t / 0.095))
    dt = np.maximum(0.0, t - 0.068)
    detent = np.where(t >= 0.068, (np.sin(2 * math.pi * 420 * dt) + 0.4 * np.sin(2 * math.pi * 840 * dt)) * np.exp(-62 * dt), 0.0)
    sig = _warm_spectral_filter(slide + detent * 0.65, low_shelf_db=2.0, cutoff_hz=2600.0)
    write_stereo_wav("sfx_rail.wav", sig, sig, target_peak=0.66)

    # 3. Gobo brass card slot-in
    dur = 0.17
    t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
    ring = (np.sin(2 * math.pi * 660 * t) * 0.35 + np.sin(2 * math.pi * 1320 * t) * 0.18) * np.exp(-32 * t)
    thud = np.sin(2 * math.pi * 200 * t) * np.exp(-44 * t) * 0.55
    sig = _warm_spectral_filter(ring + thud, low_shelf_db=2.0, cutoff_hz=2800.0)
    write_stereo_wav("sfx_gobo_slot.wav", sig, sig, target_peak=0.68)

    # 4. Gobo rotate / flip soft click
    dur = 0.10
    t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
    f = 340 + 460 * (t / dur)
    tone = np.sin(2 * math.pi * np.cumsum(f) / SAMPLE_RATE) * np.exp(-38 * t) * 0.42
    snap = rng.standard_normal(t.size) * 0.12 * np.exp(-75 * t)
    sig = _warm_spectral_filter(tone + snap, low_shelf_db=1.0, cutoff_hz=2800.0)
    write_stereo_wav("sfx_gobo_flip.wav", sig, sig, target_peak=0.62)

    # 5. Master blackout / curtain breaker thump
    dur = 0.16
    t = np.arange(int(dur * SAMPLE_RATE)) / SAMPLE_RATE
    thump = np.sin(2 * math.pi * np.cumsum(155 - 55 * t) / SAMPLE_RATE) * np.exp(-26 * t) * 0.72
    dt = np.maximum(0.0, t - 0.022)
    latch = np.where(t > 0.022, np.sin(2 * math.pi * 720 * dt) * np.exp(-85 * dt), 0.0) * 0.28
    sig = _warm_spectral_filter(thump + latch, low_shelf_db=3.0, cutoff_hz=2400.0)
    write_stereo_wav("sfx_blackout.wav", sig, sig, target_peak=0.72)

    # 6. Curtain Up! Warm orchestral chord swell + lush stereo theater applause
    dur = 3.6
    n = int(dur * SAMPLE_RATE)
    L, R = np.zeros(n), np.zeros(n)
    for m, pan in [(38, -0.35), (50, -0.2), (57, 0.15), (62, -0.1), (66, 0.25), (69, 0.05), (74, -0.25)]:
        _mix_linear(L, R, 0.02, synth_velvet_strings(m, 2.9, vol=0.12, slow_bow=0.28), pan=pan)
    for idx, m in enumerate([62, 66, 69, 74, 78]):
        _mix_linear(L, R, 0.05 + idx * 0.08, synth_harp_or_piano(m, 1.8, vol=0.11, warmth=0.85), pan=-0.3 + idx * 0.15)

    # Lush warm stereo audience applause (independent L/R filtered noise beds)
    t = np.arange(n) / SAMPLE_RATE
    app_env = np.where(t < 0.20, 0.0, np.minimum(1.0, (t - 0.20) / 0.55) * np.where(t < 2.3, 1.0, np.maximum(0.0, (dur - t) / 1.3)))
    mod_l = 0.70 + 0.30 * np.sin(2 * math.pi * 9.3 * t) * np.sin(2 * math.pi * 6.1 * t)
    mod_r = 0.70 + 0.30 * np.sin(2 * math.pi * 8.7 * t + 1.1) * np.sin(2 * math.pi * 5.8 * t)
    app_l = _warm_spectral_filter(rng.standard_normal(n) * app_env * mod_l, low_shelf_db=-2.0, cutoff_hz=2100.0)
    app_r = _warm_spectral_filter(rng.standard_normal(n) * app_env * mod_r, low_shelf_db=-2.0, cutoff_hz=2100.0)
    L += app_l * 0.16
    R += app_r * 0.16
    write_stereo_wav("sfx_curtain_up.wav", L, R, target_peak=0.82)


def generate_act2() -> None:
    print("Synthesizing 6 lush stereo ~60s Act II theater soundtracks...")
    gen_cue7_oz()
    print("  [7/12] The Wizard of Oz — Emerald City Waltz (60s)")
    gen_cue8_cyrano()
    print("  [8/12] Cyrano de Bergerac — Parisian Chamber Minuet (60s)")
    gen_cue9_nutcracker()
    print("  [9/12] The Nutcracker — Sugarplum Chamber Dance (60s)")
    gen_cue10_faust()
    print("  [10/12] Faust — Alchemist's Nocturne (60s)")
    gen_cue11_swan_lake()
    print("  [11/12] Swan Lake — Moonlit Lake Adagio (64s)")
    gen_cue12_othello()
    print("  [12/12] Othello — Venetian Grand Canal Concerto (64s)")
    print(f"Act II audio saved to {OUT_DIR}")


def generate_all() -> None:
    print("Synthesizing 6 lush stereo ~60s Act I theater soundtracks...")
    gen_cue1_romeo_juliet()
    print("  [1/12] Romeo & Juliet — Verona Moonlight Nocturne (~68s)")
    gen_cue2_midsummer()
    print("  [2/12] A Midsummer Night's Dream — Enchanted Woodland Nocturne (60s)")
    gen_cue3_hamlet()
    print("  [3/12] Hamlet — Elsinore Renaissance Pavane (60s)")
    gen_cue4_tempest()
    print("  [4/12] The Tempest — Prospero's Sea (60s)")
    gen_cue5_macbeth()
    print("  [5/12] Macbeth — Highland Mist (~62s)")
    gen_cue6_phantom()
    print("  [6/12] The Phantom of the Opera — Paris Opera Nocturne (~65s)")
    generate_act2()
    print("Synthesizing warm stereo theater SFX...")
    gen_sfx()
    print(f"All audio saved to {OUT_DIR}")


if __name__ == "__main__":
    import sys
    if "--act2" in sys.argv:
        generate_act2()
    else:
        generate_all()
