"""Built-in background music, so nobody has to find a song.

When a clip's original sound is removed (to get rid of licensed music) and you have not chosen your own track, the app adds one
of these. They are made right here from simple sounds (kick, bass, pads, a little melody): nothing is downloaded and nothing
is copyrighted, so they are safe to put under any video. Each one is a seamless loop of 30 to 40 seconds, made on first use
and kept in the app's folder.

Three moods: "hype" (fast, driving: for the biggest moments), "dark" (slow, heavy: tense chases and shoot-outs) and
"chill" (calm and warm: character moments). "auto" picks one from how strong the clip is."""
from __future__ import annotations

import os
import wave
from pathlib import Path

import numpy as np

SR = 44100
STYLES = ("hype", "dark", "chill")
VERSION = 1                                  # bump it when the sound changes, so old files are made again
PRESETS = {"hype": ("Hype", "Fast and driving"), "dark": ("Dark", "Slow and heavy"), "chill": ("Chill", "Calm and warm")}      # what the Music page shows
LENGTH = {"hype": 30.0, "dark": 32.0, "chill": 38.4}      # seconds in one loop


# ------------------------------------------------------------------------------------------------ sounds
def _t(n: int) -> np.ndarray:
    return np.arange(n) / SR


def _kick(strength: float = 1.0) -> np.ndarray:
    t = _t(int(0.4 * SR))
    freq = 42 + 120 * np.exp(-t / 0.035)
    body = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t / 0.13)
    click = np.exp(-t / 0.004) * 0.35
    return (body + click) * strength


def _noise_burst(rng, seconds: float, decay: float, bright: int = 1) -> np.ndarray:
    n = int(seconds * SR)
    x = rng.standard_normal(n)
    for _ in range(bright):                  # each difference removes more of the low end: brighter noise
        x = np.diff(x, prepend=0.0)
    return x * np.exp(-_t(n) / decay)


def _clap(rng) -> np.ndarray:
    x = _noise_burst(rng, 0.22, 0.05, bright=1)
    return x / (np.abs(x).max() + 1e-9) * 0.55


def _hat(rng, open_: bool = False) -> np.ndarray:
    x = _noise_burst(rng, 0.2 if open_ else 0.06, 0.09 if open_ else 0.018, bright=2)
    return x / (np.abs(x).max() + 1e-9) * (0.22 if open_ else 0.28)


def _tone(freq: float, seconds: float, harmonics: int = 6, decay: float | None = None, attack: float = 0.004) -> np.ndarray:
    """A warm note: a few harmonics that fade out faster the higher they are."""
    n = int(seconds * SR)
    t = _t(n)
    out = np.zeros(n)
    for k in range(1, harmonics + 1):
        if freq * k > 9000:
            break
        out += np.sin(2 * np.pi * freq * k * t) / (k ** 1.3) * np.exp(-t * (k - 1) * 1.5 / max(seconds, 0.1))
    env = np.minimum(1.0, t / attack) * (np.exp(-t / decay) if decay else 1.0)
    fade = np.minimum(1.0, (seconds - t) / 0.02)
    return out * env * np.clip(fade, 0, 1)


def _pad(freqs, seconds: float) -> np.ndarray:
    """A slow, soft chord: each note doubled and slightly out of tune with itself."""
    n = int(seconds * SR)
    t = _t(n)
    out = np.zeros(n)
    for f in freqs:
        for detune in (-0.004, 0.004):
            out += np.sin(2 * np.pi * f * (1 + detune) * t) + 0.3 * np.sin(2 * np.pi * 2 * f * (1 + detune) * t)
    env = np.minimum(1.0, t / 0.35) * np.clip((seconds - t) / 0.35, 0, 1)
    return out * env / (len(freqs) * 2.0)


def _place(buf: np.ndarray, sound: np.ndarray, pos: int, gain: float = 1.0) -> None:
    """Add a sound into a loop at a position; whatever runs past the end wraps round to the start, so the loop is seamless."""
    n = len(buf)
    pos %= n
    first = min(len(sound), n - pos)
    buf[pos:pos + first] += sound[:first] * gain
    rest = len(sound) - first
    while rest > 0:
        chunk = min(rest, n)
        buf[:chunk] += sound[first:first + chunk] * gain
        first += chunk
        rest -= chunk


def _pump(n: int, kicks: list[int], depth: float, release: float) -> np.ndarray:
    """The "pumping" volume dip after each kick that makes bass and pads breathe with the beat."""
    gain = np.ones(n)
    dip = depth * np.exp(-_t(int(release * 5 * SR)) / release)
    for k in kicks:
        _place(gain, -dip, k)
    return np.clip(gain, 0.0, 1.0)


# ------------------------------------------------------------------------------------------------ the three moods
def _hype(rng) -> tuple[np.ndarray, np.ndarray]:
    bpm, bars = 128, 16
    beat = 60 / bpm * SR
    step = beat / 4
    n = int(bars * 4 * beat)
    drums, bass, pad, lead = (np.zeros(n) for _ in range(4))
    chords = [(55.0, (220.0, 261.63, 329.63)), (43.65, (174.61, 220.0, 261.63)), (65.41, (261.63, 329.63, 392.0)), (49.0, (196.0, 246.94, 293.66))]
    kicks = []
    kick, clap, hat, ohat = _kick(), _clap(rng), _hat(rng), _hat(rng, True)
    for bar in range(bars):
        root, chord = chords[bar % 4]
        b0 = bar * 4 * beat
        for q in range(4):
            kicks.append(int(b0 + q * beat))
            _place(drums, kick, int(b0 + q * beat), 0.95)
            _place(drums, ohat, int(b0 + q * beat + beat / 2), 0.7)
            if q in (1, 3):
                _place(drums, clap, int(b0 + q * beat), 0.8)
        for s in range(16):
            if s % 2 == 1 or bar >= 4:
                _place(drums, hat, int(b0 + s * step), 0.5 if s % 4 else 0.3)
        for s in (2, 3, 6, 7, 10, 11, 14, 15):                        # a rolling bass line that leaves a gap on the beat
            _place(bass, _tone(root * (2 if s in (7, 15) else 1), 0.2, 5, decay=0.14), int(b0 + s * step), 0.9)
        _place(pad, _pad(chord, 4 * beat / SR + 0.1), int(b0), 0.55)
        if bar >= 4:                                                   # from the fifth bar a plucked arpeggio joins
            notes = [chord[0], chord[1], chord[2], chord[1] * 2]
            for s in range(16):
                _place(lead, _tone(notes[s % 4] * 2, 0.16, 4, decay=0.09), int(b0 + s * step), 0.36 if s % 4 == 0 else 0.26)
    side = _pump(n, kicks, 0.65, 0.16)
    return drums, (bass + pad * 0.8 + lead) * side


def _dark(rng) -> tuple[np.ndarray, np.ndarray]:
    bpm, bars = 90, 12
    beat = 60 / bpm * SR
    n = int(bars * 4 * beat)
    drums, low, pad, ping = (np.zeros(n) for _ in range(4))
    kick, clap, hat = _kick(1.0), _clap(rng), _hat(rng)
    kicks = []
    chords = [(36.71, (146.83, 174.61, 220.0)), (36.71, (146.83, 174.61, 220.0)), (29.14, (116.54, 146.83, 174.61)), (32.7, (130.81, 164.81, 196.0))]
    for bar in range(bars):
        root, chord = chords[bar % 4]
        b0 = bar * 4 * beat
        for q in (0, 2):                                               # half-time: heavy and slow
            kicks.append(int(b0 + q * beat))
            _place(drums, kick, int(b0 + q * beat), 1.0)
        _place(drums, clap, int(b0 + 2 * beat), 0.7)
        for e in range(8):
            _place(drums, hat, int(b0 + e * beat / 2), 0.28 if e % 2 else 0.18)
        _place(low, _tone(root, 4 * beat / SR, 4, attack=0.05), int(b0), 1.1)
        _place(pad, _pad(chord, 4 * beat / SR + 0.2), int(b0), 0.5)
        if bar % 2 == 1:                                               # a cold, high note now and then
            _place(ping, _tone(chord[2] * 4, 1.6, 3, decay=0.5), int(b0 + 1.5 * beat), 0.22)
    return drums, (low + pad) * _pump(n, kicks, 0.5, 0.25) + ping


def _chill(rng) -> tuple[np.ndarray, np.ndarray]:
    bpm, bars = 100, 16
    beat = 60 / bpm * SR
    n = int(bars * 4 * beat)
    drums, bass, pad, mel = (np.zeros(n) for _ in range(4))
    kick, clap, hat = _kick(0.8), _clap(rng), _hat(rng)
    kicks = []
    chords = [(65.41, (261.63, 329.63, 392.0, 493.88)), (55.0, (220.0, 261.63, 329.63, 392.0)),
              (43.65, (174.61, 220.0, 261.63, 329.63)), (49.0, (196.0, 246.94, 293.66, 349.23))]
    scale = [523.25, 587.33, 659.25, 783.99, 880.0]                     # a gentle pentatonic: any order sounds fine
    for bar in range(bars):
        root, chord = chords[bar % 4]
        b0 = bar * 4 * beat
        for q, at in ((0, 0.0), (2, 0.5)):
            kicks.append(int(b0 + (q + at) * beat))
            _place(drums, kick, int(b0 + (q + at) * beat), 0.7)
        _place(drums, clap, int(b0 + beat), 0.5)
        _place(drums, clap, int(b0 + 3 * beat), 0.5)
        for e in range(8):
            _place(drums, hat, int(b0 + e * beat / 2 + (beat / 12 if e % 2 else 0)), 0.3 if e % 2 else 0.2)   # a little swing
        _place(bass, _tone(root, 1.7 * beat / SR, 4, decay=0.6), int(b0), 0.9)
        _place(bass, _tone(root * 1.5, 0.9 * beat / SR, 4, decay=0.4), int(b0 + 2.5 * beat), 0.6)
        _place(pad, _pad(chord, 4 * beat / SR + 0.2), int(b0), 0.6)
        for e in range(8):
            if rng.random() < 0.55:
                _place(mel, _tone(float(rng.choice(scale)), 0.5, 4, decay=0.22), int(b0 + e * beat / 2), 0.2)
    return drums, (bass + pad + mel) * _pump(n, kicks, 0.35, 0.2)


_MAKERS = {"hype": _hype, "dark": _dark, "chill": _chill}


def make_track(style: str, seed: int = 7) -> np.ndarray:
    """A stereo loop as float samples shape (n, 2), peak just under full scale, about as loud as a normal song under a voice-over."""
    rng = np.random.default_rng(seed)
    drums, rest = _MAKERS[style](rng)
    mono = drums + rest
    delay = int(0.011 * SR)                                              # the melodic part a hair later on one side: wide, not mono
    left = drums + rest
    right = drums + np.roll(rest, delay)
    out = np.stack([left, right], axis=1)
    out = np.tanh(out * 1.1)                                             # soft limiting: loud hits never clip
    rms = float(np.sqrt(np.mean(out ** 2))) + 1e-9
    out = out * (10 ** (-17 / 20) / rms)                                 # about -17 dB average
    peak = float(np.abs(out).max())
    if peak > 0.89:
        out = out * (0.89 / peak)
    del mono
    return out.astype(np.float32)


def write_wav(path: Path, samples: np.ndarray) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def ensure_track(folder: Path | str, style: str) -> Path:
    """The file for a mood, made now if it does not exist yet (a couple of seconds the first time)."""
    if style not in STYLES:
        raise ValueError(f"unknown music style: {style}")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"auto_{style}_v{VERSION}.wav"
    if not path.is_file() or path.stat().st_size < 100_000:
        tmp = path.with_name(path.name + ".tmp")
        write_wav(tmp, make_track(style))
        os.replace(tmp, path)
    return path


def pick_style(setting: str | None, clip_score: float = 0.0) -> str | None:
    """Which mood to use for a clip: the one asked for, or by how strong the clip is ("auto"); None for no automatic music."""
    if setting in STYLES:
        return setting
    if setting == "off":
        return None
    return "hype" if clip_score >= 70 else "dark" if clip_score >= 45 else "chill"
