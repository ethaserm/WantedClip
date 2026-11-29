"""The whole job: transcribe -> find highlights -> reframe + caption + cut.

`analyze()` and `render_clips()` are the two halves (the GUI calls them separately);
`process()` runs both, which is what the command line does.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .highlights import Clip, build_units, fmt_ts, find_highlights
from .llm import LLMError, make_llm
from .media import ffmpeg_has_filter, probe, require_ffmpeg
from .render import RenderOptions, render_clip
from .presets import NEEDS_FACES
from .transcribe import speech_hints, transcribe


class Cancelled(Exception):
    """Raise from a progress callback to stop the current job."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "clip"


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _emit(progress, stage: str, frac: float, msg: str = "") -> None:
    if progress:
        progress(stage, max(0.0, min(1.0, frac)), msg)


def analyze(video: str, out_dir: str, *, n: int = 5, min_s: float = 20, max_s: float = 60,
            find: str = "", whisper_model: str = "small", language: str | None = None,
            device: str = "auto", llm_provider: str = "ollama", llm_model: str | None = None,
            llm_base_url: str | None = None, llm_api_key: str | None = None,
            redo: bool = False, pick: str = "auto", vocabulary: str = "", log=print, progress=None, translate: bool = False):
    """Transcribe the video and pick the best clips. Returns (video_info, words, clips).

    progress(stage, fraction, message) is called with stage 'transcribe' or 'highlights'.
    pick: 'text' (read the words), 'action' (fast cuts and loud sound), or 'auto' (action when the video has little talking).
    """
    require_ffmpeg()
    info = probe(video)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stat = Path(video).stat()
    source_key = {"size": stat.st_size, "mtime": int(stat.st_mtime)}
    typed = re.sub(r"\s+", " ", str(vocabulary or "")).strip()          # only the names YOU typed decide whether to listen again
    hints = speech_hints(vocabulary, Path(video).stem)       # names you typed + the video's name, so "Lucia" isn't heard as "you see her"
    log(f"Video: {Path(video).name}  {info.width}x{info.height}  {fmt_ts(info.duration)}")

    # 1. transcript (cached: it's the slow part)
    t_path = out / "transcript.json"
    cached = None if redo else _load_json(t_path)
    if cached and cached.get("source") == source_key and cached.get("model") == whisper_model \
            and cached.get("requested_language") == language and cached.get("vocabulary", "") == typed and bool(cached.get("translate")) == bool(translate):
        log("Using cached transcript.json")
        _emit(progress, "transcribe", 1.0, "Using the saved transcript")
        transcript = cached
    else:
        _emit(progress, "transcribe", 0.0, "Listening to the video (first run downloads the speech model)")
        transcript = transcribe(
            video, whisper_model, language, device, log, hints=hints,
            on_progress=lambda f: _emit(progress, "transcribe", f, "Turning speech into text"), **({"translate": True} if translate else {}))
        transcript.update(source=source_key, requested_language=language, vocabulary=typed, translate=bool(translate))
        t_path.write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    words = transcript["words"]
    if not words and pick == "text":
        raise SystemExit("No speech was found in this video, so there is nothing to clip.")

    # 2. highlights (cached so you can hand-edit highlights.json and re-run)
    llm = None
    try:
        llm = make_llm(llm_provider, llm_model, llm_base_url, llm_api_key)
        if llm is not None:
            llm.ensure_ready()
    except LLMError as e:
        log(f"! LLM unavailable: {e}\n  Using the built-in heuristic scorer instead.")
        llm = None
    use_action = resolve_pick(pick, words, info.duration or transcript.get("duration", 0))
    if use_action:
        log("Picking moments by fast cuts and loud sound (little of this video is talking).")
    params = {"n": n, "min_s": min_s, "max_s": max_s, "find": find, "picker": 2,      # picker 2: skips sponsor reads, favours energy
              "scorer": "action" if use_action else (llm.name if llm else "heuristic"), "whisper": whisper_model}
    h_path = out / "highlights.json"
    saved = None if redo else _load_json(h_path)
    if saved and saved.get("params") == params:
        log("Using existing highlights.json (edit it to change cuts; pass --redo to regenerate)")
        clips = [Clip.from_dict(c) for c in saved["clips"]]
        _emit(progress, "highlights", 1.0, "Using the saved clip list")
    else:
        log(f"Finding highlights ({params['scorer']})...")
        if use_action:
            from .action import find_action_clips
            clips = find_action_clips(video, info.duration or transcript.get("duration", 0), n, min_s, max_s, words, log=log,
                                      on_progress=lambda f: _emit(progress, "highlights", f, "Looking for the most exciting moments"))
        else:
            clips = None
        _emit(progress, "highlights", 0.0,
              "Asking the AI for the best moments" if llm else "Scoring the best moments")
        if clips is None:
            from .action import safe_loudness
            total_s = info.duration or transcript.get("duration", 0)
            clips = find_highlights(
                words, total_s, n, min_s, max_s, llm, find, loud=safe_loudness(video, total_s),
                log=log, on_progress=lambda f: _emit(progress, "highlights", f, "Asking the AI for the best moments"))
        h_path.write_text(json.dumps({"params": params, "clips": [c.to_dict() for c in clips]},
                                     indent=2, ensure_ascii=False), encoding="utf-8")
    if not clips:    # a short video (or one with little speech): offer the whole thing as one clip
        total = info.duration or transcript.get("duration", 0)
        start = max(0.0, words[0]["s"] - 0.3)
        end = min(total, words[-1]["e"] + 0.5) if total else words[-1]["e"] + 0.5
        if 3 <= end - start <= 300:
            from .titles import make_hook, make_title
            texts = [u["text"] for u in build_units(words)]
            clips = [Clip(start, end, 50.0, title=make_title(texts), hook=make_hook(texts), scorer="whole video",
                          reason="Short video, so the whole thing is offered as one clip.")]
            log("No standout moments found; offering the whole video as one clip.")
        else:
            raise SystemExit("Couldn't find any clip-worthy moments. Try a shorter minimum length or another AI option.")

    log("\nTop clips:")
    for i, c in enumerate(clips, 1):
        log(f"  {i}. [{fmt_ts(c.start)}-{fmt_ts(c.end)}] {c.duration:4.0f}s  score {c.score:>5.1f}  {c.title}")
    return info, words, clips


def resolve_pick(pick: str, words: list[dict], duration: float) -> bool:
    """True if moments should be picked by action (cuts and loudness) rather than by the words."""
    from .action import mostly_silent_of_speech
    if pick == "action":
        return True
    return pick == "auto" and mostly_silent_of_speech(words, duration)


def get_detector(reframe: str, log=print):
    """A face detector if the layout needs one, else None (falls back to the blurred layout)."""
    if reframe not in NEEDS_FACES:
        return None
    from .reframe import FaceDetector
    try:
        detector = FaceDetector(log=log)
        log(f"Face detector: {detector.kind}")
        return detector
    except (RuntimeError, AttributeError, ImportError, OSError) as e:      # whatever is wrong with the face finder: carry on without it
        log(f"! {e}\n  Falling back to the blurred 'fit' layout (no speaker tracking).")
        return None


def render_clips(video: str, info, words: list[dict], clips: list[Clip], out_dir: str,
                 indexes: list[int] | None = None, *, reframe: str = "auto",
                 size: tuple[int, int] = (1080, 1920), caption_style: str = "pop",
                 font: str = "Arial", hook: bool = True, detector=None, log=print,
                 progress=None, names: list[str] | None = None, design: dict | None = None,
                 tighten: str = "off", normalize: bool = False, music: str | None = None,
                 music_volume: int = 20, brand: dict | None = None, logo: str | None = None,
                 zoom: str = "off", backdrop: str = "black", grade: str = "off", fade: str = "off",
                 ending: str = "off", end_text: str = "", title_text: str = "", sound: str = "keep",
                 sfx: list | None = None, layout: dict | None = None, mark_text: str | None = None, mark_pos: str = "top-right", overlay: dict | None = None,
                 duck: str = "off", outro: dict | None = None) -> list[dict]:
    """Render the chosen clips (default: all). Returns [{"index", "file", "layout", "removed"}, ...].

    progress(stage, fraction, message) is called with stage 'render' (fraction over all chosen clips).
    names[i] is the file name stem for clips[i] (default clip_01, clip_02, ... by position).
    """
    out = Path(out_dir)
    work = out / ".work"
    work.mkdir(parents=True, exist_ok=True)
    chosen = list(range(len(clips))) if indexes is None else list(indexes)

    has_ass = ffmpeg_has_filter("ass")
    if not has_ass:
        log("! This ffmpeg has no 'ass' filter (libass), so captions are skipped.")
    opts = RenderOptions(size=size, reframe=reframe, caption_style=caption_style, font=font,
                         hook=hook, captions_available=has_ass, design=design, tighten=tighten,
                         normalize=normalize, music=music, music_volume=music_volume,
                         brand=brand, logo=logo, zoom=zoom, backdrop=backdrop, grade=grade, fade=fade,
                         ending=ending, end_text=end_text, title_text=title_text, sound=sound, sfx=sfx, layout=layout, mark_text=mark_text, mark_pos=mark_pos, overlay=overlay, duck=duck)
    if detector is None:
        detector = get_detector(reframe, log)

    results = []
    for k, i in enumerate(chosen):
        c = clips[i]
        name = names[i] if names else f"clip_{i + 1:02d}"
        for old in out.glob(f"{name}_*.mp4"):  # drop earlier versions of this clip
            try:
                old.unlink()
            except OSError:
                pass
        file = out / f"{name}_{_slug(c.title)}.mp4"
        if file.exists():  # couldn't delete it (still open in a player): use a fresh name
            file = out / f"{name}_{_slug(c.title)}_{int(time.time())}.mp4"
        log(f"\nRendering {file.name} ...")
        rendered = render_clip(
            video, info, c, words, file, work, opts, detector, name, log,
            on_progress=lambda f, k=k: _emit(progress, "render", (k + f) / len(chosen),
                                             f"Exporting clip {k + 1} of {len(chosen)}"))
        if outro:                                                           # the end card goes after the last word (see outro.py)
            from . import outro as outro_mod
            outro_mod.attach(file, outro, work, log)
        log(f"  done ({rendered.mode} layout)")
        results.append({"index": i, "file": file.name, "layout": rendered.mode, "removed": rendered.removed})
    return results


def process(video: str, out_dir: str, *, n: int = 5, min_s: float = 20, max_s: float = 60,
            find: str = "", whisper_model: str = "small", language: str | None = None,
            device: str = "auto", llm_provider: str = "ollama", llm_model: str | None = None,
            llm_base_url: str | None = None, llm_api_key: str | None = None,
            reframe: str = "auto", size: tuple[int, int] = (1080, 1920), caption_style: str = "pop",
            font: str = "Arial", hook: bool = True, dry_run: bool = False, redo: bool = False,
            tighten: str = "off", normalize: bool = False, music: str | None = None,
            music_volume: int = 20, zoom: str = "off", both_layouts: bool = False, pick: str = "auto", backdrop: str = "black",
            grade: str = "off", fade: str = "off", vocabulary: str = "", ending: str = "off", end_text: str = "", title_text: str = "", sound: str = "keep", log=print) -> list[dict]:
    info, words, clips = analyze(
        video, out_dir, n=n, min_s=min_s, max_s=max_s, find=find, whisper_model=whisper_model,
        language=language, device=device, llm_provider=llm_provider, llm_model=llm_model,
        llm_base_url=llm_base_url, llm_api_key=llm_api_key, redo=redo, pick=pick, vocabulary=vocabulary, log=log)
    out = Path(out_dir)
    if dry_run:
        log(f"\nDry run: wrote {out / 'highlights.json'}. Remove --dry-run to render.")
        return [c.to_dict() for c in clips]

    rendered = render_clips(video, info, words, clips, out_dir, reframe=reframe, size=size,
                            caption_style=caption_style, font=font, hook=hook, tighten=tighten, normalize=normalize,
                            music=music, music_volume=music_volume, zoom=zoom, backdrop=backdrop, grade=grade, fade=fade, ending=ending, end_text=end_text, title_text=title_text, sound=sound, log=log)
    results = [{**clips[r["index"]].to_dict(), "file": r["file"], "layout": r["layout"]} for r in rendered]
    if both_layouts and reframe != "letterbox":
        # a second copy of every clip with the whole picture on black and the title above, so you can pick per clip
        alt_dir = out / "whole-screen"
        log("\nSecond version: whole screen on black ...")
        alt = render_clips(video, info, words, clips, str(alt_dir), reframe="letterbox", size=size,
                           caption_style=caption_style, font=font, hook=hook, tighten=tighten, normalize=normalize,
                           music=music, music_volume=music_volume, zoom=zoom, backdrop=backdrop, grade=grade, fade=fade, ending=ending, end_text=end_text, title_text=title_text, sound=sound, log=log)
        by_index = {r["index"]: r["file"] for r in alt}
        for r, res in zip(rendered, results):
            res["whole_screen_file"] = f"whole-screen/{by_index[r['index']]}"
    (out / "clips.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"\nAll done. {len(results)} clips in {out.resolve()}")
    return results
