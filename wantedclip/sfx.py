"""Sound effects, made inside the app (like the automatic music): whoosh, hit, boom, riser, ding, pop, air horn, scratch.

They are simple synthesised sounds, so nothing is copyrighted and there is nothing to download. You can also add your own sound
file. A clip keeps a list of effects ({name, at, vol}); the export mixes each one in at its moment."""
from __future__ import annotations

import os
import re
import wave
from pathlib import Path

import numpy as np

SR = 44100
VERSION = 1

LIBRARY = {
    "whoosh": "Whoosh (a quick swish for a cut)",
    "hit": "Hit (a punchy thud)",
    "boom": "Boom (a deep, long impact)",
    "riser": "Riser (builds up for 2 seconds)",
    "ding": "Ding (a bright bell)",
    "pop": "Pop (a tiny click)",
    "airhorn": "Air horn",
    "scratch": "Record scratch",
}
MAX_PER_CLIP = 20
MAX_CUSTOM_BYTES = 6 * 1024 * 1024
CUSTOM_TYPES = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus")


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(SR * seconds)) / SR


def _sweep_lowpass(x: np.ndarray, f0: float, f1: float) -> np.ndarray:
    """A one-pole low-pass whose cut-off moves from f0 to f1 Hz over the sound."""
    f = np.geomspace(max(20.0, f0), max(20.0, f1), len(x))
    a = 1.0 - np.exp(-2.0 * np.pi * f / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += a[i] * (x[i] - acc)
        y[i] = acc
    return y


def _norm(x: np.ndarray, peak: float = 0.85) -> np.ndarray:
    m = float(np.max(np.abs(x))) or 1.0
    return (x / m * peak).astype(np.float32)


def _noise(seconds: float, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(int(SR * seconds)).astype(np.float64)


def make(name: str) -> np.ndarray:
    """One effect as mono floats in [-1, 1], the same every time."""
    if name == "whoosh":
        t = _t(0.9)
        n = _noise(0.9, 11)
        band = _sweep_lowpass(n, 400, 6000) - _sweep_lowpass(n, 150, 1500)
        env = np.sin(np.pi * np.clip(t / 0.9, 0, 1)) ** 2.2
        return _norm(band * env)
    if name == "hit":
        t = _t(0.45)
        sine = np.sin(2 * np.pi * np.cumsum(45 + 90 * np.exp(-t * 18)) / SR)
        click = _sweep_lowpass(_noise(0.45, 5), 6000, 300) * np.exp(-t * 60)
        return _norm((sine * 1.0 + click * 0.8) * np.exp(-t * 8))
    if name == "boom":
        t = _t(1.6)
        sine = np.sin(2 * np.pi * np.cumsum(28 + 70 * np.exp(-t * 5)) / SR)
        rumble = _sweep_lowpass(_noise(1.6, 7), 260, 60) * 2.5
        return _norm((sine + rumble * 0.6) * np.exp(-t * 2.1) * np.minimum(1.0, t * 80))
    if name == "riser":
        t = _t(2.0)
        n = _sweep_lowpass(_noise(2.0, 3), 200, 9000)
        tone = np.sin(2 * np.pi * np.cumsum(180 * np.exp(t * 1.4)) / SR)
        env = (t / 2.0) ** 1.6
        return _norm((n * 0.7 + tone * 0.25) * env * np.minimum(1.0, (2.0 - t) * 40))
    if name == "ding":
        t = _t(1.3)
        out = sum(a * np.sin(2 * np.pi * 880 * r * t) * np.exp(-t * d) for r, a, d in ((1.0, 1.0, 3.2), (2.76, 0.5, 5.0), (5.4, 0.25, 8.0), (8.93, 0.12, 11.0)))
        return _norm(out * np.minimum(1.0, t * 400))
    if name == "pop":
        t = _t(0.12)
        return _norm(np.sin(2 * np.pi * np.cumsum(300 + 900 * np.exp(-t * 60)) / SR) * np.exp(-t * 38))
    if name == "airhorn":
        t = _t(1.2)
        vib = 1.0 + 0.012 * np.sin(2 * np.pi * 6 * t)
        saw = lambda f: 2 * ((f * vib * t) % 1.0) - 1                       # noqa: E731
        raw = saw(466.2) + saw(587.3) + 0.6 * saw(932.3)
        env = np.minimum(1.0, t * 60) * np.minimum(1.0, (1.2 - t) * 7)
        return _norm(np.tanh(raw * 0.9) * env)
    if name == "scratch":
        t = _t(0.55)
        n = _noise(0.55, 9)
        wob = np.sin(2 * np.pi * (6 * t + 5 * t ** 2))
        band = _sweep_lowpass(n, 3500, 500) - _sweep_lowpass(n, 800, 120)
        return _norm(band * (0.4 + 0.6 * np.abs(wob)) * np.minimum(1.0, (0.55 - t) * 25) * np.minimum(1.0, t * 80))
    raise ValueError(f"unknown sound effect: {name}")


def write_wav(path: Path, samples: np.ndarray) -> None:
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def ensure(folder: Path | str, name: str) -> Path:
    """The file of a built-in effect, made now if it is not there yet (well under a second)."""
    if name not in LIBRARY:
        raise ValueError(f"unknown sound effect: {name}")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"sfx_{name}_v{VERSION}.wav"
    if not path.is_file() or path.stat().st_size < 2000:
        tmp = path.with_name(path.name + ".tmp")
        write_wav(tmp, make(name))
        os.replace(tmp, path)
    return path


# ------------------------------------------------------------------------------------------- a clip's list of effects

def custom_name(filename: str) -> str:
    """The name under which an uploaded sound is stored: letters, digits, dot, dash and underscore only."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name).strip("._")[:60]
    return base or "sound"


def clean_items(items, duration: float, custom: set[str] | None = None) -> list[dict]:
    """The valid part of a list sent by the page: [{id, name, at, vol}] with name a built-in effect or "custom:<stored name>" that exists,
    `at` seconds from the start of the exported clip (0 to the clip's length), vol 5 to 100 percent. Anything else is dropped."""
    out: list[dict] = []
    known = custom or set()
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or len(out) >= MAX_PER_CLIP:
            continue
        name = str(it.get("name") or "")
        if name not in LIBRARY and not (name.startswith("custom:") and name[7:] in known):
            continue
        try:
            at = float(it.get("at"))
            vol = int(it.get("vol", 80))
        except (TypeError, ValueError):
            continue
        if at != at or at < 0 or at > max(0.0, duration):
            continue
        out.append({"name": name, "at": round(at, 2), "vol": max(5, min(100, vol))})
    return sorted(out, key=lambda e: e["at"])


def resolve(items, builtin_dir: Path, custom_dir: Path) -> list[tuple[str, float, float]]:
    """What the exporter needs: [(file path, seconds into the clip, gain 0..1.0)] for each effect whose file can be found or made."""
    got = []
    for it in items or []:
        try:
            if it["name"] in LIBRARY:
                path = ensure(builtin_dir, it["name"])
            else:
                path = Path(custom_dir) / it["name"][7:]
                if not path.is_file():
                    continue
            got.append((str(path), float(it["at"]), max(0.05, min(1.0, int(it.get("vol", 80)) / 100))))
        except (KeyError, ValueError, OSError):
            continue
    return got
