"""The whole job: transcribe -> find highlights -> reframe + caption + cut."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .highlights import Clip, fmt_ts, find_highlights
from .llm import LLMError, make_llm
from .media import ffmpeg_has_filter, probe, require_ffmpeg
from .render import RenderOptions, render_clip
from .transcribe import transcribe


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "clip"


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def process(video: str, out_dir: str, *, n: int = 5, min_s: float = 20, max_s: float = 60,
            find: str = "", whisper_model: str = "small", language: str | None = None,
            device: str = "auto", llm_provider: str = "ollama", llm_model: str | None = None,
            llm_base_url: str | None = None, llm_api_key: str | None = None,
            reframe: str = "auto", size: tuple[int, int] = (1080, 1920), caption_style: str = "pop",
            font: str = "Arial", hook: bool = True, dry_run: bool = False, redo: bool = False,
            log=print) -> list[dict]:
    require_ffmpeg()
    info = probe(video)
    out = Path(out_dir)
    work = out / ".work"
    work.mkdir(parents=True, exist_ok=True)
    stat = Path(video).stat()
    source_key = {"size": stat.st_size, "mtime": int(stat.st_mtime)}
    log(f"Video: {Path(video).name}  {info.width}x{info.height}  {fmt_ts(info.duration)}")

    # 1. transcript (cached: it's the slow part)
    t_path = out / "transcript.json"
    cached = None if redo else _load_json(t_path)
    if cached and cached.get("source") == source_key and cached.get("model") == whisper_model \
            and cached.get("requested_language") == language:
        log("Using cached transcript.json")
        transcript = cached
    else:
        transcript = transcribe(video, whisper_model, language, device, log)
        transcript.update(source=source_key, requested_language=language)
        t_path.write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
    words = transcript["words"]
    if not words:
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
    params = {"n": n, "min_s": min_s, "max_s": max_s, "find": find,
              "scorer": llm.name if llm else "heuristic", "whisper": whisper_model}
    h_path = out / "highlights.json"
    saved = None if redo else _load_json(h_path)
    if saved and saved.get("params") == params:
        log("Using existing highlights.json (edit it to change cuts; pass --redo to regenerate)")
        clips = [Clip.from_dict(c) for c in saved["clips"]]
    else:
        log(f"Finding highlights ({params['scorer']})...")
        clips = find_highlights(words, info.duration or transcript.get("duration", 0), n, min_s, max_s,
                                llm, find, log=log)
        h_path.write_text(json.dumps({"params": params, "clips": [c.to_dict() for c in clips]},
                                     indent=2, ensure_ascii=False), encoding="utf-8")
    if not clips:
        raise SystemExit("Couldn't find any clip-worthy moments. Try a lower --min or another --llm.")

    log("\nTop clips:")
    for i, c in enumerate(clips, 1):
        log(f"  {i}. [{fmt_ts(c.start)}-{fmt_ts(c.end)}] {c.duration:4.0f}s  score {c.score:>5.1f}  {c.title}")
    if dry_run:
        log(f"\nDry run: wrote {h_path}. Remove --dry-run to render.")
        return [c.to_dict() for c in clips]

    # 3. render
    has_ass = ffmpeg_has_filter("ass")
    if not has_ass:
        log("! This ffmpeg has no 'ass' filter (libass), so captions are skipped.")
    opts = RenderOptions(size=size, reframe=reframe, caption_style=caption_style, font=font,
                         hook=hook, captions_available=has_ass)
    detector = None
    if reframe in ("auto", "face"):
        from .reframe import FaceDetector
        try:
            detector = FaceDetector(log=log)
            log(f"Face detector: {detector.kind}")
        except RuntimeError as e:
            log(f"! {e}\n  Falling back to the blurred 'fit' layout (no speaker tracking).")

    results = []
    for i, c in enumerate(clips, 1):
        name = f"clip_{i:02d}"
        file = out / f"{name}_{_slug(c.title)}.mp4"
        log(f"\nRendering {file.name} ...")
        mode = render_clip(video, info, c, words, file, work, opts, detector, name, log)
        log(f"  done ({mode} layout)")
        results.append({**c.to_dict(), "file": file.name, "layout": mode})
    (out / "clips.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"\nAll done. {len(results)} clips in {out.resolve()}")
    return results
