"""Sound effects, made inside the app (like the automatic music): whoosh, hit, boom, riser, ding, pop, air horn, scratch.

They are simple synthesised sounds, so nothing is copyrighted and there is nothing to download. You can also add your own sound
file. A clip keeps a list of effects ({name, at, vol}); the export mixes each one in at its moment."""
from __future__ import annotations

import os
import re
import subprocess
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
    # the meme-style ones: made by the app in the style of the famous sounds (not copies of anyone's recording)
    "vineboom": "Vine boom (the deep thud)",
    "bruh": "Bruh",
    "bonk": "Bonk",
    "sadtrombone": "Sad trombone (womp womp)",
    "dundundun": "Dun dun duuun (dramatic)",
    "rimshot": "Rimshot (ba dum tss)",
    "crickets": "Crickets (awkward silence)",
    "drumroll": "Drum roll",
    "kaching": "Ka-ching (cash)",
    "boing": "Boing",
    "squeak": "Squeaky toy",
    "stab": "Horror stab",
    "tada": "Ta-da (fanfare)",
    "laser": "Laser",
    "siren": "Siren",
    "heartbeat": "Heartbeat",
}
MEME = ("airhorn", "scratch", "vineboom", "bruh", "bonk", "sadtrombone", "dundundun", "rimshot", "crickets", "drumroll", "kaching", "boing", "squeak", "stab", "tada", "laser", "siren", "heartbeat")


def group_of(name: str) -> str:
    return "meme" if name in MEME else "basic"
MAX_PER_CLIP = 20
MAX_CUSTOM_BYTES = 6 * 1024 * 1024
MAX_CUSTOM_VIDEO_BYTES = 60 * 1024 * 1024
MAX_SPLIT_FILE_BYTES = 400 * 1024 * 1024
MAX_SECONDS = 15.0                 # a sound effect is shorter than this
FIND_MAX_VIDEO_SECONDS = 120       # a video found on YouTube may be this long ...
FIND_KEEP_SECONDS = 12.0           # ... and its first seconds are kept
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


def _phase(freq: np.ndarray) -> np.ndarray:
    return 2.0 * np.pi * np.cumsum(freq) / SR


def _env(t: np.ndarray, attack: float, decay: float) -> np.ndarray:
    return np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / max(decay, 1e-4))


def _saw(freq: np.ndarray, harmonics: int = 8) -> np.ndarray:
    ph = _phase(freq)
    return sum(np.sin(k * ph) / k for k in range(1, harmonics + 1))


def _place(total: float, parts: list[tuple[float, np.ndarray]]) -> np.ndarray:
    out = np.zeros(int(SR * total))
    for at, x in parts:
        i = int(at * SR)
        out[i:i + len(x)] += x[:max(0, len(out) - i)]
    return out


def _vineboom() -> np.ndarray:
    t = _t(1.4)
    tone = np.sin(_phase(48 + 95 * np.exp(-5.5 * t))) * _env(t, 0.002, 0.55)
    click = _noise(1.4, 11) * np.exp(-t / 0.012)
    click = _sweep_lowpass(click, 4000, 200)
    return _norm(np.tanh(2.6 * (tone + 0.5 * click)))


def _bonk() -> np.ndarray:
    t = _t(0.4)
    tone = np.sin(_phase(160 + 380 * np.exp(-22 * t))) * np.exp(-t / 0.07)
    knock = _sweep_lowpass(_noise(0.4, 5) * np.exp(-t / 0.01), 3500, 400)
    return _norm(np.tanh(1.8 * (tone + 0.45 * knock)))


def _sadtrombone() -> np.ndarray:
    parts, at = [], 0.0
    for f0, f1, dur, vib in ((311.1, 311.1, 0.45, 0.0), (293.7, 293.7, 0.45, 0.0), (277.2, 277.2, 0.45, 0.0), (261.6, 232.0, 0.95, 0.025)):
        t = _t(dur)
        f = np.linspace(f0, f1, len(t)) * (1 + vib * np.sin(2 * np.pi * 5.5 * t) * np.minimum(1, t / 0.4))
        note = _saw(f, 9) * np.minimum(1.0, t / 0.03) * np.minimum(1.0, (dur - t) / 0.08) * (0.75 + 0.25 * np.exp(-t / 0.3))
        parts.append((at, note))
        at += dur
    return _norm(np.tanh(1.3 * _place(at + 0.05, parts)))


def _dundundun() -> np.ndarray:
    parts = []
    for at, root, dur in ((0.0, 110.0, 0.5), (0.55, 110.0, 0.5), (1.1, 82.4, 1.3)):
        t = _t(dur)
        chord = _saw(np.full(len(t), root), 6) + 0.8 * _saw(np.full(len(t), root * 1.5), 5) + 0.5 * np.sin(2 * np.pi * root * 0.5 * t)
        parts.append((at, np.tanh(1.5 * chord) * _env(t, 0.004, dur / 3.2)))
    return _norm(_place(2.4, parts))


def _rimshot() -> np.ndarray:
    def snare(dur=0.22, seed=1):
        t = _t(dur)
        return (np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.05) + _sweep_lowpass(_noise(dur, seed), 9000, 3000) * np.exp(-t / 0.07) * 0.8)

    def kick(dur=0.22):
        t = _t(dur)
        return np.sin(_phase(40 + 90 * np.exp(-30 * t))) * np.exp(-t / 0.09)
    t = _t(0.9)
    hat = (_noise(0.9, 9) - _sweep_lowpass(_noise(0.9, 9), 3000, 3000)) * np.exp(-t / 0.25) * 0.55         # the "tss": noise without its low part
    return _norm(np.tanh(1.5 * _place(1.3, [(0.0, snare()), (0.2, kick() + 0.7 * snare(seed=2)), (0.42, hat)])))


def _crickets() -> np.ndarray:
    t = _t(2.2)
    gate = (np.sin(2 * np.pi * 24 * t) > 0.2) * (np.sin(2 * np.pi * 2.2 * t) > -0.25)
    wobble = 4200 + 150 * np.sin(2 * np.pi * 24 * t)
    return _norm(np.sin(_phase(wobble)) * gate * np.minimum(1, t / 0.1) * np.minimum(1, (2.2 - t) / 0.2))


def _drumroll() -> np.ndarray:
    t = _t(1.8)
    rate = 11 + 30 * (t / 1.8)
    hits = 0.45 + 0.55 * np.abs(np.sin(np.pi * np.cumsum(rate) / SR)) ** 3
    noise = _sweep_lowpass(_noise(1.8, 21), 7000, 2500)
    swell = 0.35 + 0.65 * (t / 1.8)
    tail = np.minimum(1.0, (1.8 - t) / 0.12)
    return _norm(np.tanh(2.0 * noise * hits * swell * tail))


def _kaching() -> np.ndarray:
    def bell(f, dur, at):
        t = _t(dur)
        return at, (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 2.76 * t)) * np.exp(-t / 0.18)
    t = _t(0.06)
    clack = _sweep_lowpass(_noise(0.06, 3), 6000, 900) * np.exp(-t / 0.012)
    return _norm(np.tanh(1.4 * _place(1.2, [(0.0, clack), (0.11, bell(2093, 1.0, 0)[1]), (0.2, 0.7 * bell(3136, 0.9, 0)[1])])))


def _boing() -> np.ndarray:
    t = _t(0.9)
    f = 330 + 280 * np.sin(2 * np.pi * 13 * t) * np.exp(-3.2 * t) + 120 * np.exp(-6 * t)
    return _norm(np.sin(_phase(f)) * _env(t, 0.004, 0.28))


def _squeak() -> np.ndarray:
    t = _t(0.28)
    f = 1500 + 1500 * (t / 0.28) ** 1.6
    return _norm((np.sin(_phase(f)) + 0.35 * np.sin(2 * _phase(f))) * np.sin(np.pi * t / 0.28) ** 0.6)


def _stab() -> np.ndarray:
    t = _t(1.3)
    chord = sum(_saw(np.full(len(t), f), 5) for f in (1760.0, 1864.7, 2093.0, 2217.5)) * (0.7 + 0.3 * np.sin(2 * np.pi * 17 * t))
    return _norm(np.tanh(1.2 * chord) * _env(t, 0.003, 0.35) * np.minimum(1.0, (1.3 - t) / 0.2))


def _tada() -> np.ndarray:
    parts = []
    for at, f, dur in ((0.0, 523.3, 0.16), (0.16, 659.3, 0.16), (0.32, 784.0, 0.18), (0.55, 1046.5, 1.1)):
        t = _t(dur)
        note = (_saw(np.full(len(t), f), 7) + 0.6 * _saw(np.full(len(t), f * 1.5), 4)) * np.minimum(1, t / 0.015) * np.exp(-t / (dur * 0.9))
        parts.append((at, note))
    return _norm(np.tanh(1.1 * _place(1.75, parts)))


def _laser() -> np.ndarray:
    t = _t(0.5)
    f = 300 + 2400 * np.exp(-9 * t)
    return _norm((np.sin(_phase(f)) + 0.3 * _saw(f, 4)) * _env(t, 0.002, 0.16))


def _siren() -> np.ndarray:
    t = _t(2.2)
    f = 850 + 300 * (2 * np.abs(2 * ((t * 0.9) % 1.0) - 1) - 1)
    return _norm(np.tanh(1.8 * np.sin(_phase(f))) * np.minimum(1, t / 0.05) * np.minimum(1, (2.2 - t) / 0.15))


def _heartbeat() -> np.ndarray:
    def thump(dur, f):
        t = _t(dur)
        return np.sin(_phase(f * (1 + 0.5 * np.exp(-30 * t)))) * _env(t, 0.006, 0.07)
    parts = []
    for beat in (0.0, 0.85):
        parts += [(beat, thump(0.3, 58.0)), (beat + 0.26, 0.75 * thump(0.3, 52.0))]
    return _norm(_place(1.8, parts))


def _bruh() -> np.ndarray:
    """A low, tired "bruh": a falling voice-like buzz with two vowel peaks, a soft "b" at the start and an "h" at the end."""
    t = _t(0.75)
    f0 = 135 * np.exp(-0.55 * t)
    ph = _phase(f0)
    voice = np.zeros_like(t)
    for k in range(1, 40):
        fk = k * f0
        voice += np.sin(k * ph) / k * (np.exp(-((fk - 620) / 190) ** 2) + 0.55 * np.exp(-((fk - 1250) / 260) ** 2))
    body = voice * np.minimum(1, t / 0.05) * np.exp(-t / 0.5) * np.minimum(1, (0.75 - t) / 0.12)
    pop = _sweep_lowpass(_noise(0.75, 8) * np.exp(-t / 0.02), 2500, 300) * 0.5
    breath = _sweep_lowpass(_noise(0.75, 9), 5000, 2500) * np.clip((t - 0.5) / 0.2, 0, 1) * np.minimum(1, (0.75 - t) / 0.05) * 0.05
    return _norm(np.tanh(1.8 * (body + pop + breath)))


MEMES = {"vineboom": _vineboom, "bruh": _bruh, "bonk": _bonk, "sadtrombone": _sadtrombone, "dundundun": _dundundun, "rimshot": _rimshot, "crickets": _crickets,
         "drumroll": _drumroll, "kaching": _kaching, "boing": _boing, "squeak": _squeak, "stab": _stab, "tada": _tada, "laser": _laser, "siren": _siren,
         "heartbeat": _heartbeat}


def make(name: str) -> np.ndarray:
    """One effect as mono floats in [-1, 1], the same every time."""
    if name in MEMES:
        return MEMES[name]()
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


# ------------------------------------------------------------------------------------------- one long recording with many sounds
LEVELS = {"fewer": (-30.0, 0.45), "normal": (-35.0, 0.25), "more": (-40.0, 0.12)}      # (how quiet counts as silence in dB, how long the quiet must last in seconds)
SPLIT_MAX_VIDEO_SECONDS = 15 * 60
MIN_PIECE = 0.2
MAX_PIECE = MAX_SECONDS
PAD = 0.06


def detect_pieces(path, level: str = "normal", total: float | None = None) -> list[dict]:
    """The sounds in a recording that holds many (a "top 20 meme sounds" video): the stretches between the quiet gaps, as [{start, end}] in seconds.
    `level` says how readily a quiet moment splits two sounds: fewer, normal or more pieces."""
    noise, gap = LEVELS.get(level, LEVELS["normal"])
    r = subprocess.run(["ffmpeg", "-v", "info", "-nostdin", "-i", str(path), "-af", f"silencedetect=noise={noise}dB:d={gap}", "-f", "null", "-"], capture_output=True, text=True, errors="replace")
    quiet: list[list[float]] = []
    for line in r.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            quiet.append([max(0.0, float(m.group(1))), -1.0])
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and quiet and quiet[-1][1] < 0:
            quiet[-1][1] = float(m.group(1))
    if total is None:
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
        total = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    if not total:
        return []
    for q in quiet:
        if q[1] < 0:
            q[1] = total                                                  # quiet until the end
    pieces, at = [], 0.0
    for start, end in quiet + [[total, total]]:
        if start - at >= MIN_PIECE:
            a, b = max(0.0, at - PAD), min(total, start + PAD)
            pieces.append({"start": round(a, 2), "end": round(min(b, a + MAX_PIECE), 2)})       # a very long stretch keeps its first MAX_PIECE seconds
        at = max(at, end)
    return pieces


def rename_references(project: dict, old: str, new: str) -> bool:
    """A sound of yours was renamed: the clips that use it (and the record of what their exported video was made from, so they are not marked as edited) follow.
    `old` and `new` are the stored file names. True when something changed."""
    changed = False
    a, b = "custom:" + old, "custom:" + new
    for clip in project.get("clips") or []:
        for item in clip.get("sfx") or []:
            if item.get("name") == a:
                item["name"], changed = b, True
        sig = clip.get("rendered_with")
        if isinstance(sig, dict) and isinstance(sig.get("sfx"), list):
            for entry in sig["sfx"]:
                if isinstance(entry, list) and entry and entry[0] == a:
                    entry[0], changed = b, True
    return changed
