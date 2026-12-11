"""Stream clipper: find the moments a stream's CHAT went wild, and cut a clip from just before each one.

You do not have to watch the stream. The chat is the signal:
  1. count chat messages in short time slots (5 s),
  2. compare each slot with the stream's own normal chat speed around it (a rolling median, so a busy stream is judged
     against itself),
  3. a slot that is far above normal is a spike; rank the spikes, strongest first,
  4. chat reacts AFTER something happens, so each clip starts a little before the spike began to rise.

One command:  python -m wantedclip.streamclip STREAM_VIDEO --chat CHAT_FILE      (or a link: it downloads both)
Result: a clips/ folder of the top moments, plus moments.txt and moments.csv (when, how strong, how many times normal)."""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HYPE = re.compile(r"clip it|clip that|\bclip\b|lol|lmao|lmfao|omg|wtf|pog|no way|holy|insane|crazy|bruh|\bw\b|😂|🤣|😭|😱|🔥|!{2,}", re.I)
# what a big chat types when something happens (Twitch emotes come through as their names): on a huge stream the chat hardly gets FASTER at a
# great moment (it is already as fast as it can go), but it suddenly fills with these
REACTION = re.compile(r"clip it|clip that|\bclip\b|\blo+l+\b|lmao+|lmfao+|\bomg+\b|\bwtf\b|pog|no way|aint ?no ?way|holy|insane|crazy|bruh+|\bna+h+\b|"
                      r"kekw|\blulw?\b|omegalul|icant|\bhuh+\b|\bwhat+\b\?|\?{3,}|!{2,}|\bw+\b|\bl+\b|\bgg\b|\bez\b|aura|monka|pepe|sadge|kappa|"
                      r"😂|🤣|😭|😱|🔥|💀|😳|🤯|☠|‼", re.I)
_SHOUT = re.compile(r"^[^a-z]*[A-Z]{3,}[^a-z]*$")                              # SHORT ALL-CAPS LINES


def is_reaction(text: str) -> bool:
    """A message that reacts to something (an emote, a laugh, "W", "????", a short shout) rather than ordinary talk."""
    t = (text or "").strip()
    if not t:
        return False
    if REACTION.search(t):
        return True
    return len(t) <= 24 and bool(_SHOUT.match(t)) or not any(ch.isalnum() for ch in t)        # all caps, or only emoji / symbols


# ------------------------------------------------------------------------------------------------ chat helpers

BOT_NAMES = {"nightbot", "streamelements", "streamlabs", "moobot", "fossabot", "wizebot", "stay_hydrated_bot", "soundalerts", "sery_bot"}
_NOISE = re.compile(r"^\s*[!/]\w|follow (the )?channel|use code|subscribe to|https?://|^\s*$", re.I)
_STOP = {"the", "and", "you", "that", "this", "with", "for", "are", "was", "his", "her", "its", "just", "have", "has", "but", "not", "what", "they",
         "like", "got", "get", "out", "can", "all", "from", "your", "how", "why", "who", "when", "now", "one", "too", "yes", "lol_"}


def is_noise(text: str, author: str = "") -> bool:
    """Commands (!uptime), bot posts and promo lines are not the audience reacting, so they are not counted."""
    return author.strip().lower() in BOT_NAMES or bool(_NOISE.search(text or ""))


def rating_of(score: float) -> int:
    """The spike strength on a 0 to 100 scale (about 33 for a small spike, 63 for a big one, 90 for a huge one)."""
    return int(round(100 * (1 - math.exp(-max(0.0, score) / 10.0))))


def top_tokens(texts: list[str], n: int = 3) -> list[tuple[str, int]]:
    """The words and emotes most posted in these messages, each counted once per message (like "LOL", 39)."""
    counts: dict[str, int] = {}
    shown: dict[str, str] = {}
    for text in texts:
        seen = set()
        for tok in re.findall(r"[\w']{2,}", text or ""):
            low = tok.lower()
            if low not in _STOP and low not in seen:
                seen.add(low)
                counts[low] = counts.get(low, 0) + 1
                shown.setdefault(low, tok.upper() if tok.isupper() or len(tok) <= 4 else tok)
    return [(shown[k], v) for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:n] if v >= 2]


# ------------------------------------------------------------------------------------------------ reading a chat log

def _clock(text: str) -> float | None:
    """'83', '83.5', '1:23', '1:23:45' (optionally negative or with a leading '[') -> seconds."""
    t = text.strip().strip("[]()")
    if not re.fullmatch(r"-?\d+(\.\d+)?(:\d+(\.\d+)?){0,2}", t):
        return None
    sign = -1 if t.startswith("-") else 1
    parts = [float(x) for x in t.lstrip("-").split(":")]
    secs = 0.0
    for part in parts:
        secs = secs * 60 + part
    return sign * secs


def _runs(message) -> str:
    if isinstance(message, str):
        return message
    if isinstance(message, dict):
        if "runs" in message:
            return "".join(r.get("text") or (r.get("emoji", {}).get("shortcuts") or [""])[0] for r in message["runs"])
        return str(message.get("body") or message.get("text") or "")
    return ""


def _from_json_obj(obj, out: list) -> None:
    """Pull (seconds, text) pairs out of one parsed JSON value, whichever tool wrote it."""
    if isinstance(obj, list):
        for item in obj:
            _from_json_obj(item, out)
        return
    if not isinstance(obj, dict):
        return
    if "comments" in obj and isinstance(obj["comments"], list):                      # TwitchDownloader
        for c in obj["comments"]:
            if "content_offset_seconds" in c:
                out.append((float(c["content_offset_seconds"]), _runs(c.get("message"))))
        return
    if "time_in_seconds" in obj:                                                     # chat-downloader
        out.append((float(obj["time_in_seconds"]), _runs(obj.get("message"))))
        return
    action = obj.get("replayChatItemAction")                                         # yt-dlp YouTube live_chat
    if isinstance(action, dict):
        try:
            ms = float(action.get("videoOffsetTimeMsec", "nan")) / 1000.0
        except ValueError:
            return
        for a in action.get("actions", []):
            item = ((a.get("addChatItemAction") or {}).get("item") or {})
            for key in ("liveChatTextMessageRenderer", "liveChatPaidMessageRenderer", "liveChatMembershipItemRenderer"):
                if key in item and not math.isnan(ms):
                    out.append((ms, _runs(item[key].get("message"))))
        return
    if "offset" in obj or "timestamp" in obj:                                        # a simple custom log
        t = obj.get("offset", obj.get("timestamp"))
        if isinstance(t, (int, float)):
            out.append((float(t), _runs(obj.get("message") or obj.get("text") or "")))


def load_chat(path) -> list[tuple[float, str]]:
    """Every chat message as (seconds from the start of the video, text), earliest first.

    Understands: chat-downloader JSON, TwitchDownloaderCLI JSON, yt-dlp's YouTube live_chat.json (one JSON object per line),
    and plain text where each line starts with a time ("83", "1:23", "01:23:45") then optionally the message, or a CSV."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    out: list[tuple[float, str]] = []
    stripped = text.lstrip()
    if stripped[:1] in "[{":
        try:
            _from_json_obj(json.loads(stripped), out)
        except ValueError:
            for line in stripped.splitlines():                                        # JSON lines
                line = line.strip()
                if line:
                    try:
                        _from_json_obj(json.loads(line), out)
                    except ValueError:
                        continue
    if not out:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = re.split(r"[,\t ]+", line, maxsplit=1)
            t = _clock(parts[0])
            if t is None:
                continue
            rest = parts[1] if len(parts) > 1 else ""
            out.append((t, rest))
    out = [(t, m) for t, m in out if t >= 0]
    out.sort(key=lambda x: x[0])
    return out


# ------------------------------------------------------------------------------------------------ finding spikes

def _rolling(values: np.ndarray, window: int, causal: bool = False):
    """Rolling median and median-absolute-deviation around every point (edges repeat the end values).

    causal=True uses only the past (the window before the point, leaving out the last 3 slots where a spike is still rising):
    that is the only fair "normal speed" while a stream is live, because the future has not happened yet."""
    if causal:
        padded = np.pad(values, (window - 1, 0), mode="edge")
        win = np.lib.stride_tricks.sliding_window_view(padded, window)
        med = np.median(win, axis=1)
        mad = np.median(np.abs(win - med[:, None]), axis=1)
        shift = 3
        med = np.concatenate([np.full(shift, med[0]), med[:-shift]]) if len(med) > shift else med
        mad = np.concatenate([np.full(shift, mad[0]), mad[:-shift]]) if len(mad) > shift else mad
        return med, mad
    half = max(1, window // 2)
    padded = np.pad(values, half, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    med = np.median(win, axis=1)
    mad = np.median(np.abs(win - med[:, None]), axis=1)
    return med, mad


def find_spikes(chat: list[tuple[float, str]], duration: float, *, bin_s: float = 5.0, baseline_s: float = 300.0,
                min_score: float = 3.0, min_messages: int = 6, min_gap_s: float = 60.0, hype_boost: float = 0.3,
                causal: bool = False, reactions=None) -> list[dict]:
    """The chat spikes, strongest first. Each: time (peak), rise (when it began to climb), score, ratio (times normal speed),
    msgs_per_s, baseline_per_s, hype (share of hype words), n_messages.

    Two things count: chat going FASTER than its normal speed, and chat suddenly filling with REACTIONS (emotes, laughs, "W", "????") more than it
    normally does. A small chat shows a moment mostly by speed; a huge one (thousands of messages a minute) is already as fast as it gets, so there
    the moment shows in what people type."""
    if duration <= 0 or not chat:
        return []
    n = max(3, int(math.ceil(duration / bin_s)) + 1)                    # at least 3 slots (the smoothing below needs them)
    counts = np.zeros(n)
    reacts = np.zeros(n)
    flags = reactions if reactions is not None and len(reactions) == len(chat) else None     # worked out once per message by the live watcher (much faster)
    for k, (t, m) in enumerate(chat):
        i = int(t // bin_s)
        if 0 <= i < n:
            counts[i] += 1
            if flags[k] if flags is not None else is_reaction(m):
                reacts[i] += 1
    sm = np.convolve(counts, np.ones(3) / 3, mode="same")
    win_bins = max(5, int(baseline_s / bin_s))
    base, mad = _rolling(sm, win_bins, causal)
    spread = np.maximum(1.4826 * mad, np.sqrt(np.maximum(base, 0.5)))
    speed_score = (sm - base) / spread
    sr = np.convolve(reacts, np.ones(3) / 3, mode="same")
    share = sr / np.maximum(sm, 1.0)
    sbase, smad = _rolling(share, win_bins, causal)
    sspread = np.maximum.reduce([1.4826 * smad, np.sqrt(np.clip(sbase * (1 - sbase), 0.01, None) / np.maximum(sm, 1.0)), np.full(n, 0.03)])
    react_score = np.where(sm >= 3 * bin_s, np.clip((share - sbase) / sspread, 0, None), 0.0)     # needs about 3 messages a second to mean anything
    weight = np.clip((base / bin_s - 2.0) / 8.0, 0.0, 1.0)                     # from about 2 messages a second up to 10, reactions count more and more
    score = np.maximum(speed_score, 0) + weight * react_score
    score = np.where(speed_score < 0, speed_score + weight * react_score, score)
    gap_bins = max(1, int(min_gap_s / bin_s))
    cand = [i for i in range(n) if score[i] >= min_score and counts[max(0, i - 1):i + 2].sum() >= min_messages
            and score[i] >= score[max(0, i - 2):i + 3].max()]
    cand.sort(key=lambda i: -score[i])
    chosen: list[int] = []
    for i in cand:
        if all(abs(i - j) > gap_bins for j in chosen):
            chosen.append(i)
    spikes = []
    for i in chosen:
        thr = 0.25 * score[i]                                            # where it began to climb (in speed or in reactions)
        j = i
        while j > 0 and score[j - 1] > thr:
            j -= 1
        rise_t, peak_t = j * bin_s, (i + 0.5) * bin_s
        window = [m for t, m in chat if rise_t <= t <= peak_t + 10 and m]
        hype = (sum(1 for m in window if HYPE.search(m)) / len(window)) if window else 0.0
        spikes.append({"time": peak_t, "rise": rise_t, "top": top_tokens(window), "score": float(score[i]) * (1 + hype_boost * hype),
                       "ratio": float(sm[i] / max(base[i], 0.1)), "msgs_per_s": float(sm[i] / bin_s),
                       "baseline_per_s": float(base[i] / bin_s), "hype": hype, "n_messages": int(counts[max(0, j):i + 2].sum())})
        spikes[-1]["rating"] = rating_of(spikes[-1]["score"])
    spikes.sort(key=lambda s: -s["score"])
    return spikes


def plan_clips(spikes: list[dict], duration: float, *, lead: float = 15.0, tail: float = 10.0,
               min_len: float = 15.0, max_len: float = 60.0) -> list[dict]:
    """Turn spikes into clip windows. Chat reacts after the moment, so a clip starts `lead` seconds before the spike began to rise
    and ends `tail` seconds after its peak; short windows are extended backwards (the moment is earlier, not later)."""
    out = []
    for rank, s in enumerate(spikes, 1):
        start = max(0.0, s["rise"] - lead)
        end = min(duration, s["time"] + tail)
        if end - start < min_len:
            start = max(0.0, end - min_len)
            end = min(duration, max(end, start + min_len))
        if end - start > max_len:
            end = start + max_len
        out.append({**s, "rank": rank, "start": start, "end": end})
    return out


# ------------------------------------------------------------------------------------------------ looking back (sound)

def find_loud_moments(loud: list[float], *, bin_s: int = 5, min_score: float = 4.0, min_gap: float = 60.0, window_s: float = 600.0) -> list[dict]:
    """Moments where the sound jumps far above the stream's normal level (a shout, an explosion, the crowd going wild), for the part
    of a stream there is no chat for. loud = dB per second. Each moment has the same fields as a chat spike, with `ratio` meaning
    "dB above normal"; the score is how many typical wobbles of the sound that is."""
    if len(loud) < bin_s * 6:
        return []
    x = np.maximum(np.asarray(loud, dtype=float), -60.0)                       # silence and black screens count as -60 dB, not -90
    n = len(x) // bin_s
    bins = x[: n * bin_s].reshape(n, bin_s).mean(axis=1)
    half = max(6, int(window_s / bin_s / 2))
    found = []
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        seg = bins[lo:hi]
        base = float(np.median(seg))
        mad = float(np.median(np.abs(seg - base)))
        score = (bins[i] - base) / max(1.4826 * mad, 1.5)
        if score >= min_score and bins[i] > -45.0:                              # a very quiet stretch is not a moment
            found.append({"time": (i + 0.5) * bin_s, "rise": max(0.0, i * bin_s - bin_s), "score": float(score),
                          "ratio": round(float(bins[i] - base), 1), "top": [f"{bins[i] - base:+.0f} dB louder than usual"]})
    chosen: list[dict] = []
    for sp in sorted(found, key=lambda s_: -s_["score"]):                      # strongest first, nothing within min_gap of a stronger one
        if all(abs(sp["time"] - c["time"]) > min_gap for c in chosen):
            chosen.append(sp)
    for sp in chosen:
        sp["rating"] = rating_of(sp["score"])
        sp["source"] = "video"
    return sorted(chosen, key=lambda s_: s_["time"])


# ------------------------------------------------------------------------------------------------ cutting

def hms(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def cut_clip(video: str, start: float, end: float, out_path: Path) -> None:
    """Cut [start, end] of a video into out_path (re-encoded, so the cut is exact)."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", str(video), "-t", f"{end - start:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", str(out_path)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not Path(out_path).exists():
        raise RuntimeError(f"ffmpeg could not cut {Path(out_path).name}: {r.stderr[-300:]}")


def write_reports(folder: Path, moments: list[dict]) -> None:
    folder = Path(folder)
    lines = ["STREAM MOMENTS (strongest first)", "Each clip starts a little before the chat spike began, because chat reacts after the moment.", ""]
    for m in moments:
        lines.append(f"#{m['rank']}  at {hms(m['time'])}  |  {m['ratio']:.1f}x normal chat speed  |  score {m['score']:.1f}  |  clip {hms(m['start'])} to {hms(m['end'])}"
                     + (f"  |  {m['file']}" if m.get("file") else ""))
    (folder / "moments.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with open(folder / "moments.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "spike_time", "clip_start", "clip_end", "times_normal", "score", "msgs_per_s", "hype_share", "file"])
        for m in moments:
            w.writerow([m["rank"], hms(m["time"]), hms(m["start"]), hms(m["end"]), f"{m['ratio']:.2f}", f"{m['score']:.2f}",
                        f"{m['msgs_per_s']:.2f}", f"{m['hype']:.2f}", m.get("file", "")])


# ------------------------------------------------------------------------------------------------ getting a stream and its chat

def fetch_chat(url: str, folder: Path, log=print) -> Path:
    """Download the chat replay of a stream VOD into folder. YouTube works through yt-dlp; Twitch needs  pip install chat-downloader."""
    folder.mkdir(parents=True, exist_ok=True)
    if re.search(r"twitch\.tv", url):
        try:
            from chat_downloader import ChatDownloader
        except ImportError:
            raise SystemExit("For Twitch chat, install the helper once:  pip install chat-downloader   (then run this again)")
        log("Downloading the Twitch chat (this can take a few minutes for a long stream) ...")
        rows = []
        for msg in ChatDownloader().get_chat(url):
            if "time_in_seconds" in msg:
                rows.append({"time_in_seconds": msg["time_in_seconds"], "message": msg.get("message", "")})
        path = folder / "chat.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        return path
    try:
        import yt_dlp
    except ImportError:
        raise SystemExit("Install yt-dlp:  pip install yt-dlp")
    log("Downloading the YouTube chat replay ...")
    opts = {"skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"], "quiet": True, "no_warnings": True,
            "outtmpl": str(folder / "chat.%(ext)s")}
    with yt_dlp.YoutubeDL(opts) as y:
        y.extract_info(url, download=True)
    found = sorted(folder.glob("chat*.live_chat.json")) or sorted(folder.glob("*live_chat*"))
    if not found:
        raise SystemExit("This stream has no chat replay to download. Give a chat file with --chat instead.")
    return found[0]


def probe_duration(video: str) -> float:
    from .media import probe
    return float(probe(str(video)).duration)


# ------------------------------------------------------------------------------------------------ live: watch a stream as it happens

class LiveWatcher:
    """Watches chat as it arrives and clips the moments the chat goes wild, shortly after each one.

    Feed it chat with add(wall_time, text) and call step(now) every few seconds. A spike is only handled once it has
    finished (its peak plus `tail` seconds have passed) and the recording is long enough to contain the clip.
    The recording's time line is lined up with chat using the recording's current length and `latency` (how many seconds
    the recording runs behind the live chat; about 15 for most streams).

    Every spike becomes a numbered moment with a 0-100 rating. At or above `auto_rating` it is clipped by itself; below it
    the moment is only flagged, and you can clip it later with clip_flagged(n). Without hooks a clip is cut into out_dir
    as an .mp4; the app passes on_clip instead, to add the clip to a project."""

    def __init__(self, out_dir, *, bin_s=5.0, lead=15.0, tail=10.0, min_gap=60.0, min_score=4.0, warmup=300.0, latency=15.0,
                 rec_duration=None, cut=None, max_clips=0, auto_rating=0, on_clip=None, on_flag=None, log=print):
        self.out = Path(out_dir)
        self.bin_s, self.lead, self.tail, self.min_gap, self.min_score = bin_s, lead, tail, min_gap, min_score
        self.warmup, self.latency, self.max_clips, self.log = warmup, latency, max_clips, log
        self.auto_rating, self.on_clip, self.on_flag = auto_rating, on_clip, on_flag
        self.behind = None        # optional (now, recording length) -> True while the recording is still catching up with the live stream
        self.rec_duration = rec_duration or (lambda: 0.0)
        self.cut = cut or cut_clip
        self.video = ""
        self.t0: float | None = None
        self.chat: list[tuple[float, str]] = []
        self.reacts: list[bool] = []                       # is_reaction() of each message in self.chat, worked out once when it arrives
        self.moments: list[dict] = []        # clipped
        self.flagged: list[dict] = []        # found, below the auto-clip rating: waiting for you
        self.pending: list[dict] = []        # found, waiting for the recording to catch up
        self.seen: list[tuple[float, float]] = []          # (chat time, score) of every spike already handled
        self.seq = 0                                       # numbers every moment (clipped or flagged) in the order found
        self.file_seq = 0

    def add(self, wall: float, text: str = "", author: str = "") -> None:
        if is_noise(text, author):
            return
        if self.t0 is None:
            self.t0 = wall
        self.chat.append((wall - self.t0, text))
        self.reacts.append(is_reaction(text))

    def _rec_time(self, chat_t: float, now: float, rec_len: float) -> float:
        return rec_len - now + self.latency + (self.t0 or 0.0) + chat_t

    def all_moments(self) -> list[dict]:
        return sorted(self.moments + self.flagged, key=lambda m: m["n"])

    def _do_clip(self, plan: dict) -> bool:
        """Turn a moment into a clip (through the app's hook, or by cutting a file). False if it failed."""
        try:
            if self.on_clip:
                self.on_clip(plan)
            else:
                self.file_seq += 1
                name = f"clip_{self.file_seq:02d}_at_{hms(plan['time']).replace(':', 'h', 1).replace(':', 'm')}s_{plan['ratio']:.0f}x.mp4"
                self.out.mkdir(parents=True, exist_ok=True)
                self.log(f"Moment #{plan['n']} at {hms(plan['time'])} ({plan['ratio']:.1f}x normal chat): cutting {name}")
                self.cut(self.video, plan["rec_start"], plan["rec_end"], self.out / name)
                plan["file"] = name
        except (RuntimeError, OSError) as e:
            self.log(f"  ! {e}")
            return False
        plan["state"] = "clipped"
        self.moments.append(plan)
        return True

    def step(self, now: float, final: bool = False) -> list[dict]:
        """Look for new spikes and handle what is ready. Returns the moments clipped in this step."""
        if self.t0 is None:
            return []
        elapsed = now - self.t0
        if elapsed < self.warmup and not final:
            return []
        if not -3600 < elapsed < 3 * 86400:                  # the computer's clock and the chat's timestamps disagree by far too much
            if not getattr(self, "_skew_told", False):
                self._skew_told = True
                self.log("! The chat's time stamps and this computer's clock are far apart. Check the computer's date and time.")
            return []
        found = find_spikes(self.chat, elapsed, bin_s=self.bin_s, min_gap_s=self.min_gap, min_score=self.min_score, causal=True, reactions=self.reacts)
        for sp in found:
            ready = final or sp["time"] + self.tail + self.bin_s <= elapsed
            # a spike close to one already handled is skipped, unless it is much stronger (a weak false alarm must not hide a real moment)
            if ready and all(abs(sp["time"] - t) > self.min_gap or sp["score"] > 1.5 * s for t, s in self.seen):
                self.seen.append((sp["time"], sp["score"]))
                self.pending.append(sp)
        done: list[dict] = []
        rec_len = self.rec_duration()
        if self.behind and not final and self.behind(now, rec_len):
            return []                                                          # the recording is still catching up: its time line is not live yet
        for sp in list(self.pending):
            plan = plan_clips([sp], elapsed, lead=self.lead, tail=self.tail)[0]
            start = max(0.0, self._rec_time(plan["start"], now, rec_len))
            end = self._rec_time(plan["end"], now, rec_len)
            if end > rec_len + 0.5 and not final:
                continue                                                       # the recording has not reached it yet
            end = min(end, rec_len)
            self.pending.remove(sp)
            if end - start < 3:
                continue
            self.seq += 1
            plan.update(n=self.seq, rec_start=start, rec_end=end)
            if plan["rating"] >= self.auto_rating and not (self.max_clips and len(self.moments) >= self.max_clips):
                if self._do_clip(plan):
                    done.append(plan)
            else:
                plan["state"] = "flagged"
                self.flagged.append(plan)
                if self.on_flag:
                    self.on_flag(plan)
        if done and not self.on_clip:
            self.write()
        return done

    def add_backlog(self, plans: list[dict]) -> list[dict]:
        """Moments found in the part of the recording from before the watch began (they carry rec_start/rec_end already).
        They are numbered, then clipped or flagged by their rating like any other moment. Returns the ones clipped."""
        done: list[dict] = []
        for plan in sorted(plans, key=lambda p: p["time"]):
            self.seq += 1
            plan["n"] = self.seq
            if plan["rating"] >= self.auto_rating and not (self.max_clips and len(self.moments) >= self.max_clips):
                if self._do_clip(plan):
                    done.append(plan)
            else:
                plan["state"] = "flagged"
                self.flagged.append(plan)
                if self.on_flag:
                    self.on_flag(plan)
        return done

    def clip_flagged(self, n: int) -> dict | None:
        """Clip a flagged moment (by its number) that was below the auto-clip rating."""
        for m in self.flagged:
            if m["n"] == n:
                if self._do_clip(m):
                    self.flagged.remove(m)
                    if not self.on_clip:
                        self.write()
                    return m
                return None
        return None

    def window_stats(self, t_from: float, t_to: float) -> dict:
        """How lively chat was in a stretch (chat time, seconds) against the stream's normal speed: the numbers a chat spike would have,
        so a clip made by hand can be rated and explained the same way."""
        mine = [(t, m) for t, m in self.chat if t_from <= t <= t_to]
        out = {"n_messages": len(mine), "ratio": 0.0, "msgs_per_s": 0.0, "baseline_per_s": 0.0, "hype": 0.0, "top": [], "score": 0.0, "rating": 0}
        if not mine or t_to <= t_from:
            return out
        span = max(30.0, self.chat[-1][0] - self.chat[0][0])
        bins = np.zeros(int(span // 30) + 1)
        for t, _ in self.chat:
            bins[min(len(bins) - 1, int(max(0.0, t - self.chat[0][0]) // 30))] += 1
        base = max(0.05, float(np.median(bins)) / 30.0)                          # the usual messages per second over the whole recording so far
        rate = len(mine) / (t_to - t_from)
        hype = sum(1 for _, m in mine if HYPE.search(m)) / len(mine)
        ratio = rate / base
        score = max(0.0, (ratio - 1.0) * 5.0) * (1 + 0.5 * hype)
        out.update(ratio=round(ratio, 2), msgs_per_s=round(rate, 2), baseline_per_s=round(base, 2), hype=round(hype, 2), score=round(score, 2),
                   top=top_tokens([m for _, m in mine]), rating=rating_of(score))
        return out

    def clip_now(self, now: float, seconds: float = 45.0) -> dict | None:
        """The "Clip now" button: clip the last `seconds` of the recording, whatever the chat did."""
        rec_len = self.rec_duration()
        if rec_len < 5 or self.t0 is None:
            return None
        start, end = max(0.0, rec_len - seconds), max(0.0, rec_len - 1.0)
        self.seq += 1
        plan = {"n": self.seq, "rank": 0, "time": max(0.0, now - self.t0 - self.latency), "rise": 0.0, "score": 0.0, "rating": 0, "ratio": 0.0,
                "msgs_per_s": 0.0, "baseline_per_s": 0.0, "hype": 0.0, "n_messages": 0, "top": [], "start": 0.0, "end": 0.0,
                "rec_start": start, "rec_end": end, "manual": True}
        plan["start"], plan["end"] = plan["time"] - (end - start), plan["time"]
        plan.update(self.window_stats(plan["start"], plan["time"]))               # rate it by the chat in those seconds, like any moment
        if self._do_clip(plan):
            if not self.on_clip:
                self.write()
            return plan
        return None

    def write(self) -> None:
        ranked = sorted(self.moments, key=lambda m: -m["score"])
        for i, m in enumerate(ranked, 1):
            m["rank"] = i
        self.out.mkdir(parents=True, exist_ok=True)
        write_reports(self.out, ranked)


def live_state(url: str, extra: dict | None = None) -> tuple[str, str, str]:
    """Ask yt-dlp about a channel or stream link: (state, title, note). state is "live", "upcoming" (scheduled, not started),
    "ended" (a stream that is over), "offline" (a channel that is not live now) or "error" (the check itself failed; note says why).

    extra: yt-dlp options (the app passes its YouTube helper settings: the JavaScript runtime and your login)."""
    try:
        import yt_dlp
        # ignore_no_formats_error: we only want to know whether it is live, so a stream with no usable format is still "live"
        opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 20, "logger": _QuietLog(),
                "ignore_no_formats_error": True, **(extra or {})}
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False)
    except Exception as e:  # noqa: BLE001
        raw = str(e)
        if re.search(r"offline|not currently live|is not live|no live", raw, re.I):
            return "offline", "", "The channel is not live right now."
        if re.search(r"not a bot|confirm you.re not a (bot|robot)", raw, re.I):
            return "error", "", ("The check failed: YouTube is asking this computer to prove it is not a robot (it happens after many checks in a row). "
                                 "Open Settings, choose the browser you are signed in to YouTube with (YouTube login), and it should work again.")
        try:
            from .gui.ytauth import download_message
            reason = download_message(raw, "")
        except Exception:  # noqa: BLE001
            reason = re.sub(r"\x1b\[[0-9;]*m", "", raw).replace("ERROR:", "").strip()
        return "error", "", f"The check failed: {reason[:260]}"
    info = info or {}
    status, title = info.get("live_status"), str(info.get("title") or "")
    if info.get("is_live") or status == "is_live":
        return "live", title or "live", ""
    if status == "is_upcoming":
        return "upcoming", title, "It is scheduled but has not started yet."
    if status in ("was_live", "post_live"):
        return "ended", title, "That stream has ended (it is a finished video now)."
    return "offline", title, "It is not live right now."


def check_live(url: str, extra: dict | None = None) -> str:
    """The title of the stream when this channel or stream link is live right now, else "" (works for Twitch and YouTube)."""
    state, title, _ = live_state(url, extra)
    return title if state == "live" else ""


def find_recording(work: Path, min_bytes: int = 200_000) -> str | None:
    """The stream.* file the recorder is writing, once it has some content."""
    found = sorted(Path(work).glob("stream.*"))
    return str(found[0]) if found and found[0].stat().st_size > min_bytes else None


class Recording:
    """A running ffmpeg that is writing the live stream to a file. poll() / terminate() / stderr work like a Popen."""

    def __init__(self, proc, log_path: Path, title: str = ""):
        self.proc, self.log_path, self.title = proc, Path(log_path), title
        self.preroll = self.window = 0.0

    def poll(self):
        return self.proc.poll()

    def terminate(self) -> None:
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"q")                  # ffmpeg's way of saying "wrap up what you have"
                self.proc.stdin.flush()
                self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                pass
            if self.proc.poll() is None:
                self.proc.terminate()
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass

    @property
    def stderr(self):
        path = self.log_path
        return type("Log", (), {"read": staticmethod(lambda: path.read_text(errors="replace") if path.exists() else "")})()


LIVE_FORMATS = ("best[height<={q}]/best", "best", "bv*[height<={q}]+ba/b", "bv*+ba/b", "w")      # tried in this order


class _QuietLog:
    """yt-dlp prints every failed attempt as a red ERROR line in the app's window. We try several formats on purpose, so say nothing."""

    def debug(self, msg):
        pass

    info = warning = error = debug


YOUTUBE_CLIENTS = (None, ["web_safari"], ["tv"], ["mweb"], ["android_vr"])       # YouTube treats each kind of app differently: if one is refused, another often works


def resolve_live(url: str, quality: int, extra: dict | None = None, ydl_class=None) -> dict:
    """Ask yt-dlp how to open a live stream. Tries several format choices (YouTube changes what it offers, and a too-strict request is
    what causes "Requested format is not available") and, for YouTube, several kinds of client. The error raised is the FIRST one,
    from the normal way of asking: it is the most useful when everything fails."""
    import yt_dlp
    cls = ydl_class or yt_dlp.YoutubeDL
    first: Exception | None = None
    youtube = bool(re.search(r"youtube\.com|youtu\.be", url))
    for clients in (YOUTUBE_CLIENTS if youtube else (None,)):
        for fmt in (LIVE_FORMATS if clients is None else LIVE_FORMATS[:2]):
            opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True, "socket_timeout": 30, "logger": _QuietLog(),
                    **(extra or {}), "format": fmt.format(q=quality)}
            if clients:
                opts["extractor_args"] = {**(opts.get("extractor_args") or {}), "youtube": {"player_client": clients}}
            try:
                with cls(opts) as y:
                    info = y.extract_info(url, download=False)
                if info and (info.get("url") or info.get("requested_formats")):
                    return info
            except yt_dlp.utils.DownloadError as e:
                first = first or e
    raise RuntimeError(str(first) if first else "No way to open this stream was found.")


def ffmpeg_inputs(info: dict) -> list[str]:
    """The ffmpeg input arguments for a resolved stream: one address, or separate picture and sound addresses."""
    formats = info.get("requested_formats") or [info]
    args: list[str] = []
    for f in formats:
        headers = f.get("http_headers") or info.get("http_headers") or {}
        if headers:
            args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
        args += ["-i", f["url"]]
    if len(formats) > 1:
        args += ["-map", "0:v:0?", "-map", "1:a:0?"] if len(formats) == 2 else []
    return args


def hls_window(playlist: str, seconds: float) -> tuple[int, float, float]:
    """From the text of a live HLS playlist: (how many segments back from the end to start, the seconds that gives, the seconds the
    playlist holds in all). (0, 0, total) if the playlist has no segments."""
    durations = [float(m) for m in re.findall(r"#EXTINF:([0-9.]+)", playlist)]
    total = sum(durations)
    if not durations:
        return 0, 0.0, 0.0
    got, count = 0.0, 0
    for d in reversed(durations):
        if got >= seconds:
            break
        got += d
        count += 1
    return count, got, total


def fetch_playlist(url: str, headers: dict | None = None, timeout: float = 20.0) -> str:
    import urllib.request
    req = urllib.request.Request(url, headers=headers or {})
    from .net import relaxed_context
    with urllib.request.urlopen(req, timeout=timeout, context=relaxed_context()) as r:                       # noqa: S310 - the address comes from yt-dlp
        return r.read().decode("utf-8", "replace")


def rewind_args(info: dict, seconds: float, log, fetch=None) -> tuple[list[str], float, float]:
    """The ffmpeg option that starts a live recording `seconds` before "now" (YouTube keeps a rewind window of live streams that
    allow it), plus how many seconds that really gives and how many the stream offers. ([], 0, 0) if it cannot be done."""
    formats = info.get("requested_formats") or [info]
    first = formats[0]
    if ".m3u8" not in str(first.get("url", "")) and "m3u8" not in str(first.get("protocol", "")):
        log("This stream cannot be rewound (it is not offered as a rewindable playlist).")
        return [], 0.0, 0.0
    try:
        text = (fetch or fetch_playlist)(first["url"], first.get("http_headers") or info.get("http_headers") or {})
        count, got, total = hls_window(text, seconds)
    except Exception as e:  # noqa: BLE001 - the playlist could not be read: record from now on, as usual
        log(f"Could not read how far back this stream goes ({type(e).__name__}).")
        return [], 0.0, 0.0
    if count <= 3:                                                                # ffmpeg already starts about 3 segments back
        return [], 0.0, total
    return ["-live_start_index", str(-count)], got, total


def start_recording(url: str, work: Path, quality: int, log, extra: dict | None = None, lookback: float = 0.0, fetch=None) -> Recording:
    """Record the live stream into work/stream.ts (a .ts file can be read while it is still growing).
    lookback: also take this many seconds from before now, as far as the stream allows (see rewind_args)."""
    info = resolve_live(url, quality, extra)
    work.mkdir(parents=True, exist_ok=True)
    out, log_path = work / "stream.ts", work / "ffmpeg.log"
    pre, got, total = [], 0.0, 0.0
    if lookback > 0:
        pre, got, total = rewind_args(info, lookback, log, fetch)
    inputs = ffmpeg_inputs(info)
    if pre:
        patched, i = [], 0
        while i < len(inputs):
            if inputs[i] == "-i":
                patched += pre
            patched.append(inputs[i])
            i += 1
        inputs = patched
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-c", "copy", "-f", "mpegts", str(out)]
    log("Recording the stream ..." if not pre else f"Recording the stream, starting {int(got // 60)} min back ...")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=open(log_path, "wb"))
    rec = Recording(proc, log_path, str(info.get("title") or ""))
    rec.preroll, rec.window = float(got), float(total)                          # seconds of past in the file / the stream offers
    return rec


# ------------------------------------------------------------------------------------------------ the whole past of a live stream

_PAST_SCRIPT = (
    "import json, sys\n"
    "import yt_dlp\n"
    "opts = json.loads(sys.argv[1])\n"
    "if isinstance(opts.get('cookiesfrombrowser'), list):\n"
    "    opts['cookiesfrombrowser'] = tuple(opts['cookiesfrombrowser'])\n"
    "def hook(d):\n"
    "    if d.get('status') == 'downloading':\n"
    "        print(json.dumps({'i': d.get('fragment_index'), 'n': d.get('fragment_count'), 'f': str(d.get('tmpfilename') or d.get('filename') or ''),\n"
    "                          'b': d.get('downloaded_bytes')}), flush=True)\n"
    "opts['progress_hooks'] = [hook]\n"
    "try:\n"
    "    with yt_dlp.YoutubeDL(opts) as y:\n"
    "        y.download([sys.argv[2]])\n"
    "except Exception as e:\n"
    "    print('ERROR: ' + str(e), file=sys.stderr)\n"
    "    sys.exit(1)\n"
)


def past_command(url: str, stem: Path, quality: int, extra: dict | None = None) -> list[str]:
    """The command that makes yt-dlp download a live stream from its very beginning (its "live from start" mode) into <stem>.f<id>.<ext>
    files, one for the picture and one for the sound. It keeps going until the stream ends, so the caller stops it."""
    opts = {"live_from_start": True, "noplaylist": True, "quiet": True, "no_warnings": True, "nopart": True, "outtmpl": str(stem),
            "format": f"bv*[vcodec^=avc1][height<={quality}]+ba[ext=m4a]/bv*[height<={quality}]+ba/b[height<={quality}]/b",
            "socket_timeout": 30, "fragment_retries": 10, "retries": 10, **(extra or {})}
    return [sys.executable, "-c", _PAST_SCRIPT, json.dumps(opts), url]


class PastDownload:
    """yt-dlp downloading a live stream from its start. Progress comes from its output: for each file, how many pieces are done; the
    goal is the number of pieces the stream already had when this began (everything after that is what the live recording covers)."""

    def __init__(self, url: str, work: Path, quality: int = 720, extra: dict | None = None, cmd: list[str] | None = None):
        import threading
        self.work = Path(work)
        self.work.mkdir(parents=True, exist_ok=True)
        for old in self.work.glob("past*"):
            try:
                old.unlink()
            except OSError:
                pass
        self.progress: dict[str, tuple[int, int]] = {}          # file -> (pieces done, pieces the stream had)
        self.goal: int | None = None
        self.log_path = self.work / "past_ytdlp.log"
        with open(self.log_path, "wb") as err:
            self.proc = subprocess.Popen(cmd or past_command(url, self.work / "past", quality, extra), stdout=subprocess.PIPE,
                                         stderr=err, stdin=subprocess.DEVNULL, text=True, errors="replace")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            i, n, f = d.get("i"), d.get("n"), str(d.get("f") or "")
            if isinstance(i, int) and f:
                if self.goal is None and isinstance(n, int) and n > 0:
                    self.goal = n
                self.progress[f] = (i, n if isinstance(n, int) else 0)

    def fraction(self) -> float:
        """0 to 1: how much of the past is downloaded (the slowest file counts)."""
        if not self.goal or not self.progress:
            return 0.0
        return max(0.0, min(1.0, min(i for i, _ in self.progress.values()) / self.goal))

    def done(self) -> bool:
        return bool(self.goal) and len(self.progress) >= 1 and min(i for i, _ in self.progress.values()) >= self.goal - 1

    def alive(self) -> bool:
        return self.proc.poll() is None

    def error(self) -> str:
        try:
            tail = self.log_path.read_text(errors="replace")[-1500:]
        except OSError:
            tail = ""
        return re.sub(r"\x1b\[[0-9;]*m", "", tail).strip()

    MEDIA = (".mp4", ".m4a", ".webm", ".mkv", ".mp3", ".opus", ".ogg", ".aac", ".ts", ".m4v", ".mov", ".flac", ".wav")

    def files(self) -> list[Path]:
        """The finished picture and sound files. The loose pieces yt-dlp keeps while a part is arriving (past.f299.mp4.part-Frag123, .part, .ytdl, .temp)
        are not media: joining them in would make the join fail."""
        return sorted(f for f in self.work.glob("past*") if f.is_file() and f.suffix.lower() in self.MEDIA and "-Frag" not in f.name
                      and ".part" not in f.name and ".temp" not in f.name)

    def size(self) -> int:
        return sum(f.stat().st_size for f in self.work.glob("past*") if f.is_file() and f.name != self.log_path.name)

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                self.proc.kill()

    def discard(self) -> None:
        self.stop()
        for f in self.work.glob("past*"):                                     # the finished files and the loose pieces
            if f.is_file() and f.name != self.log_path.name:
                try:
                    f.unlink()
                except OSError:
                    pass


def plain_past_error(raw: str) -> str:
    """Words a person can act on for why the download from the start of a stream stopped (yt-dlp's own text is long and full of options)."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", raw or "").strip()
    low = text.lower()
    if re.search(r"subscriber|subscribers-only|sub-only", low):
        return ("This channel only lets its subscribers watch past broadcasts, so the part before you joined cannot be downloaded. "
                "The live part is still being recorded. Try a channel whose past broadcasts are public, or choose \"The last 15 minutes (quick)\".")
    if re.search(r"not a bot|confirm you.re not|sign in to", low):
        return ("YouTube is asking this computer to prove it is not a bot. Open Settings, choose the browser you are signed in to YouTube with "
                "(YouTube login), and try again.")
    if re.search(r"members-only|members only|join this channel|private video", low):
        return "This stream is for members only, so its past cannot be downloaded."
    if re.search(r"fragment \d+ not found|unable to continue|http error 40[34]|http error 410", low):
        return ("YouTube no longer has the first part of this stream: it only keeps the most recent hours of a long live stream, so it cannot be "
                "downloaded from its start. The app looks back as far as YouTube still allows instead.")
    if re.search(r"requested format is not available|no video formats", low):
        return "The site would not give the early part of this stream. Not every stream can be watched from its start."
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    last = re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?([\w-]+:\s+)?", "", lines[-1]) if lines else ""
    return last[:240] or "No reason was given."


def merge_past(files: list[Path], out_dir: Path, log=lambda t: None) -> Path:
    """Put the downloaded picture and sound files together into one playable file, without re-encoding. Returns its path."""
    files = [Path(f) for f in files]
    if not files:
        raise RuntimeError("nothing was downloaded")
    ext = ".mkv" if any(f.suffix.lower() == ".webm" for f in files) else ".mp4"
    out = Path(out_dir) / ("past" + ext)
    cmd = ["ffmpeg", "-y", "-v", "error", "-nostdin"]
    for f in files:
        cmd += ["-i", str(f)]
    for i in range(len(files)):
        cmd += ["-map", str(i)]
    cmd += ["-c", "copy"] + (["-movflags", "+faststart"] if ext == ".mp4" else []) + [str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        raise RuntimeError("could not join the picture and sound: " + (r.stderr or "").strip()[-200:])
    return out


def trim_tail(path: Path, keep_seconds: float, log=lambda t: None) -> Path:
    """Keep only the last `keep_seconds` of a recording (no re-encoding), in the same file name. Returns the path."""
    path = Path(path)
    dur = probe_duration(str(path))
    start = max(0.0, dur - keep_seconds)
    tmp = path.with_name("trim_" + path.name)
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-ss", f"{start:.1f}", "-i", str(path), "-c", "copy", "-avoid_negative_ts", "make_zero",
                        *(["-movflags", "+faststart"] if path.suffix.lower() == ".mp4" else []), str(tmp)], capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("could not cut out the last part: " + (r.stderr or "").strip()[-200:])
    tmp.replace(path)
    return path


class ChatUnavailable(Exception):
    """The live chat could not be read. `permanent` means trying again will not help (the chat helper is not installed)."""

    def __init__(self, reason: str, permanent: bool = False):
        super().__init__(reason)
        self.permanent = permanent


def is_youtube(url: str) -> bool:
    return bool(re.search(r"(?:youtube\.com|youtu\.be)/", url))


_RENDERERS = ("liveChatTextMessageRenderer", "liveChatPaidMessageRenderer", "liveChatMembershipItemRenderer")


def parse_yt_chat_line(line) -> list[tuple[float, str, str]]:
    """One line of yt-dlp's live chat file as [(wall clock seconds, text, author)]. Understands both the live form (each action
    wrapped like a replay) and the plain form; anything else (tickers, banners, garbage) gives []."""
    try:
        obj = json.loads(line)
    except (ValueError, TypeError):
        return []
    if not isinstance(obj, dict):
        return []
    wrapped = obj.get("replayChatItemAction")
    actions = wrapped.get("actions", []) if isinstance(wrapped, dict) else [obj]
    out = []
    for a in actions:
        item = ((a.get("addChatItemAction") or {}).get("item") or {}) if isinstance(a, dict) else {}
        for key in _RENDERERS:
            r = item.get(key)
            if not isinstance(r, dict):
                continue
            try:
                wall = int(r["timestampUsec"]) / 1e6
            except (KeyError, ValueError, TypeError):
                continue
            author = r.get("authorName") or {}
            out.append((wall, _runs(r.get("message")), str(author.get("simpleText", "")) if isinstance(author, dict) else ""))
    return out


_YTDLP_CHAT_SCRIPT = (
    "import json, sys\n"
    "import yt_dlp\n"
    "opts = json.loads(sys.argv[1])\n"
    "if isinstance(opts.get('cookiesfrombrowser'), list):\n"
    "    opts['cookiesfrombrowser'] = tuple(opts['cookiesfrombrowser'])\n"
    "try:\n"
    "    with yt_dlp.YoutubeDL(opts) as y:\n"
    "        y.download([sys.argv[2]])\n"
    "except Exception as e:\n"
    "    print('ERROR: ' + str(e), file=sys.stderr)\n"
    "    sys.exit(1)\n"
)


def ytdlp_chat_command(url: str, stem: Path, extra: dict | None = None) -> list[str]:
    """The command that makes yt-dlp write a YouTube stream's live chat to <stem>.live_chat.json for as long as the stream runs.
    (yt-dlp is kept up to date for YouTube's changes; the separate chat helper is not.)"""
    opts = {"skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"], "outtmpl": str(stem), "nopart": True,
            "noplaylist": True, "quiet": True, "no_warnings": True, "socket_timeout": 30, **(extra or {})}
    return [sys.executable, "-c", _YTDLP_CHAT_SCRIPT, json.dumps(opts), url]


def read_chat_ytdlp(url: str, add, stop, log=lambda text: None, on_open=None, work=None, extra=None) -> int:
    """Read a YouTube live chat through yt-dlp: it writes the chat to a file as it arrives, and this follows that file.
    Returns how many messages arrived. Raises ChatUnavailable if yt-dlp ended without producing any chat."""
    import subprocess
    import tempfile
    work = Path(work) if work else Path(tempfile.mkdtemp(prefix="wantedclip_chat_"))
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("chat*live_chat*"):
        try:
            old.unlink()
        except OSError:
            pass
    err_path = work / "chat_ytdlp.log"
    with open(err_path, "wb") as err:
        proc = subprocess.Popen(ytdlp_chat_command(url, work / "chat", extra), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
    pos, buf, n, opened = 0, b"", 0, False
    try:
        while True:
            finished = proc.poll() is not None                       # check first, so the last lines are still read after it exits
            files = sorted(work.glob("chat*live_chat*"))
            if files:
                if not opened:
                    opened = True
                    if on_open:
                        on_open()
                with open(files[0], "rb") as f:
                    f.seek(pos)
                    data = f.read()
                pos += len(data)
                *lines, buf = (buf + data).split(b"\n")
                for line in lines:
                    for wall, text, author in parse_yt_chat_line(line):
                        add(wall, text, author)
                        n += 1
            if finished or stop.is_set():
                break
            stop.wait(1.0)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                proc.kill()
    if not opened and not stop.is_set():
        tail = err_path.read_text(errors="replace")[-300:] if err_path.exists() else ""
        tail = re.sub(r"\x1b\[[0-9;]*m", "", tail).replace("ERROR:", "").strip()
        raise ChatUnavailable("YouTube would not give the chat" + (f": {tail}" if tail else " (this stream may have chat turned off)."))
    return n


def read_chat_helper(url: str, add, stop, log=lambda text: None, on_open=None) -> int:
    """Read live chat with the chat-downloader helper (works for Twitch; for YouTube it is the fallback). Raises
    ChatUnavailable, with a readable reason, when the helper is missing or the chat could not be opened."""
    import time
    try:
        from chat_downloader import ChatDownloader
    except ImportError as e:
        raise ChatUnavailable("Live chat needs a one-time install of the chat helper (pip install chat-downloader).", permanent=True) from e
    try:
        try:
            chat = ChatDownloader().get_chat(url, message_types=["text_message"])
        except TypeError:
            chat = ChatDownloader().get_chat(url)
    except Exception as e:  # noqa: BLE001 - chat disabled, stream not found, YouTube changed something ...
        raise ChatUnavailable(f"Could not open the chat: {type(e).__name__}: {str(e)[:200]}") from e
    if on_open:
        on_open()
    n = 0
    for msg in chat:
        if stop.is_set():
            break
        ts = msg.get("timestamp")
        wall = ts / 1e6 if isinstance(ts, (int, float)) and ts > 1e12 else time.time()
        author = msg.get("author") or {}
        add(wall, msg.get("message") or "", author.get("name", "") if isinstance(author, dict) else "")
        n += 1
    return n


def read_chat(url: str, add, stop, log=lambda text: None, on_open=None, work=None, extra=None) -> int:
    """Read live chat and call add(wall_time, text, author) for every message, until the chat ends or `stop` is set. Returns how
    many messages arrived. YouTube goes through yt-dlp (the chat helper is the fallback); Twitch uses the chat helper.
    Raises ChatUnavailable, with a readable reason, when the chat could not be opened."""
    if not is_youtube(url):
        return read_chat_helper(url, add, stop, log, on_open)
    try:
        return read_chat_ytdlp(url, add, stop, log, on_open, work, extra)
    except ChatUnavailable as first:
        try:
            return read_chat_helper(url, add, stop, log, on_open)
        except ChatUnavailable as second:
            if second.permanent:                                     # no helper installed: the first reason is the useful one
                raise first from second
            raise ChatUnavailable(f"{first} Then the chat helper also failed: {second}") from second


def _chat_feed(url: str, watcher: LiveWatcher, stop, log, work=None, extra=None) -> None:
    """Command-line use: read chat and hand every message to the watcher. When the chat ends the stream is over, so stop."""
    try:
        read_chat(url, watcher.add, stop, log, work=work, extra=extra)
    except ChatUnavailable as e:
        log(f"! {e}" + ("   Then run this again." if e.permanent else ""))
    except Exception as e:  # noqa: BLE001 - the chat connection ending is normal when a stream ends
        log(f"(chat connection ended: {str(e)[:150]})")
    finally:
        stop.set()


def _ytdlp_extra() -> dict:
    """The app's YouTube helper settings (the JavaScript runtime YouTube needs now), when they are available."""
    try:
        from .gui.ytauth import js_runtimes
        return {"js_runtimes": js_runtimes()}
    except Exception:  # noqa: BLE001
        return {}


def run_live(url: str, out_dir: Path, *, quality: int = 720, check: float = 15.0, max_clips: int = 0, log=print, **kw) -> list[dict]:
    """Record a live stream and clip chat-spike moments as they happen. Stops when the stream ends or you press Ctrl+C."""
    import threading
    import time
    out_dir = Path(out_dir)
    work = out_dir / "_live"
    watcher = LiveWatcher(out_dir, max_clips=max_clips, log=log, **kw)
    stop = threading.Event()
    rec = start_recording(url, work, quality, log, extra=_ytdlp_extra())
    started = time.time()
    video = None
    while time.time() - started < 180 and video is None and rec.poll() is None:
        found = sorted(work.glob("stream.*"))
        video = str(found[0]) if found and found[0].stat().st_size > 200_000 else None
        time.sleep(2)
    if video is None:
        err = (rec.stderr.read() if rec.poll() is not None and rec.stderr else "")[-300:]
        raise SystemExit("Could not start recording the stream" + (f": {err}" if err else ". Is it live right now, and is the link right?"))
    watcher.video = video

    def rec_len() -> float:
        try:
            return probe_duration(video)
        except Exception:  # noqa: BLE001
            return max(0.0, time.time() - started - 5)
    watcher.rec_duration = rec_len
    threading.Thread(target=_chat_feed, args=(url, watcher, stop, log, work / "chat", _ytdlp_extra()), daemon=True).start()
    log(f"Watching. First clips can appear after {int(watcher.warmup // 60)} minutes of chat. Press Ctrl+C to stop.")
    try:
        while not stop.is_set() and rec.poll() is None:
            time.sleep(check)
            watcher.step(time.time())
    except KeyboardInterrupt:
        log("Stopping ...")
    stop.set()
    if rec.poll() is None:
        rec.terminate()
    watcher.step(time.time(), final=True)
    watcher.write()
    log(f"Done: {len(watcher.moments)} moment(s) in {out_dir}")
    return watcher.moments


# ------------------------------------------------------------------------------------------------ the command

def run(video: str, chat_path: str, out_dir: Path, *, top: int = 10, lead: float = 15.0, tail: float = 10.0, bin_s: float = 5.0,
        min_gap: float = 60.0, min_score: float = 3.0, shorts: bool = False, dry_run: bool = False, duration: float = 0.0,
        log=print) -> list[dict]:
    out_dir = Path(out_dir)
    chat = load_chat(chat_path)
    if not chat:
        raise SystemExit("No chat messages could be read from that file. See --help for the formats that work.")
    dur = duration or (probe_duration(video) if video else max(t for t, _ in chat) + 60)
    log(f"Chat: {len(chat)} messages over {hms(dur)}")
    spikes = find_spikes(chat, dur, bin_s=bin_s, min_gap_s=min_gap, min_score=min_score)
    moments = plan_clips(spikes[:top], dur, lead=lead, tail=tail)
    if not moments:
        log("No clear chat spikes were found. Try a lower --min-score (for example 2).")
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    if not dry_run:
        if shorts:
            from .highlights import Clip
            from .media import probe
            from .pipeline import render_clips
            info = probe(str(video))
            clips = [Clip(m["start"], m["end"], round(m["score"], 1), title=f"Chat moment at {hms(m['time'])}") for m in moments]
            res = render_clips(str(video), info, [], clips, str(out_dir), reframe="action", caption_style="none", hook=False,
                               ending="both", end_text="More on the channel", log=log)
            for r in res:
                moments[r["index"]]["file"] = r["file"]
        else:
            for m in moments:
                name = f"clip_{m['rank']:02d}_at_{hms(m['time']).replace(':', 'h', 1).replace(':', 'm')}s_{m['ratio']:.0f}x.mp4"
                log(f"Cutting #{m['rank']} ({hms(m['start'])} to {hms(m['end'])}) ...")
                cut_clip(video, m["start"], m["end"], out_dir / name)
                m["file"] = name
    write_reports(out_dir, moments)
    log(f"Done: {len(moments)} moment(s) in {out_dir}" + ("" if not dry_run else " (dry run: nothing was cut)"))
    return moments


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Find the moments a stream's chat went wild and clip them. You never have to watch the stream.")
    ap.add_argument("source", help="the stream video file, or a link to the stream VOD (it downloads the video and the chat); with --live, the link of a stream that is live right now")
    ap.add_argument("--chat", help="the chat log file (not needed with a link). Formats: chat-downloader JSON, TwitchDownloader JSON, yt-dlp live_chat.json, or text lines like '1:23:45 message'")
    ap.add_argument("-o", "--out", default="clips", help="output folder (default: clips)")
    ap.add_argument("--top", type=int, default=10, help="how many moments to clip (default 10)")
    ap.add_argument("--lead", type=float, default=15.0, help="seconds BEFORE the spike began to rise (default 15)")
    ap.add_argument("--tail", type=float, default=10.0, help="seconds after the peak (default 10)")
    ap.add_argument("--bin", type=float, default=5.0, help="chat counting slot in seconds (default 5)")
    ap.add_argument("--min-gap", type=float, default=60.0, help="moments closer than this many seconds are merged (default 60)")
    ap.add_argument("--min-score", type=float, default=None, help="how far above normal chat speed counts as a spike (default 3, or 4 with --live; lower finds more)")
    ap.add_argument("--shorts", action="store_true", help="make vertical 9:16 Shorts (follow the action, end card) instead of plain cuts")
    ap.add_argument("--dry-run", action="store_true", help="only list the moments, cut nothing")
    ap.add_argument("--live", action="store_true", help="the stream is live right now: record it and clip each chat spike as it happens (stop with Ctrl+C)")
    ap.add_argument("--warmup", type=float, default=300.0, help="live: seconds of chat to learn the normal speed before clipping (default 300)")
    ap.add_argument("--latency", type=float, default=15.0, help="live: seconds the recording runs behind the live chat (default 15; raise it if clips start too early)")
    ap.add_argument("--quality", type=int, default=720, help="live: the recording height, to save disk space (default 720)")
    ap.add_argument("--max-clips", type=int, default=0, help="live: stop clipping after this many clips (default: no limit)")
    a = ap.parse_args(argv)

    out = Path(a.out)
    source, chat = a.source, a.chat
    if a.live:
        if not re.match(r"https?://", source):
            raise SystemExit("For --live, give the link of the live stream.")
        run_live(source, out, quality=a.quality, max_clips=a.max_clips, bin_s=a.bin, lead=a.lead, tail=a.tail, min_gap=a.min_gap,
                 min_score=a.min_score if a.min_score is not None else 4.0, warmup=a.warmup, latency=a.latency)
        return 0
    if re.match(r"https?://", source):
        from .cli import _download
        work = out / "_source"
        if not chat:
            chat = str(fetch_chat(source, work))
        print("Downloading the stream video (a long stream is a big download) ...", flush=True)
        source = _download(source, work)
    if not chat:
        raise SystemExit("Give the chat log with --chat FILE (or use a link so it can download it).")
    if not Path(chat).is_file():
        raise SystemExit(f"Chat file not found: {chat}")
    if not a.dry_run and not Path(source).is_file():
        raise SystemExit(f"Video file not found: {source}")
    run(source, chat, out, top=a.top, lead=a.lead, tail=a.tail, bin_s=a.bin, min_gap=a.min_gap,
        min_score=a.min_score if a.min_score is not None else 3.0, shorts=a.shorts, dry_run=a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
