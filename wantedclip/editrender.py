"""Exporting an edit: one ffmpeg run that cuts every piece, fits it to the canvas and joins them, with the sound.

Every piece is an input of its own (-ss in, -t length, so a long recording is never read from the start), the filter graph fits each one to the
canvas (blurred sides, cut to fill, or black bars; nothing at all when it already has the canvas' shape), sets the volume, and concat joins them.
A piece of a video that has no sound gets silence of the same length, so the sound never drifts away from the picture.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import threading
from pathlib import Path

from .editdoc import piece_seconds
from .presets import output_size

FPS = 30
INLINE_LIMIT = 16000            # a filter graph longer than this goes through a file (Windows stops a command line at 32,767 characters)


class ExportError(Exception):
    """Something to tell the user in plain words."""


def canvas(doc: dict) -> tuple[int, int]:
    return output_size(doc.get("res", "1080"), doc.get("format", "vertical"))


def _fit_filters(i: int, m: dict, size: tuple[int, int], fit: str) -> str:
    """The filters that turn input i into a picture of exactly the canvas' size: [v<i>]."""
    w, h = size
    src_ar = (m["w"] / m["h"]) if m.get("w") and m.get("h") else w / h
    if abs(src_ar / (w / h) - 1) < 0.02:                                   # already the shape of the canvas
        return f"[{i}:v:0]fps={FPS},scale={w}:{h}:flags=bicubic,setsar=1,format=yuv420p[v{i}]"
    if fit == "fill":
        return f"[{i}:v:0]fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,format=yuv420p[v{i}]"
    if fit == "black":
        return f"[{i}:v:0]fps={FPS},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=yuv420p[v{i}]"
    sw, sh = max(2, w // 8), max(2, h // 8)                                # a blurred copy is drawn small and stretched: the blur is soft and cheap
    return (f"[{i}:v:0]fps={FPS},split[b{i}][f{i}];"
            f"[b{i}]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},boxblur=3:2,scale={w}:{h}[g{i}];"
            f"[f{i}]scale={w}:{h}:force_original_aspect_ratio=decrease[o{i}];"
            f"[g{i}][o{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v{i}]")


def _audio_filters(i: int, m: dict, seconds: float, volume: float) -> str:
    if m.get("audio"):
        return (f"[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={volume:g},"
                f"apad=whole_dur={seconds:.3f},atrim=duration={seconds:.3f},asetpts=N/SR/TB[a{i}]")
    return f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds:.3f},asetpts=N/SR/TB[a{i}]"


def build(doc: dict, out_path) -> tuple[list[str], float, str]:
    """(the ffmpeg command, the length of the result in seconds, the filter graph). Raises ExportError when there is nothing to export."""
    pieces = doc.get("main") or []
    if not pieces:
        raise ExportError("There is nothing on the timeline yet. Add a clip first.")
    size = canvas(doc)
    cmd = ["ffmpeg", "-y", "-v", "error", "-nostdin", "-progress", "pipe:1", "-nostats"]
    parts, joined, total = [], "", 0.0
    for i, p in enumerate(pieces):
        m = doc["media"].get(p["media"])
        if not m or not Path(m["path"]).is_file():
            raise ExportError(f"The video \"{(m or {}).get('name', 'a clip')}\" is not on this computer any more, so the edit can't be exported. Remove it from the timeline.")
        secs = piece_seconds(p)
        total += secs
        cmd += ["-ss", f"{p['in']:.3f}", "-t", f"{secs:.3f}", "-i", str(Path(m["path"]).resolve())]
        parts += [_fit_filters(i, m, size, doc.get("fit", "blur")), _audio_filters(i, m, secs, float(p.get("volume", 1.0)))]
        joined += f"[v{i}][a{i}]"
    graph = ";".join(parts) + f";{joined}concat=n={len(pieces)}:v=1:a=1[v][a]"
    tail = ["-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(out_path)]
    return cmd + ["-filter_complex", graph] + tail, total, graph


def export(doc: dict, out_path, on_progress=lambda f: None, cancel: threading.Event | None = None) -> Path:
    """Make the video. on_progress(0..1) is called while it works; cancel.set() stops it. Raises ExportError."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    cmd, total, graph = build(doc, tmp)
    script = None
    if len(graph) > INLINE_LIMIT:
        fh = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        fh.write(graph)
        fh.close()
        script = fh.name
        cmd[cmd.index("-filter_complex")] = "-filter_complex_script"
        cmd[cmd.index("-filter_complex_script") + 1] = script
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    except OSError as e:
        raise ExportError("ffmpeg was not found. Install ffmpeg, then close and restart WantedClip.") from e
    err: list[str] = []
    threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True).start()
    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                proc.terminate()
                break
            m = re.match(r"out_time_(?:us|ms)=(\d+)", line.strip())
            if m and total > 0:
                on_progress(min(0.99, int(m.group(1)) / 1_000_000 / total))
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        if script:
            Path(script).unlink(missing_ok=True)
    if cancel is not None and cancel.is_set():
        tmp.unlink(missing_ok=True)
        raise ExportError("Cancelled.")
    if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        tail = " ".join(("".join(err)).strip().splitlines()[-3:])[:300]
        raise ExportError("ffmpeg could not make the video." + (f" ({tail})" if tail else ""))
    tmp.replace(out_path)
    on_progress(1.0)
    return out_path
