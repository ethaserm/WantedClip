"""Spoken-word captions for clips cut out of a stream recording.

A stream project starts with no transcript (listening to hours of stream would take far too long), so its clips had no captions.
Instead, each clip's own few seconds are turned into text when the clip is exported: extract that stretch of sound, run the speech
model on just that, and put the words into the project's transcript at the right times. The export then captions it like any other."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

# what a speech model "hears" in music, crowd noise and game sound when nobody speaks
NOISE_PHRASES = {"thank you", "thanks", "thank you for watching", "thanks for watching", "thank you so much", "bye", "bye bye", "you",
                 "please subscribe", "subscribe", "see you next time", "okay", "ok", "um", "uh", "mm", "hmm", "oh"}
TOLERANCE = 1.0          # a clip whose edges moved less than this many seconds does not need its words made again


def extract_audio(src: str, start: float, end: float, wav: Path) -> None:
    """The sound of src from start to end as a 16 kHz mono wav (what speech models want)."""
    wav.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.2f}", "-i", str(src), "-t", f"{max(0.5, end - start):.2f}",
                        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not wav.is_file() or wav.stat().st_size < 1000:
        raise RuntimeError("could not read the sound of this clip: " + (r.stderr or "").strip()[-160:])


def tidy(words: list[dict], duration: float) -> list[dict]:
    """Drop what is only noise: the usual 'thank you for watching' made up from music, and a word stuck on repeat."""
    words = [w for w in words if str(w.get("w", "")).strip()]
    text = re.sub(r"[^a-z ]", "", " ".join(str(w["w"]) for w in words).lower()).strip()
    if text in NOISE_PHRASES and len(words) <= 5:
        return []
    out: list[dict] = []
    run = 0
    for w in words:
        same = bool(out) and re.sub(r"\W", "", str(out[-1]["w"]).lower()) == re.sub(r"\W", "", str(w["w"]).lower())
        run = run + 1 if same else 1
        if run > 3:
            continue                                             # "the the the the the ..." keeps only the first three
        out.append({"w": str(w["w"]).strip(), "s": max(0.0, round(float(w["s"]), 3)), "e": min(duration, round(float(w["e"]), 3))})
    return [w for w in out if w["e"] > w["s"]]


def words_for_range(src: str, start: float, end: float, work: Path, *, model: str = "base", language: str | None = None, device: str = "auto",
                    hints: str = "", log=print, transcribe_fn=None, translate: bool = False, heard: dict | None = None) -> list[dict]:
    """The words spoken between start and end of src, timed on the source's own time line. `heard` (a dict) gets the spoken language when the
    model was sure of it, so the next clips of the same stream need not work it out again (that is a whole extra listen each time)."""
    wav = Path(work) / f"asr_{int(start * 10)}_{int(end * 10)}.wav"
    try:
        extract_audio(src, start, end, wav)
        quick = {}
        if transcribe_fn is None:
            from ..transcribe import transcribe as transcribe_fn
            quick = {"beam_size": 1}                               # a short clip does not need the slow careful search: about 2 to 3 times faster on a laptop
        result = transcribe_fn(str(wav), model, language, device, log, hints=hints, **quick, **({"translate": True} if translate else {}))
        if heard is not None and result.get("heard"):
            heard["language"] = str(result["heard"])
    finally:
        wav.unlink(missing_ok=True)
    return [{**w, "s": round(w["s"] + start, 3), "e": round(w["e"] + start, 3)} for w in tidy(result.get("words", []), end - start)]


def merge_words(transcript: dict, words: list[dict], start: float, end: float) -> dict:
    """Put new words into a transcript, replacing whatever was there for that stretch."""
    keep = [w for w in transcript.get("words", []) if not (start - 0.01 <= float(w["s"]) < end)]
    transcript["words"] = sorted(keep + words, key=lambda w: (float(w["s"]), float(w["e"])))
    return transcript


def needs_words(clip: dict, translate: bool = False) -> bool:
    """True if this clip's words were never made, were made the other way (spoken language / English), or the clip has been stretched past the part that was listened to."""
    got = clip.get("asr")
    if not got or bool(clip.get("asr_en")) != bool(translate):
        return True
    return float(clip["start"]) < got[0] - TOLERANCE or float(clip["end"]) > got[1] + TOLERANCE


def save_transcript(path: Path, words: list[dict], start: float, end: float) -> None:
    t = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"language": "", "duration": 0, "model": "", "words": []}
    path.write_text(json.dumps(merge_words(t, words, start, end), ensure_ascii=False), encoding="utf-8")
