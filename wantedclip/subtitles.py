"""Caption files (.srt / .vtt) for a clip, to use on other platforms or in other editors."""
from __future__ import annotations

from .captions import group_lines

HOLD = 0.25          # how long a caption lingers after its last word (never into the next one)
MIN_SHOWN = 0.8      # shortest time a caption stays on screen


def build_cues(words: list[dict], max_words: int = 7, max_chars: int = 42,
               pause: float = 0.6) -> list[tuple[float, float, str]]:
    """Readable subtitle lines: (start, end, text). `words` are clip-relative ({"w", "s", "e"})."""
    lines = group_lines(words, max_words=max_words, max_chars=max_chars, pause=pause)
    cues: list[tuple[float, float, str]] = []
    for k, line in enumerate(lines):
        start, end = line[0]["s"], line[-1]["e"] + HOLD
        end = max(end, start + MIN_SHOWN)
        if k + 1 < len(lines):
            end = min(end, lines[k + 1][0]["s"] - 0.02)
        end = max(end, line[-1]["e"])                     # never cut a caption off before its last word ends
        cues.append((start, end, " ".join(w["w"] for w in line)))
    return cues


def _stamp(t: float, comma: bool) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{',' if comma else '.'}{ms:03d}"


def to_srt(cues) -> str:
    return "".join(f"{i}\n{_stamp(a, True)} --> {_stamp(b, True)}\n{text}\n\n"
                   for i, (a, b, text) in enumerate(cues, 1))


def to_vtt(cues) -> str:
    return "WEBVTT\n\n" + "".join(f"{_stamp(a, False)} --> {_stamp(b, False)}\n{text}\n\n" for a, b, text in cues)
