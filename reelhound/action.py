"""Pick moments by what happens, not what is said: fast cuts and loud sound.

For trailers, gameplay and anything with little talking, the words say almost nothing about which stretch is
exciting. This looks at the picture (how often the shot changes) and the sound (how loud it gets) instead.
Free: it only uses ffmpeg, no AI and no internet.
"""
from __future__ import annotations

import re
import subprocess

import numpy as np

from .highlights import Clip, build_units, calibrate, fmt_ts, pick_top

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


def loudness_per_second(video: str, duration: float, limit: float | None = None) -> list[float]:
    """How loud each second is, in dB (higher is louder). Read in small pieces so long videos use little memory.
    limit: only the first `limit` seconds (a recording that is still growing)."""
    rate = 8000
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(video), *(["-t", f"{limit:.1f}"] if limit else []),
           "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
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


def motion_per_second(video: str, duration: float) -> list[float]:
    """How much the picture moves each second (0 = still, higher = more movement).

    Reads a tiny grey copy of the video at 4 frames a second and measures how much each frame differs from the
    last. Hard cuts are ignored (they would look like huge movement) so only real motion counts: a car chase,
    a shoot-out or a fast camera sweep scores high, a parked car or a menu scores low."""
    w, h, fps = 64, 36, 4
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(video), "-an", "-vf", f"fps={fps},scale={w}:{h},format=gray",
           "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size, diffs, prev = w * h, [], None
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            cur = np.frombuffer(buf, dtype=np.uint8).astype(np.float32)
            if prev is not None:
                diffs.append(float(np.abs(cur - prev).mean()))
            prev = cur
    finally:
        proc.stdout.close()
        proc.wait()
    if not diffs:
        return []
    d = np.asarray(diffs)
    d = np.minimum(d, max(1.0, float(np.percentile(d, 92))))          # a cut is one giant frame difference: cap it
    n = max(int(duration), len(d) // fps)
    out = [float(d[i * fps:(i + 1) * fps].mean()) if i * fps < len(d) else 0.0 for i in range(n)]
    return out


def safe_motion(video: str, duration: float) -> list[float] | None:
    """motion_per_second, or None if it can't be read (never stops a job)."""
    try:
        out = motion_per_second(video, duration)
        return out if len(out) >= 10 else None
    except Exception:  # noqa: BLE001
        return None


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
    order = a.argsort(kind="stable").argsort(kind="stable").astype(np.float64)
    _, inverse, counts = np.unique(a, return_inverse=True, return_counts=True)
    sums = np.bincount(inverse.ravel(), weights=order)
    return (sums / counts)[inverse.ravel()] / (a.size - 1)          # equal values share one place (ties are not "later = better")


def best_windows(loud: list[float], cuts: list[float], duration: float, min_s: float, max_s: float,
                 motion: list[float] | None = None) -> list[dict]:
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
    move_rank = _ranks(motion[:n] + [0.0] * max(0, n - len(motion))) if motion else None
    mean_loud, peak, cut_rate, rise, mean_move = [], [], [], [], []
    for s in starts:
        seg = loud_rank[s:s + length]
        mean_loud.append(float(seg.mean()))
        peak.append(float(seg.max()))
        cut_rate.append(float(per_second_cuts[s:s + length].sum()) / length)
        mean_move.append(float(move_rank[s:s + length].mean()) if move_rank is not None else 0.0)
        h = max(1, len(seg) // 2)
        rise.append(float(seg[h:].mean() - seg[:h].mean()) if len(seg) > 1 else 0.0)
    r_loud, r_cuts, r_move = _ranks(mean_loud), _ranks(cut_rate), _ranks(mean_move)
    if move_rank is None:
        weights = (0.40, 0.15, 0.35, 0.0, 0.10)
    elif not any(cut_rate):                              # one long shot (gameplay): the picture's movement says it all
        weights = (0.30, 0.10, 0.0, 0.50, 0.10)
    else:
        weights = (0.30, 0.10, 0.20, 0.30, 0.10)
    w_loud, w_peak, w_cuts, w_move, w_rise = weights
    out = []
    for i, s in enumerate(starts):
        score = (w_loud * r_loud[i] + w_peak * peak[i] + w_cuts * r_cuts[i] + w_move * r_move[i]
                 + w_rise * float(np.clip(rise[i] * 2, -0.5, 1)))
        if mean_loud[i] < 0.15 and not (move_rank is not None and mean_move[i] > 0.7):   # silent and still: not exciting
            score *= 0.4
        out.append({"start": float(s), "end": float(s + length), "score": float(max(0.0, min(1.0, score))),
                    "cuts": int(round(cut_rate[i] * length)), "loud": mean_loud[i], "move": mean_move[i]})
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


def _reason(w: dict, secs: float) -> str:
    bits = []
    if w.get("move", 0) > 0.7:
        bits.append("lots of movement on screen")
    if w["cuts"]:
        bits.append(f"{w['cuts']} shot changes in {secs:.0f} s")
    if w["loud"] > 0.7:
        bits.append("a loud stretch")
    return ("Picked for " + ", ".join(bits) + ".") if bits else "One of the livelier stretches of the video."


def find_action_clips(video: str, duration: float, n: int, min_s: float, max_s: float, words: list[dict] | None = None,
                      log=print, on_progress=None, cuts: list[float] | None = None, loud: list[float] | None = None, motion: list[float] | None = None) -> list[Clip]:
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
        on_progress(0.75)
    if motion is None:
        log("  watching how much the picture moves...")
        motion = safe_motion(video, duration)
    if on_progress:
        on_progress(0.95)
    words = words or []
    clips: list[Clip] = []
    for w in best_windows(loud, cuts, duration, min_s, max_s, motion):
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
                          reason=_reason(w, end - start),
                          scores={"action": round(100 * w["score"])}, scorer="action"))
    if on_progress:
        on_progress(1.0)
    return calibrate(pick_top(clips, n), clips)
