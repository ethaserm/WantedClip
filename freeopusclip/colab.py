"""Helpers for the Google Colab notebook, kept here (not in the notebook) so they can be tested."""
from __future__ import annotations

import html
import re
import shutil
import zipfile
from pathlib import Path

from . import pipeline
from .highlights import fmt_ts
from .presets import LENGTHS, RESOLUTIONS

LENGTH_CHOICES = {"Under 30 seconds": "short", "Up to 60 seconds": "medium",
                  "60 to 90 seconds": "long", "Up to 3 minutes": "extra"}


def parse_clock(value) -> float:
    """83.5, '83.5', '1:23', '1:23.5' or '1:02:03' -> seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    parts = str(value).strip().split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise SystemExit(f"'{value}' isn't a time. Use something like 1:23 or 83.5")
    if not 1 <= len(nums) <= 3 or any(n < 0 for n in nums):
        raise SystemExit(f"'{value}' isn't a time. Use something like 1:23 or 83.5")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def get_video(how: str, link: str = "", drive_path: str = "", dest: str = "/content/videos") -> str:
    """Get the video into Colab: upload a file, download a link, or use a file in Google Drive."""
    Path(dest).mkdir(parents=True, exist_ok=True)

    if how.lower().startswith("paste"):
        if not link.strip():
            raise SystemExit("Paste a video link in the box first.")
        from .cli import _download
        try:
            return _download(link.strip(), Path(dest))
        except Exception as e:  # noqa: BLE001
            raise SystemExit(
                f"Couldn't download that link ({type(e).__name__}). Sites like YouTube often block Colab. "
                "Download the video on your computer and use 'Upload a file' instead.") from e

    if how.lower().startswith("google drive"):
        from google.colab import drive
        drive.mount("/content/drive")
        path = Path("/content/drive/MyDrive") / drive_path.strip().lstrip("/")
        if not path.is_file():
            raise SystemExit(f"Couldn't find that file in your Google Drive: {path}")
        return str(path)

    from google.colab import files
    uploaded = files.upload()  # shows a "Choose files" button; saves into the current folder
    if not uploaded:
        raise SystemExit("No file was uploaded. Run this cell again and choose a video.")
    name = next(iter(uploaded))
    target = Path(dest) / Path(name).name
    shutil.move(name, target)
    return str(target)


class Session:
    """One video's clips: find them, export them, tweak them, download them."""

    def __init__(self, video, out_dir, info, words, clips, opts, log=print):
        self.video, self.out_dir, self.info = video, str(out_dir), info
        self.words, self.clips, self.opts, self.log = words, clips, opts, log
        self.files: dict[int, str] = {}
        self.detector = pipeline.get_detector(opts["reframe"], log)

    def export(self, indexes=None) -> None:
        o = self.opts
        done = pipeline.render_clips(
            self.video, self.info, self.words, self.clips, self.out_dir, indexes,
            reframe=o["reframe"], size=RESOLUTIONS[o["res"]], caption_style=o["caption_style"],
            hook=o["hook"], detector=self.detector, log=self.log)
        for r in done:
            self.files[r["index"]] = r["file"]

    def trim(self, number: int, start, end) -> None:
        """Change clip #number's start/end (seconds or m:ss) and export it again."""
        if not 1 <= number <= len(self.clips):
            raise SystemExit(f"There is no clip #{number}. Choose 1 to {len(self.clips)}.")
        s, e = parse_clock(start), parse_clock(end)
        if self.info.duration:
            e = min(e, self.info.duration)
        if e - s < 3:
            raise SystemExit("A clip needs to be at least 3 seconds long.")
        if e - s > 300:
            raise SystemExit("Clips can be at most 5 minutes long.")
        clip = self.clips[number - 1]
        clip.start, clip.end = s, e
        self.export([number - 1])

    def path(self, index: int) -> Path:
        return Path(self.out_dir) / self.files[index]

    def show(self, only: list[int] | None = None, embed: bool = True) -> None:
        from IPython.display import HTML, Video, display

        for i, clip in enumerate(self.clips):
            if (only is not None and i not in only) or i not in self.files:
                continue
            title = html.escape(clip.title or f"Clip {i + 1}")
            why = html.escape(clip.reason or "")
            display(HTML(
                f"<div style='margin-top:18px'><b style='font-size:16px'>#{i + 1} &nbsp;{title}</b><br>"
                f"<span style='color:#888'>score {clip.score:.0f} &middot; {fmt_ts(clip.start)}&ndash;{fmt_ts(clip.end)}"
                f" &middot; {clip.duration:.0f}s</span><br><span style='color:#888'>{why}</span></div>"))
            p = self.path(i)
            if embed and p.stat().st_size < 40_000_000:
                display(Video(str(p), embed=True, width=300, html_attributes="controls"))
            else:
                print(f"  (saved as {p.name}; use the download cell below)")

    def zip(self) -> str:
        target = Path(self.out_dir).parent / "FreeOpusClip_clips.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as z:
            for i in sorted(self.files):
                z.write(self.path(i), self.files[i])
        return str(target)

    def download(self) -> None:
        from google.colab import files
        files.download(self.zip())


def analyze(video: str, out_dir: str = "/content/output", *, clips: int = 5, length: str = "medium",
            find: str = "", whisper: str = "small", language: str = "", ai: str = "Basic (no AI)",
            groq_key: str = "", caption_style: str = "pop", reframe: str = "auto", hook: bool = True,
            res: str = "720", use_gpu: bool = True, log=print) -> Session:
    """Transcribe the video and pick the best clips. Call .export() on the result to render them."""
    length = LENGTH_CHOICES.get(length, length)
    if length not in LENGTHS:
        raise SystemExit(f"Unknown clip length '{length}'.")
    min_s, max_s = LENGTHS[length]
    provider, key = "none", None
    if ai.lower().startswith("groq"):
        if not groq_key.strip():
            raise SystemExit("Paste your free Groq key in the box, or choose 'Basic (no AI)'.")
        provider, key = "groq", groq_key.strip()
    info, words, picked = pipeline.analyze(
        video, out_dir, n=int(clips), min_s=min_s, max_s=max_s, find=find.strip(),
        whisper_model=whisper, language=re.sub(r"[^a-zA-Z-]", "", language) or None,
        device="auto" if use_gpu else "cpu",
        llm_provider=provider, llm_api_key=key, log=log)
    opts = {"reframe": reframe, "caption_style": caption_style, "hook": bool(hook), "res": res}
    return Session(video, out_dir, info, words, picked, opts, log)
