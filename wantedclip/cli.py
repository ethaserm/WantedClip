"""Command line: python -m wantedclip VIDEO_OR_URL"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from . import __version__
from .captions import STYLES


def _size(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{3,4})[x:](\d{3,4})", text.strip().lower())
    if not m:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, e.g. 1080x1920")
    w, h = int(m.group(1)), int(m.group(2))
    return w - w % 2, h - h % 2


def _download(url: str, dest: Path) -> str:
    try:
        import yt_dlp
    except ImportError:
        raise SystemExit("To use a URL, install yt-dlp:  pip install yt-dlp")
    dest.mkdir(parents=True, exist_ok=True)
    opts = {"format": "bv*[height<=1080]+ba/b[height<=1080]/b", "merge_output_format": "mp4",
            "outtmpl": str(dest / "%(title).80s [%(id)s].%(ext)s"), "noplaylist": True,
            "restrictfilenames": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return str(Path(ydl.prepare_filename(info)).with_suffix(".mp4"))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="wantedclip",
        description="Turn a long video into short vertical clips with captions. Free and local.")
    p.add_argument("video", help="video file, or a URL (needs yt-dlp)")
    p.add_argument("-o", "--out", help="output folder (default: output/<video name>)")
    p.add_argument("-n", "--num", type=int, default=5, help="how many clips (default 5)")
    p.add_argument("--min", dest="min_s", type=float, default=20, help="shortest clip, seconds (20)")
    p.add_argument("--max", dest="max_s", type=float, default=60, help="longest clip, seconds (60)")
    p.add_argument("--find", default="", help='what to look for, e.g. "funny moments" (needs an LLM)')
    p.add_argument("--whisper-model", default="small",
                   help="tiny/base/small/medium/large-v3 (default small; bigger = slower, more accurate)")
    p.add_argument("--language", help="spoken language code, e.g. en (default: auto-detect)")
    p.add_argument("--vocab", default="", help="names and words to expect, so they are spelled right, e.g. 'Lucia, Jason, Vice City'")
    p.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"],
                   help="Whisper device (auto tries the GPU, then falls back to CPU)")
    p.add_argument("--llm", default="ollama",
                   choices=["ollama", "groq", "cerebras", "openrouter", "openai", "none"],
                   help="who picks the highlights (default ollama = free & local; none = heuristics)")
    p.add_argument("--llm-model", help="model name (ollama: auto-picks an installed one)")
    p.add_argument("--llm-base-url", help="API base URL (for --llm openai, or a remote Ollama)")
    p.add_argument("--llm-api-key", help="API key (or set GROQ_API_KEY etc.)")
    p.add_argument("--reframe", default="auto", choices=["auto", "face", "action", "player", "center", "fit", "letterbox", "squash", "facecam", "facecam_up"],
                   help="auto = follow the speaker's face, or blurred 'fit' layout if no face")
    p.add_argument("--size", type=_size, default=(1080, 1920), help="output size (default 1080x1920)")
    p.add_argument("--caption-style", default="pop", choices=[*STYLES, "none"])
    p.add_argument("--font", default="Arial", help="caption font (must be installed; try 'Impact')")
    p.add_argument("--tighten", default="off", choices=["off", "natural", "tight"],
                   help="cut ums and long pauses out of each clip (natural = gentle, tight = more)")
    p.add_argument("--pick", default="auto", choices=["auto", "text", "action"],
                   help="how moments are chosen: text = by what is said, action = by fast cuts and loud sound, "
                        "auto = action when the video has little talking (trailers, gameplay)")
    p.add_argument("--backdrop", default="black", choices=["black", "blur"],
                   help="behind the picture in the whole-screen layout (--reframe letterbox, --both-layouts): black or blurred")
    p.add_argument("--both-layouts", action="store_true",
                   help="also make a whole-screen-on-black copy of every clip in a 'whole-screen' folder, to pick from")
    p.add_argument("--zoom", default="off", choices=["off", "subtle", "dynamic"],
                   help="subtle = slow push-in, dynamic = punch in on alternate sentences")
    p.add_argument("--grade", default="off", choices=["off", "vivid", "punchy", "cinematic", "warm", "cool", "vintage", "bw"],
                   help="a colour look for the clips")
    p.add_argument("--sound", default="keep", choices=["keep", "low", "off"],
                   help="the video's own sound: keep it, turn it down, or remove it (use with --music for your own music only)")
    p.add_argument("--ending", default="off", choices=["off", "card", "loop", "both"],
                   help="how each clip ends: an end card with text, a blend back into the first frame (loops), or both")
    p.add_argument("--title-text", default="", help="words shown at the top for the whole clip instead of the hook line (e.g. the video's name)")
    p.add_argument("--end-text", default="", help="(no longer used: the end card was removed)")
    p.add_argument("--fade", default="off", choices=["off", "on"], help="fade each clip in from black and out at the end")
    p.add_argument("--normalize", action="store_true", help="even out each clip's volume (about -14 LUFS)")
    p.add_argument("--music", help="background music file, played quietly under the speech")
    p.add_argument("--music-volume", type=int, default=20, help="music level in percent (default 20)")
    p.add_argument("--no-hook", action="store_true", help="don't show the hook title at the start")
    p.add_argument("--dry-run", action="store_true", help="only transcribe + pick clips, don't render")
    p.add_argument("--redo", action="store_true", help="ignore cached transcript/highlights")
    p.add_argument("--version", action="version", version=f"wantedclip {__version__}")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    video = args.video
    if re.match(r"https?://", video):
        video = _download(video, Path("downloads"))
    elif not Path(video).is_file():
        sys.exit(f"File not found: {video}")
    if args.music and not Path(args.music).is_file():
        sys.exit(f"Music file not found: {args.music}")
    out_dir = args.out or str(Path("output") / re.sub(r"[^\w.-]+", "_", Path(video).stem))

    from .pipeline import process
    process(
        video, out_dir, n=args.num, min_s=args.min_s, max_s=args.max_s, find=args.find,
        whisper_model=args.whisper_model, language=args.language, device=args.device,
        llm_provider=args.llm, llm_model=args.llm_model, llm_base_url=args.llm_base_url,
        llm_api_key=args.llm_api_key, reframe=args.reframe, size=args.size,
        caption_style=args.caption_style, font=args.font, hook=not args.no_hook,
        dry_run=args.dry_run, redo=args.redo, tighten=args.tighten,
        normalize=args.normalize, music=args.music, music_volume=args.music_volume, zoom=args.zoom, both_layouts=args.both_layouts, pick=args.pick, backdrop=args.backdrop, grade=args.grade, fade=args.fade, vocabulary=args.vocab, ending=args.ending, end_text=args.end_text, title_text=args.title_text, sound=args.sound,
    )
