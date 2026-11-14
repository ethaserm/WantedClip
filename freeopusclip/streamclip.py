"""Stream clipper: find the moments a stream's CHAT went wild, and cut a clip from just before each one.

You do not have to watch the stream. The chat is the signal:
  1. count chat messages in short time slots (5 s),
  2. compare each slot with the stream's own normal chat speed around it (a rolling median, so a busy stream is judged
     against itself),
  3. a slot that is far above normal is a spike; rank the spikes, strongest first,
  4. chat reacts AFTER something happens, so each clip starts a little before the spike began to rise.

One command:  python -m freeopusclip.streamclip STREAM_VIDEO --chat CHAT_FILE      (or a link: it downloads both)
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

def _rolling(values: np.ndarray, window: int):
    """Rolling median and median-absolute-deviation around every point (edges repeat the end values)."""
    half = max(1, window // 2)
    padded = np.pad(values, half, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    med = np.median(win, axis=1)
    mad = np.median(np.abs(win - med[:, None]), axis=1)
    return med, mad


def find_spikes(chat: list[tuple[float, str]], duration: float, *, bin_s: float = 5.0, baseline_s: float = 300.0,
                min_score: float = 3.0, min_messages: int = 6, min_gap_s: float = 60.0, hype_boost: float = 0.3) -> list[dict]:
    """The chat spikes, strongest first. Each: time (peak), rise (when it began to climb), score, ratio (times normal speed),
    msgs_per_s, baseline_per_s, hype (share of hype words), n_messages."""
    if duration <= 0 or not chat:
        return []
    n = int(math.ceil(duration / bin_s)) + 1
    counts = np.zeros(n)
    for t, _ in chat:
        i = int(t // bin_s)
        if 0 <= i < n:
            counts[i] += 1
    sm = np.convolve(counts, np.ones(3) / 3, mode="same")
    base, mad = _rolling(sm, max(5, int(baseline_s / bin_s)))
    spread = np.maximum(1.4826 * mad, np.sqrt(np.maximum(base, 0.5)))
    score = (sm - base) / spread
    gap_bins = max(1, int(min_gap_s / bin_s))
    cand = [i for i in range(n) if score[i] >= min_score and counts[max(0, i - 1):i + 2].sum() >= min_messages
            and sm[i] >= sm[max(0, i - 2):i + 3].max()]
    cand.sort(key=lambda i: -score[i])
    chosen: list[int] = []
    for i in cand:
        if all(abs(i - j) > gap_bins for j in chosen):
            chosen.append(i)
    spikes = []
    for i in chosen:
        thr = base[i] + 0.25 * (sm[i] - base[i])
        j = i
        while j > 0 and sm[j - 1] > thr:
            j -= 1
        rise_t, peak_t = j * bin_s, (i + 0.5) * bin_s
        window = [m for t, m in chat if rise_t <= t <= peak_t + 10 and m]
        hype = (sum(1 for m in window if HYPE.search(m)) / len(window)) if window else 0.0
        spikes.append({"time": peak_t, "rise": rise_t, "score": float(score[i]) * (1 + hype_boost * hype),
                       "ratio": float(sm[i] / max(base[i], 0.1)), "msgs_per_s": float(sm[i] / bin_s),
                       "baseline_per_s": float(base[i] / bin_s), "hype": hype, "n_messages": int(counts[max(0, j):i + 2].sum())})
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
    ap.add_argument("source", help="the stream video file, or a link to the stream VOD (it downloads the video and the chat)")
    ap.add_argument("--chat", help="the chat log file (not needed with a link). Formats: chat-downloader JSON, TwitchDownloader JSON, yt-dlp live_chat.json, or text lines like '1:23:45 message'")
    ap.add_argument("-o", "--out", default="clips", help="output folder (default: clips)")
    ap.add_argument("--top", type=int, default=10, help="how many moments to clip (default 10)")
    ap.add_argument("--lead", type=float, default=15.0, help="seconds BEFORE the spike began to rise (default 15)")
    ap.add_argument("--tail", type=float, default=10.0, help="seconds after the peak (default 10)")
    ap.add_argument("--bin", type=float, default=5.0, help="chat counting slot in seconds (default 5)")
    ap.add_argument("--min-gap", type=float, default=60.0, help="moments closer than this many seconds are merged (default 60)")
    ap.add_argument("--min-score", type=float, default=3.0, help="how far above normal chat speed counts as a spike (default 3; lower finds more)")
    ap.add_argument("--shorts", action="store_true", help="make vertical 9:16 Shorts (follow the action, end card) instead of plain cuts")
    ap.add_argument("--dry-run", action="store_true", help="only list the moments, cut nothing")
    a = ap.parse_args(argv)

    out = Path(a.out)
    source, chat = a.source, a.chat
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
    run(source, chat, out, top=a.top, lead=a.lead, tail=a.tail, bin_s=a.bin, min_gap=a.min_gap, min_score=a.min_score,
        shorts=a.shorts, dry_run=a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
