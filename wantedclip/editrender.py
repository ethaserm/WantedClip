"""Exporting an edit: one ffmpeg run that cuts every piece, fits it to the canvas and joins them, with the sound.

Every piece is an input of its own (-ss in, -t length, so a long recording is never read from the start), the filter graph fits each one to the
canvas (blurred sides, cut to fill, or black bars; nothing at all when it already has the canvas' shape), sets the volume, and concat joins them.
A piece of a video that has no sound gets silence of the same length, so the sound never drifts away from the picture.
Then the overlays go on: pictures and stickers with ffmpeg's overlay filter (each one an input that is a looping picture, shown only between its start
and end), and the text as a subtitle file burned in last, so text is always on top.
The sounds (music, effects, voice-over) are mixed with the sound of the clips the way the clips' own export does it: every sound is cut to its part,
given its volume and fades, moved to its start time and padded to the length of the video, so none ends early (when one ends, amix turns the others
up); music that is set to duck is lowered by the speech with sidechaincompress; amix halves what it mixes, so volume=N puts that back.
"""
from __future__ import annotations

import math
import re
import subprocess
import tempfile
import threading
from pathlib import Path

from . import editcaptions, editoverlay
from .editdoc import kind_of, piece_seconds
from .media import ffmpeg_has_filter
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


def _pop(start: float) -> str:
    """A number that grows from nothing to a little too big and back to 1 in the first third of a second after `start` (seconds of the video)."""
    return (f"if(lt(t,{start:.3f}),0.01,if(lt(t,{start + 0.18:.3f}),0.01+1.14*(t-{start:.3f})/0.18,"
            f"if(lt(t,{start + 0.32:.3f}),1.15-0.15*(t-{start + 0.18:.3f})/0.14,1)))")


def _picture_filters(n: int, k: int, o: dict, size: tuple[int, int], prev: str) -> tuple[list[str], str]:
    """The filters that put picture overlay `o` (input n) on the video called [prev]: (the filters, the name of the result)."""
    w, h = size
    base = max(2, int(round(w * float(o["size"]) / 100.0 / 2)) * 2)
    s, e = float(o["start"]), float(o["end"])
    anim = o.get("anim", "none")
    steps = ["format=rgba", f"scale={base}:-2:flags=lanczos"]
    if o.get("rot"):                                                        # turned first: the turn fixes the size of the frame, so it can't come after the pop
        a = math.radians(float(o["rot"]))
        steps.append(f"rotate={a:.5f}:ow=rotw({a:.5f}):oh=roth({a:.5f}):c=black@0")
    if anim == "pop":
        steps.append(f"scale=w='max(2,trunc(iw*({_pop(s)})/2)*2)':h=-2:eval=frame:flags=bilinear")
    if int(o.get("opacity", 100)) < 100:
        steps.append(f"colorchannelmixer=aa={int(o['opacity']) / 100:.2f}")
    if anim in ("fade", "slide"):
        steps.append(f"fade=t=in:st={s:.3f}:d={editoverlay.FADE}:alpha=1,fade=t=out:st={max(s, e - editoverlay.FADE):.3f}:d={editoverlay.FADE}:alpha=1")
    rise = f"+if(lt(t,{s + editoverlay.ARRIVE:.3f}),(1-(t-{s:.3f})/{editoverlay.ARRIVE})*{h * 0.04:.1f},0)" if anim == "slide" else ""
    out = f"v{k}o"
    return ([f"[{n}:v]" + ",".join(steps) + f"[p{k}]",
             f"[{prev}][p{k}]overlay=x='{w * float(o['x']) / 100.0:.1f}-w/2':y='{h * float(o['y']) / 100.0:.1f}-h/2{rise}':enable='between(t,{s:.3f},{e:.3f})':eof_action=pass:format=auto[{out}]"],
            out)


def _sound_filters(n: int, k: int, a: dict, total: float) -> str:
    """The filters that turn sound item `a` (input n) into [t<k>]: cut to its part, volume, fades, moved to its start, as long as the video."""
    length = float(a["out"]) - float(a["in"])
    ms = int(round(float(a["start"]) * 1000))
    steps = [f"atrim=start={a['in']:.3f}:end={a['out']:.3f}", "asetpts=PTS-STARTPTS", "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"volume={float(a.get('volume', 1.0)):g}"]
    if float(a.get("fade_in") or 0) > 0:
        steps.append(f"afade=t=in:st=0:d={float(a['fade_in']):.3f}")
    if float(a.get("fade_out") or 0) > 0:
        steps.append(f"afade=t=out:st={max(0.0, length - float(a['fade_out'])):.3f}:d={float(a['fade_out']):.3f}")
    steps += [f"adelay={ms}|{ms}", "apad", f"atrim=0:{total:.3f}", "asetpts=PTS-STARTPTS"]
    return f"[{n}:a:0]" + ",".join(steps) + f"[t{k}]"


def speech_wav(doc: dict, wav) -> float:
    """The sound of the clips on the timeline, one after the other, as a 16 kHz mono wav (what a speech model listens to). Returns its length in seconds."""
    pieces = doc.get("main") or []
    if not pieces:
        raise ExportError("There is nothing on the timeline yet. Add a clip first.")
    cmd, parts, joined, total = ["ffmpeg", "-y", "-v", "error", "-nostdin"], [], "", 0.0
    for i, p in enumerate(pieces):
        m = doc["media"].get(p["media"])
        if not m or not Path(m["path"]).is_file():
            raise ExportError(f"The video \"{(m or {}).get('name', 'a clip')}\" is not on this computer any more.")
        secs = piece_seconds(p)
        total += secs
        cmd += ["-ss", f"{p['in']:.3f}", "-t", f"{secs:.3f}", "-i", str(Path(m["path"]).resolve())]
        parts.append(_audio_filters(i, m, secs, 1.0))
        joined += f"[a{i}]"
    graph = ";".join(parts) + f";{joined}concat=n={len(pieces)}:v=0:a=1[a]"
    r = subprocess.run(cmd + ["-filter_complex", graph, "-map", "[a]", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not Path(wav).is_file():
        raise ExportError("Could not read the sound of the clips: " + (r.stderr or "").strip()[-200:])
    return total


def build(doc: dict, out_path, ass_name: str | list | None = None) -> tuple[list[str], float, str]:
    """(the ffmpeg command, the length of the result in seconds, the filter graph). Raises ExportError when there is nothing to export.
    ass_name: the subtitle file (or files, drawn one after the other) in ffmpeg's working folder: the captions, then the text overlays; None leaves them out."""
    ass_files = [ass_name] if isinstance(ass_name, str) else list(ass_name or [])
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
    pictures = [o for o in doc.get("overlays") or [] if o.get("kind") == "image" and kind_of(doc["media"].get(o.get("media"))) == "image"
                and Path(doc["media"][o["media"]]["path"]).is_file()]
    label = "vc" if (pictures or ass_files) else "v"
    parts.append(f"{joined}concat=n={len(pieces)}:v=1:a=1[{label}][a]")
    for k, o in enumerate(pictures):
        n = len(pieces) + k
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(Path(doc["media"][o["media"]]["path"]).resolve())]
        filters, label = _picture_filters(n, k, o, size, label)
        parts += filters
    if label != "v":
        if not ass_files:
            parts.append(f"[{label}]null[v]")
        for n, name in enumerate(ass_files):
            out = "v" if n == len(ass_files) - 1 else f"vs{n}"
            parts.append(f"[{label}]ass='{name}'[{out}]")
            label = out
    sounds = [a for a in doc.get("audio") or [] if kind_of(doc["media"].get(a.get("media"))) == "audio" and Path(doc["media"][a["media"]]["path"]).is_file()
              and float(a["start"]) < total - 0.01]
    audio_out = "a"
    if sounds:
        first = len(pieces) + len(pictures)
        ducked = [k for k, a in enumerate(sounds) if a.get("duck")]
        for k, a in enumerate(sounds):
            cmd += ["-i", str(Path(doc["media"][a["media"]]["path"]).resolve())]
            parts.append(_sound_filters(first + k, k, a, total))
        base = "a"
        if ducked:                                                           # the speech is kept as it is and also used to press the music down
            parts.append(f"[a]asplit={1 + len(ducked)}[am]" + "".join(f"[key{k}]" for k in ducked))
            base = "am"
            for k in ducked:
                parts.append(f"[t{k}][key{k}]sidechaincompress=threshold=0.02:ratio=14:attack=10:release=300[d{k}]")
        mix = "".join([f"[{base}]"] + [f"[d{k}]" if k in ducked else f"[t{k}]" for k in range(len(sounds))])
        n = 1 + len(sounds)
        parts.append(f"{mix}amix=inputs={n}:duration=first:dropout_transition=0,volume={n},alimiter=limit=0.95[aout]")
        audio_out = "aout"
    graph = ";".join(parts)
    tail = ["-map", "[v]", "-map", f"[{audio_out}]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(out_path)]
    return cmd + ["-filter_complex", graph] + tail, total, graph


def export(doc: dict, out_path, on_progress=lambda f: None, cancel: threading.Event | None = None, notes: list | None = None) -> Path:
    """Make the video. on_progress(0..1) is called while it works; cancel.set() stops it; notes gets plain words about anything left out. Raises ExportError."""
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    texts = [("captions.ass", editcaptions.build_ass(doc, canvas(doc))), ("overlay.ass", editoverlay.build_ass(doc, canvas(doc)))]      # the captions first, so text is on top of them
    texts = [(name, body) for name, body in texts if body]
    if texts and not ffmpeg_has_filter("ass"):
        if notes is not None:
            notes.append("This copy of ffmpeg can't draw text, so the captions and the text were left out.")
        texts = []
    for name, body in texts:
        (out_path.parent / name).write_text(body, encoding="utf-8")
    try:
        return _export(doc, out_path, tmp, [name for name, _ in texts], on_progress, cancel)
    finally:
        for name in ("captions.ass", "overlay.ass"):
            (out_path.parent / name).unlink(missing_ok=True)


def _export(doc, out_path, tmp, ass_name, on_progress, cancel) -> Path:
    cmd, total, graph = build(doc, tmp, ass_name)
    script = None
    if len(graph) > INLINE_LIMIT:
        fh = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        fh.write(graph)
        fh.close()
        script = fh.name
        cmd[cmd.index("-filter_complex")] = "-filter_complex_script"
        cmd[cmd.index("-filter_complex_script") + 1] = script
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", cwd=str(out_path.parent))      # the subtitle file is found by its short name here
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
