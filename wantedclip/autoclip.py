"""Auto-clipper: clip a list of videos with no clicking, using the same engine as the app.

Put video links (one per line) in  autoclip/links.txt  and/or video files in  autoclip/inbox/ .
For each video it finds clips, keeps the best few, gives each clip a DIFFERENT format (recipes A, B, C, D) so results can be
compared, exports them (into your export folder / today's Day folder if you set those in Settings), writes the AI title and
description and post notes.txt, then moves the video to the "done" list. Close the app window while it runs."""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".flv", ".wmv", ".mpg", ".mpeg"}

# Each clip of a video gets the next recipe, so the four clips of one video differ (A to D).
RECIPES = [
    ("A", {"reframe": "action", "zoom": "dynamic", "grade": "off", "caption_style": "pop"}),
    ("B", {"reframe": "letterbox", "zoom": "off", "grade": "off", "caption_style": "pop"}),
    ("C", {"reframe": "fit", "zoom": "off", "grade": "vivid", "caption_style": "pop"}),
    ("D", {"reframe": "center", "zoom": "off", "grade": "cinematic", "caption_style": "minimal"}),
    ("E", {"reframe": "squash", "zoom": "off", "grade": "vivid", "caption_style": "pop"}),     # only used with --keep 5 or more
    ("F", {"reframe": "action", "zoom": "subtle", "grade": "punchy", "caption_style": "green"}),
    ("G", {"reframe": "squash", "zoom": "dynamic", "grade": "off", "caption_style": "minimal"}),
    ("H", {"reframe": "fit", "zoom": "subtle", "grade": "cinematic", "caption_style": "pop"}),
]
SETTLE_SECONDS = 120          # a video file in your Drive folder must be this old before it is used (it may still be uploading or syncing)
SKIP_PARTS = {"done"}         # folders inside the videos folder that hold what is finished


def _done_set(done_file) -> set[str]:
    """What done.txt already lists (each line is "2026-11-16 17:30  <link or file>")."""
    out: set[str] = set()
    try:
        for line in Path(done_file).read_text(encoding="utf-8").splitlines():
            out.add(re.sub(r"^\d{4}-\d\d-\d\d \d\d:\d\d\s+", "", line).strip())
    except OSError:
        pass
    return out


MAX_TRIES = 2                 # a video that produced no clips this many times is left alone (it is listed in failed.txt)


def _failed_counts(done_file) -> dict[str, int]:
    out: dict[str, int] = {}
    try:
        for line in (Path(done_file).parent / "failed.txt").read_text(encoding="utf-8").splitlines():
            name = re.sub(r"^\d{4}-\d\d-\d\d \d\d:\d\d\s+", "", line).split("  | ")[0].strip()
            out[name] = out.get(name, 0) + 1
    except OSError:
        pass
    return out


def mark_failed(source: str, done_file, why: str = "") -> None:
    p = Path(done_file).parent / "failed.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M')}  {source}  | {why[:150]}\n")


def videos_in(folder, settle: float = SETTLE_SECONDS, now: float | None = None) -> list[Path]:
    """Video files in a folder and the folders inside it (not the "done" ones), oldest first. A file that changed in the last
    `settle` seconds is left for the next run: a Google Drive file may still be syncing."""
    now = time.time() if now is None else now
    folder = Path(folder)
    out: list[tuple[float, Path]] = []
    try:
        for f in folder.rglob("*"):
            if f.suffix.lower() not in VIDEO_EXTS or any(part.lower() in SKIP_PARTS for part in f.relative_to(folder).parts[:-1]):
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            if f.is_file() and st.st_size > 0 and now - st.st_mtime >= settle:
                out.append((st.st_mtime, f))
    except OSError:
        return []
    return [f for _, f in sorted(out)]


def read_sources(links_file: Path, inbox: Path, folder=None, done_file=None, settle: float = SETTLE_SECONDS) -> list[str]:
    """Links from the text file (blank lines and lines starting with # are ignored), then video files in the inbox (oldest first),
    then the videos in `folder` (your Google Drive folder, say) that are not already in done.txt."""
    out: list[str] = []
    try:
        for line in Path(links_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and re.match(r"https?://", line):
                out.append(line)
    except OSError:
        pass
    inbox = Path(inbox)
    if inbox.is_dir():
        files = [f for f in inbox.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXTS]
        out += [str(f) for f in sorted(files, key=lambda f: f.stat().st_mtime)]
    if folder:
        already = _done_set(done_file) if done_file else set()
        failed = _failed_counts(done_file) if done_file else {}
        out += [str(f) for f in videos_in(folder, settle) if str(f) not in already and failed.get(str(f), 0) < MAX_TRIES]
    return out


def mark_done(source: str, links_file: Path, inbox: Path, done_file: Path, folder=None) -> None:
    """Take a finished source off the list: a link is moved to done.txt, a video file into a "done" folder next to it (in the
    videos folder, or in the inbox). It is also written to done.txt, so a file that cannot be moved is still not clipped twice."""
    done_file = Path(done_file)
    done_file.parent.mkdir(parents=True, exist_ok=True)
    with open(done_file, "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M')}  {source}\n")
    if re.match(r"https?://", source):
        try:
            lines = Path(links_file).read_text(encoding="utf-8").splitlines()
            Path(links_file).write_text("\n".join(ln for ln in lines if ln.strip() != source) + "\n", encoding="utf-8")
        except OSError:
            pass
    else:
        f = Path(source)
        base = Path(folder) if folder and Path(folder).resolve() in f.resolve().parents else Path(inbox)
        dest = base / "done"
        try:
            dest.mkdir(parents=True, exist_ok=True)
            target = dest / f.name
            if target.exists():
                target = dest / f"{f.stem}-{time.strftime('%Y%m%d-%H%M%S')}{f.suffix}"
            f.rename(target)
        except OSError:
            pass


def _wait(store, pid: str, done, timeout: float, tick: float = 2.0):
    end = time.time() + timeout
    while time.time() < end:
        p = store.get(pid)
        if p is None or done(p):
            return p
        time.sleep(tick)
    return store.get(pid)


def process_source(store, manager, source: str, *, keep: int = 4, find: int = 8, recipes=RECIPES,
                   timeout: float = 4 * 3600, tick: float = 2.0, log=print) -> dict:
    """Clip one video. Returns {"project": id, "clips": [{"index", "recipe", "file"}], "error": ""}."""
    from .gui.server import clean_options, export_from

    s = clean_options({"n": find}, store.settings())
    export = export_from(s)
    is_link = bool(re.match(r"https?://", source))
    title = "Video from link" if is_link else Path(source).stem
    p = store.create(title=title[:120], source=None if is_link else str(Path(source).resolve()),
                     url=source if is_link else None, settings=s, export=export)
    pid = p["id"]
    log(f"Finding clips in {source} ...")
    manager.submit_analyze(pid)
    p = _wait(store, pid, lambda q: q["status"] in ("ready", "error", "cancelled"), timeout, tick)
    if not p or p["status"] != "ready" or not p.get("clips"):
        err = (p or {}).get("error") or "no clips were found"
        log(f"  ! {source}: {err}")
        return {"project": pid, "clips": [], "error": err}
    order = sorted(range(len(p["clips"])), key=lambda i: -float(p["clips"][i].get("score", 0)))[:keep]
    made = []
    for k, idx in enumerate(order):
        name, recipe = recipes[k % len(recipes)]
        log(f"  clip {k + 1}/{len(order)}: recipe {name} ({recipe['reframe']}, zoom {recipe['zoom']}, look {recipe['grade']})")

        def apply(q, idx=idx, recipe=recipe):
            q["export"].update({key: recipe[key] for key in ("zoom", "grade", "caption_style")})
            q["clips"][idx]["reframe"] = recipe["reframe"]
        store.update(pid, apply)
        manager.submit_render(pid, [idx])
        q = _wait(store, pid, lambda r, idx=idx: r["clips"][idx].get("render") in ("done", "error"), timeout, tick)
        c = (q or {}).get("clips", [{}] * (idx + 1))[idx]
        if c.get("render") == "done":
            made.append({"index": idx, "recipe": name, "file": c.get("file", "")})
        else:
            log(f"  ! clip {k + 1} failed: {c.get('error') or 'unknown error'}")
    manager.write_notes(pid, generate=True, log=log)
    log(f"Done: {len(made)} clip(s) from {source}")
    return {"project": pid, "clips": made, "error": ""}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Clip the videos in autoclip/links.txt, autoclip/inbox and your videos folder with no clicking.")
    ap.add_argument("--dir", default="autoclip", help="the folder holding links.txt and inbox (default: autoclip)")
    ap.add_argument("--folder", default=None, help="a folder of videos to clip, for example your Google Drive folder (default: the one chosen in Settings)")
    ap.add_argument("--keep", type=int, default=None, help="clips to keep per video (default: the number chosen in Settings, 8)")
    ap.add_argument("--find", type=int, default=None, help="clips to look for per video before choosing (default: twice as many as are kept)")
    ap.add_argument("--max-videos", type=int, default=5, help="videos per run (default 5)")
    ap.add_argument("--hours", type=float, default=3.0, help="do not start a new video after this many hours (default 3)")
    a = ap.parse_args(argv)

    from .gui import jobs
    from .gui.store import Store

    store = Store()
    settings = store.settings()
    keep = max(1, min(12, a.keep if a.keep else int(settings.get("autoclip_keep") or 8)))
    find = max(keep, min(20, a.find if a.find else keep * 2))
    videos = (a.folder or settings.get("autoclip_folder") or "").strip().strip('"')

    folder = Path(a.dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "inbox").mkdir(exist_ok=True)
    links, inbox, done = folder / "links.txt", folder / "inbox", folder / "done.txt"
    if not links.exists():
        links.write_text("# One video link per line. Lines starting with # are ignored.\n", encoding="utf-8")
    logfile = folder / "last-run.txt"
    lines: list[str] = []

    def log(text: str) -> None:
        stamp = f"{time.strftime('%H:%M:%S')}  {text}"
        print(stamp, flush=True)
        lines.append(stamp)
        logfile.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if videos and not Path(videos).is_dir():
        log(f"The videos folder was not found: {videos}  (If it is in Google Drive, make sure Google Drive for desktop is running.)")
        videos = ""
    sources = read_sources(links, inbox, videos or None, done)
    if not sources:
        where = f", or put videos in {videos}" if videos else ""
        log(f"Nothing to do: put video links in autoclip\\links.txt or video files in autoclip\\inbox{where}")
        return 0
    log(f"{len(sources)} video(s) waiting; clipping up to {a.max_videos} now, {keep} clips from each.")
    manager = jobs.Manager(store)
    start, total = time.time(), 0
    for source in sources[:a.max_videos]:
        if time.time() - start > a.hours * 3600:
            log("Time limit reached: the rest waits for the next run.")
            break
        result = process_source(store, manager, source, keep=keep, find=find, log=log)
        if result["clips"]:
            total += len(result["clips"])
            mark_done(source, links, inbox, done, videos or None)
        elif not re.match(r"https?://", source):
            mark_failed(source, done, result["error"])
    log(f"Finished: {total} clip(s). Check your export folder and the project list in the app.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
