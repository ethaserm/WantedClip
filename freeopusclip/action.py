"""Pick moments by what happens, not what is said: fast cuts and loud sound.

For trailers, gameplay and anything with little talking, the words say almost nothing about which stretch is
exciting. This looks at the picture (how often the shot changes) and the sound (how loud it gets) instead.
Free: it only uses ffmpeg, no AI and no internet.
"""
from __future__ import annotations

import re
import subprocess

import numpy as np

from .highlights import Clip, build_units, fmt_ts, pick_top

SILENT_DB = -90.0
SNAP = 2.0           # a clip starts on a cut if there is one within this many seconds of the best start
SPEECH_WPM = 25      # fewer spoken words a minute than this and the video is "mostly not talking"


def speech_rate(words: list[dict], duration: float) -> float:
    """Spoken words per minute over the whole video."""
    return len(words) / max(1.0, duration / 60.0)


def mostly_silent_of_speech(words: list[dict], duration: float) -> bool:
    return speech_rate(words, duration) < SPEECH_WPM


# ---------------------------------------------------------------------------- reading the video

def cut_times(video: str, threshold: float = 0.32) -> list[float]:
    """Seconds at which the shot changes."""
    cmd = ["ffmpeg", "-v", "info", "-nostdin", "-i", str(video), "-an",
           "-vf", f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"]
    err = subprocess.run(cmd, capture_output=True, text=True, errors="replace").stderr
    return sorted({round(float(m), 2) for line in err.splitlines() if "showinfo" in line
                   for m in re.findall(r"pts_time:([0-9.]+)", line)})


def loudness_per_second(video: str, duration: float) -> list[float]:
    """How loud each second is, in dB (higher is louder). Read in small pieces so long videos use little memory."""
    rate = 8000
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(video), "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out: list[float] = []
    try:
        while True:
            buf = proc.stdout.read(rate * 2)
            if len(buf) < rate:                      # less than half a second left: ignore the tail
                break
            x = np.frombuffer(buf[: len(buf) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
            out.append(20 * np.log10(rms) if rms > 1e-5 else SILENT_DB)
    finally:
        proc.stdout.close()
        proc.wait()
    n = int(duration)
    return (out + [SILENT_DB] * n)[:max(n, len(out))] if n else out


def safe_loudness(video: str, duration: float) -> list[float] | None:
    """loudness_per_second, or None if the sound can't be read (a missing sound track must never stop a job)."""
    try:
        out = loudness_per_second(video, duration)
        return out if len(out) >= 10 else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------- scoring

def _ranks(values: list[float]) -> np.ndarray:
    """Each value's place from 0 (lowest) to 1 (highest) among all of them."""
    a = np.asarray(values, dtype=np.float64)
    if a.size < 2:
        return np.zeros(a.size)
    order = a.argsort(kind="stable").argsort(kind="stable")
    return order / (a.size - 1)


def best_windows(loud: list[float], cuts: list[float], duration: float, min_s: float, max_s: float) -> list[dict]:
    """Every possible clip start with an 'excitement' score from 0 to 1 (see the module notes)."""
    n = int(min(duration, len(loud)))
    length = int(round(min(max_s, max(min_s, (min_s + max_s) / 2))))
    if n < max(3, length):
        length = max(3, n)
    if n < 3:
        return []
    loud_rank = _ranks(loud[:n])
    per_second_cuts = np.zeros(n)
    for c in cuts:
        if 0 <= int(c) < n:
            per_second_cuts[int(c)] += 1
    starts = list(range(0, max(1, n - length + 1)))
    mean_loud, peak, cut_rate, rise = [], [], [], []
    for s in starts:
        seg = loud_rank[s:s + length]
        mean_loud.append(float(seg.mean()))
        peak.append(float(seg.max()))
        cut_rate.append(float(per_second_cuts[s:s + length].sum()) / length)
        h = max(1, len(seg) // 2)
        rise.append(float(seg[h:].mean() - seg[:h].mean()) if len(seg) > 1 else 0.0)
    r_loud, r_cuts = _ranks(mean_loud), _ranks(cut_rate)
    out = []
    for i, s in enumerate(starts):
        score = 0.40 * r_loud[i] + 0.15 * peak[i] + 0.35 * r_cuts[i] + 0.10 * float(np.clip(rise[i] * 2, -0.5, 1))
        if mean_loud[i] < 0.15:                          # nearly silent: not an exciting moment
            score *= 0.4
        out.append({"start": float(s), "end": float(s + length), "score": float(max(0.0, min(1.0, score))),
                    "cuts": int(round(cut_rate[i] * length)), "loud": mean_loud[i]})
    return out


def _snap(t: float, cuts: list[float]) -> float:
    near = [c for c in cuts if abs(c - t) <= SNAP]
    return min(near, key=lambda c: abs(c - t)) if near else t


def trim_dead_air(start: float, end: float, loud: list[float], cuts: list[float], min_s: float) -> tuple[float, float]:
    """Shorten the clip from both ends while the first / last second is quiet and has no cut (never below min_s).

    'Quiet' is judged against this video: well below the way between its typical and its loudest seconds."""
    if len(loud) < 3:
        return start, end
    typical, loud95 = float(np.median(loud)), float(np.percentile(loud, 95))
    bar = typical + 0.4 * (loud95 - typical)

    def lively(sec: int) -> bool:
        return not (0 <= sec < len(loud)) or loud[sec] >= bar or any(sec <= c < sec + 1 for c in cuts)
    while end - start - 1 >= min_s and not lively(int(start)):
        start += 1
    while end - start - 1 >= min_s and not lively(int(end) - 1):
        end -= 1
    return start, end


def find_action_clips(video: str, duration: float, n: int, min_s: float, max_s: float, words: list[dict] | None = None,
                      log=print, on_progress=None, cuts: list[float] | None = None, loud: list[float] | None = None) -> list[Clip]:
    """The n most exciting, non-overlapping clips by cuts and loudness."""
    if on_progress:
        on_progress(0.05)
    log("  looking at how fast the shots change...")
    cuts = cut_times(video) if cuts is None else cuts
    if on_progress:
        on_progress(0.5)
    log("  listening to how loud it gets...")
    loud = loudness_per_second(video, duration) if loud is None else loud
    if on_progress:
        on_progress(0.9)
    words = words or []
    clips: list[Clip] = []
    for w in best_windows(loud, cuts, duration, min_s, max_s):
        start = _snap(w["start"], cuts)
        end = min(duration or w["end"], start + (w["end"] - w["start"]))
        start, end = trim_dead_air(start, end, loud, cuts, min_s)
        if end - start < min(min_s, 3):
            continue
        inside = [x for x in words if x["e"] > start and x["s"] < end]
        texts = [u["text"] for u in build_units(inside)] if inside else []
        title, hook = "", ""
        if texts:
            from .titles import make_hook, make_title
            title, hook = make_title(texts), make_hook(texts)
        title = title or f"Action at {fmt_ts(start)}"
        clips.append(Clip(start=start, end=end, score=round(20 + 80 * w["score"], 1), title=title, hook=hook,
                          reason=f"{w['cuts']} shot changes in {end - start:.0f} s and a loud stretch of the video.",
                          scores={"action": round(100 * w["score"])}, scorer="action"))
    if on_progress:
        on_progress(1.0)
    return pick_top(clips, n)
