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
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from . import editcaptions, editoverlay, hwenc
from .editdoc import kind_of, panel_layout, piece_seconds
from .media import ffmpeg_has_filter
from .presets import output_size

FPS = 30
INLINE_LIMIT = 16000            # a filter graph longer than this goes through a file (Windows stops a command line at 32,767 characters)


class ExportError(Exception):
    """Something to tell the user in plain words."""


def canvas(doc: dict) -> tuple[int, int]:
    return output_size(doc.get("res", "1080"), doc.get("format", "vertical"))


def _panel_filters(i: int, lay: dict, size: tuple[int, int], pre: str, ex: str, out: str) -> str:
    """The clip's two panels (the game and the camera) cut out and put somewhere else: on a black picture that keeps the title strip at the top, the game
    first and the camera on top of it. Only cut, scale and overlay are used, so an old ffmpeg does it too."""
    w, h = size
    g, f = lay["panels"]
    strip = max(2, min(h - 2, lay["strip"]))
    cut = lambda tag, pn: f"[{tag}{i}]crop={pn['src'][2]}:{pn['src'][3]}:{pn['src'][0]}:{pn['src'][1]},scale={pn['dst'][2]}:{pn['dst'][3]}:flags=bicubic"  # noqa: E731
    return (f"[{i}:v:0]{pre}fps={FPS},scale={w}:{h}:flags=bicubic,setsar=1,split=3[pa{i}][pg{i}][pf{i}];"
            f"[pa{i}]crop={w}:{strip}:0:0,pad={w}:{h}:0:0:black[pb{i}];"
            f"{cut('pg', g)}[ps{i}];{cut('pf', f)}[pc{i}];"
            f"[pb{i}][ps{i}]overlay={g['dst'][0]}:{g['dst'][1]}[pt{i}];"
            f"[pt{i}][pc{i}]overlay={f['dst'][0]}:{f['dst'][1]},setsar=1,{ex}format=yuv420p[{out}]")


def _fit_filters(i: int, m: dict, size: tuple[int, int], fit: str, speed: float = 1.0, extra: str = "", out: str | None = None, panels: dict | None = None) -> str:
    """The filters that turn input i into a picture of exactly the canvas' size: [v<i>] (or [out]). speed: how fast the piece plays; extra: more filters
    (colour, fades, zoom) that go on after the picture is the right size."""
    w, h = size
    out = out or f"v{i}"
    pre = f"setpts=(PTS-STARTPTS)/{speed:g}," if abs(speed - 1.0) > 1e-6 else ""
    ex = extra + "," if extra else ""
    src_ar = (m["w"] / m["h"]) if m.get("w") and m.get("h") else w / h
    if panels and abs(src_ar / (w / h) - 1) < 0.02:                        # the camera and the gameplay moved (only for a clip that has the shape of the canvas)
        lay = panel_layout(m.get("panels"), panels, w, h)
        if lay:
            return _panel_filters(i, lay, size, pre, ex, out)
    if abs(src_ar / (w / h) - 1) < 0.02:                                   # already the shape of the canvas
        return f"[{i}:v:0]{pre}fps={FPS},scale={w}:{h}:flags=bicubic,setsar=1,{ex}format=yuv420p[{out}]"
    if fit == "fill":
        return f"[{i}:v:0]{pre}fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,{ex}format=yuv420p[{out}]"
    if fit == "black":
        return f"[{i}:v:0]{pre}fps={FPS},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,{ex}format=yuv420p[{out}]"
    sw, sh = max(2, w // 8), max(2, h // 8)                                # a blurred copy is drawn small and stretched: the blur is soft and cheap
    return (f"[{i}:v:0]{pre}fps={FPS},split[b{i}][f{i}];"
            f"[b{i}]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},boxblur=3:2,scale={w}:{h}[g{i}];"
            f"[f{i}]scale={w}:{h}:force_original_aspect_ratio=decrease[o{i}];"
            f"[g{i}][o{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,{ex}format=yuv420p[{out}]")


def _atempo(speed: float) -> str:
    """atempo only takes 0.5 to 2 at a time, so a bigger change is several in a row (4x is two 2x)."""
    steps, s = [], float(speed)
    while s > 2.0 + 1e-9:
        steps.append(2.0)
        s /= 2.0
    while s < 0.5 - 1e-9:
        steps.append(0.5)
        s /= 0.5
    steps.append(s)
    return ",".join(f"atempo={x:.5f}" for x in steps)


def _audio_filters(i: int, m: dict, src_seconds: float, volume: float, speed: float = 1.0, fade_in: float = 0.0, fade_out: float = 0.0) -> str:
    """The sound of input i (src_seconds of the video) as [a<i>]: at its volume and speed, as long as the piece lasts on the finished video, with short fades when a transition asks."""
    seconds = src_seconds / speed
    if m.get("audio"):
        steps = ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"volume={volume:g}"]
        if abs(speed - 1.0) > 1e-6:
            steps.append(_atempo(speed))
        steps += ["apad", f"atrim=duration={seconds:.3f}"]          # plain apad: older ffmpeg versions do not know apad=whole_dur
    else:
        return f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds:.3f},asetpts=N/SR/TB[a{i}]"
    if fade_in > 0:
        steps.append(f"afade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0:
        steps.append(f"afade=t=out:st={max(0.0, seconds - fade_out):.3f}:d={fade_out:.3f}")
    return f"[{i}:a:0]" + ",".join(steps) + f",asetpts=N/SR/TB[a{i}]"


def _piece_fx(i: int, p: dict, nxt: dict | None, secs: float, size: tuple[int, int]) -> dict:
    """What a piece needs besides cutting: its colour look, how it starts (a transition into it), how it ends (the next piece's fade comes out of this one).
    Returns {"extra": filters for the picture, "slide": seconds or 0, "fade_in"/"fade_out": seconds of sound fade}."""
    from .render import GRADE_FILTERS
    w, h = size
    extra, fade_in, fade_out, slide = [], 0.0, 0.0, 0.0
    if p.get("filter") in GRADE_FILTERS:
        extra.append(GRADE_FILTERS[p["filter"]])
    b, c, s = float(p.get("bright", 0.0)), float(p.get("contrast", 1.0)), float(p.get("sat", 1.0))
    if abs(b) > 1e-6 or abs(c - 1.0) > 1e-6 or abs(s - 1.0) > 1e-6:
        extra.append(f"eq=brightness={b:g}:contrast={c:g}:saturation={s:g}")
    kind, length = (p.get("trans") or "none") if i > 0 else "none", float(p.get("trans_len", 0.6))
    if kind in ("fade", "flash"):                                          # dip through black or white: half of it ends the clip before, half starts this one
        half = min(length / 2, secs / 3)
        extra.append(f"fade=t=in:st=0:d={half:.3f}:color={'black' if kind == 'fade' else 'white'}")
        fade_in = half if kind == "fade" else 0.0
    elif kind == "zoom":
        d = min(length, secs / 2)
        grow = f"(1+0.3*max(0,1-t/{d:.3f}))"
        extra.append(f"scale=w='trunc({w}*{grow}/2)*2':h='trunc({h}*{grow}/2)*2':eval=frame,crop={w}:{h},fade=t=in:st=0:d=0.12:color=white")
    elif kind == "slide":
        slide = min(length, secs / 2)
    nk = (nxt.get("trans") or "none") if nxt else "none"
    if nk in ("fade", "flash"):
        half = min(float(nxt.get("trans_len", 0.6)) / 2, secs / 3)
        extra.append(f"fade=t=out:st={max(0.0, secs - half):.3f}:d={half:.3f}:color={'black' if nk == 'fade' else 'white'}")
        fade_out = half if nk == "fade" else 0.0
    return {"extra": ",".join(extra), "slide": slide, "fade_in": fade_in, "fade_out": fade_out}


def _pop(start: float) -> str:
    """A number that grows from nothing to a little too big and back to 1 in the first third of a second after `start` (seconds of the video)."""
    return (f"if(lt(t,{start:.3f}),0.01,if(lt(t,{start + 0.18:.3f}),0.01+1.14*(t-{start:.3f})/0.18,"
            f"if(lt(t,{start + 0.32:.3f}),1.15-0.15*(t-{start + 0.18:.3f})/0.14,1)))")


def _picture_filters(n: int | str, k: int, o: dict, size: tuple[int, int], prev: str) -> tuple[list[str], str]:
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
    return ([(f"[{n}:v]" if isinstance(n, int) else f"[{n}]") + ",".join(steps) + f"[p{k}]",
             f"[{prev}][p{k}]overlay=x='{w * float(o['x']) / 100.0:.1f}-w/2':y='{h * float(o['y']) / 100.0:.1f}-h/2{rise}':enable='between(t,{s:.3f},{e:.3f})':eof_action=pass:format=auto[{out}]"],
            out)


def _sound_filters(src: str, k: int, a: dict, total: float) -> str:
    """The filters that turn sound item `a` (src: an input like "[2:a:0]", or a source filter like "amovie='x.wav'") into [t<k>]: cut to its part, volume, fades, moved to its start, as long as the video."""
    length = float(a["out"]) - float(a["in"])
    ms = int(round(float(a["start"]) * 1000))
    steps = [f"atrim=start={a['in']:.3f}:end={a['out']:.3f}", "asetpts=PTS-STARTPTS", "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo", f"volume={float(a.get('volume', 1.0)):g}"]
    if float(a.get("fade_in") or 0) > 0:
        steps.append(f"afade=t=in:st=0:d={float(a['fade_in']):.3f}")
    if float(a.get("fade_out") or 0) > 0:
        steps.append(f"afade=t=out:st={max(0.0, length - float(a['fade_out'])):.3f}:d={float(a['fade_out']):.3f}")
    steps += [f"adelay={ms}|{ms}", "apad", f"atrim=0:{total:.3f}", "asetpts=PTS-STARTPTS"]
    return src + ",".join(steps) + f"[t{k}]"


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
        src_secs = float(p["out"]) - float(p["in"])
        total += piece_seconds(p)
        cmd += ["-ss", f"{p['in']:.3f}", "-t", f"{src_secs:.3f}", "-i", str(Path(m["path"]).resolve())]
        parts.append(_audio_filters(i, m, src_secs, 1.0, float(p.get("speed") or 1.0)))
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
        src_secs, secs, speed = float(p["out"]) - float(p["in"]), piece_seconds(p), float(p.get("speed") or 1.0)
        total += secs
        cmd += ["-ss", f"{p['in']:.3f}", "-t", f"{src_secs:.3f}", "-i", str(Path(m["path"]).resolve())]
        fx = _piece_fx(i, p, pieces[i + 1] if i + 1 < len(pieces) else None, secs, size)
        if fx["slide"]:                                                    # slides in from the right over black: the picture is made first, then laid on a black screen that moves it
            parts += [_fit_filters(i, m, size, doc.get("fit", "blur"), speed, fx["extra"], f"q{i}", p.get("panels")),
                      f"color=c=black:s={size[0]}x{size[1]}:r={FPS}:d={secs:.3f}[bk{i}]",
                      f"[bk{i}][q{i}]overlay=x='if(lt(t,{fx['slide']:.3f}),W*(1-t/{fx['slide']:.3f}),0)':y=0:eval=frame:shortest=1,format=yuv420p[v{i}]"]
        else:
            parts.append(_fit_filters(i, m, size, doc.get("fit", "blur"), speed, fx["extra"], None, p.get("panels")))
        parts.append(_audio_filters(i, m, src_secs, float(p.get("volume", 1.0)), speed, fx["fade_in"], fx["fade_out"]))
        joined += f"[v{i}][a{i}]"
    pictures = [o for o in doc.get("overlays") or [] if o.get("kind") == "image" and kind_of(doc["media"].get(o.get("media"))) == "image"
                and Path(doc["media"][o["media"]]["path"]).is_file()]
    label = "vc" if (pictures or ass_files) else "v"
    parts.append(f"{joined}concat=n={len(pieces)}:v=1:a=1[{label}][a]")
    for k, o in enumerate(pictures):
        n = len(pieces) + k
        path = Path(doc["media"][o["media"]]["path"])
        if doc.get("_pictures") == "movie" and path.name.startswith(PIC):         # the picture is read inside the filter graph (ffmpeg runs in its folder), not as an input
            parts.append(f"movie='{path.name}':loop=0,setpts=N/({FPS}*TB),fps={FPS}[im{k}]")
            n = f"im{k}"
        else:
            cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(path.resolve())]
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
            parts.append(_sound_filters(f"[{first + k}:a:0]", k, a, total))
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
    tail = ["-map", "[v]", "-map", f"[{audio_out}]", *hwenc.video_args(canvas(doc))[0], "-r", str(FPS),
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
        chip = hwenc.active()
        try:
            return _export(doc, out_path, tmp, [name for name, _ in texts], on_progress, cancel, notes)
        except ExportError as e:
            if chip is None or (cancel is not None and cancel.is_set()):
                raise
            hwenc.mark_failed(str(e))                                    # it may have been the video chip: once more with the processor
            if notes is not None:
                notes.append("The video chip could not make this video, so the processor did (slower).")
            try:
                return _export(doc, out_path, tmp, [name for name, _ in texts], on_progress, cancel, notes)
            except ExportError:
                hwenc.clear_failed()                                     # it was something else: the chip may be used again
                raise
    finally:
        for name in ("captions.ass", "overlay.ass"):
            (out_path.parent / name).unlink(missing_ok=True)


PIC = "wc_pic_"                                                            # the start of the names of picture copies made next to the video for plan P
STEADY = "wc_steady_"                                                      # the start of the names of the plain sound files made for an export


def _steady_sounds(doc: dict, folder: Path) -> dict:
    """The doc with each sound it uses made into a plain wav (48 kHz, stereo) first. A song or a music video whose sound changes its settings part of the way through
    (some downloads do) makes ffmpeg stop with "Error reinitializing filters"; a plain wav never does. A sound that can't be converted is used as it is."""
    used = {a.get("media") for a in doc.get("audio") or []}
    media = dict(doc.get("media") or {})
    for mid in used:
        m = media.get(mid)
        if not m or kind_of(m) != "audio" or not Path(m.get("path", "")).is_file():
            continue
        dest = folder / f"{STEADY}{mid}.wav"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(Path(m["path"]).resolve()), "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dest)],
                           capture_output=True)
        if r.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            media[mid] = {**m, "path": str(dest)}
    return {**doc, "media": media}


def _premixed(doc: dict, folder: Path) -> dict | None:
    """Plan B for an ffmpeg that stops with "Error reinitializing filters" when the video and several sounds are put together in one go: all the sounds are first mixed
    into ONE wav (in a run that has no video in it), and the export then has just that one sound. Ducking (music lower while someone talks) is kept when any song had it."""
    sounds = [a for a in doc.get("audio") or [] if kind_of(doc["media"].get(a.get("media"))) == "audio" and Path(doc["media"][a["media"]]["path"]).is_file()]
    total = sum(piece_seconds(p) for p in doc.get("main") or [])
    if not sounds or total <= 0:
        return None
    cmd, parts = ["ffmpeg", "-y", "-v", "error", "-nostdin"], []
    for k, a in enumerate(sounds):
        cmd += ["-i", str(Path(doc["media"][a["media"]]["path"]).resolve())]
        parts.append(_sound_filters(f"[{k}:a:0]", k, a, total))
    n = len(sounds)
    parts.append("".join(f"[t{k}]" for k in range(n)) + f"amix=inputs={n}:duration=longest:dropout_transition=0,volume={n},atrim=0:{total:.3f}[bed]")
    bed = folder / f"{STEADY}bed.wav"
    r = subprocess.run(cmd + ["-filter_complex", ";".join(parts), "-map", "[bed]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(bed)], capture_output=True)
    if r.returncode != 0 or not bed.is_file() or bed.stat().st_size == 0:
        return None
    media = {**doc["media"], "m_bed": {"id": "m_bed", "name": "Sounds", "kind": "audio", "path": str(bed), "owned": True, "duration": total, "audio": True}}
    item = {"id": "a_bed", "kind": "music", "media": "m_bed", "start": 0.0, "in": 0.0, "out": round(total, 3), "volume": 1.0, "fade_in": 0.0, "fade_out": 0.0,
            "duck": any(a.get("duck") for a in sounds)}
    return {**doc, "media": media, "audio": [item]}


def _export_in_steps(doc: dict, folder: Path, out_path: Path, tmp: Path, ass_name, on_progress, cancel) -> Path:
    """Plan C, for an old ffmpeg that cannot have a video and sounds in one filter graph: (1) the video with the sound of its own clips, no extra sounds; (2) in a job with only
    sound in it, that sound and the extra sounds mixed (music lowered while someone talks when asked); (3) the two put together without touching either."""
    total = sum(piece_seconds(p) for p in doc.get("main") or [])
    sounds = [a for a in doc.get("audio") or [] if kind_of(doc["media"].get(a.get("media"))) == "audio" and Path(doc["media"][a["media"]]["path"]).is_file() and float(a["start"]) < total - 0.01]
    plain = Path(out_path).with_name(Path(out_path).stem + ".nosounds.mp4")
    try:
        _export_steady({**doc, "audio": []}, plain, plain.with_name(plain.stem + ".part.mp4"), ass_name, lambda f: on_progress(f * 0.85), cancel)
        speech, mixed = folder / "speech.wav", folder / "mixed.m4a"
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(plain), "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(speech)], capture_output=True)
        if r.returncode != 0 or not speech.is_file():
            raise ExportError("ffmpeg could not make the video. (the sound of the clips could not be taken out)")
        cmd, parts = ["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(speech)], []
        for k, a in enumerate(sounds):
            cmd += ["-i", str(Path(doc["media"][a["media"]]["path"]).resolve())]
            parts.append(_sound_filters(f"[{k + 1}:a:0]", k, a, total))
        ducked = [k for k, a in enumerate(sounds) if a.get("duck")]
        base = "[0:a:0]"
        if ducked:
            parts.append(f"[0:a:0]asplit={1 + len(ducked)}[am]" + "".join(f"[key{k}]" for k in ducked))
            base = "[am]"
            for k in ducked:
                parts.append(f"[t{k}][key{k}]sidechaincompress=threshold=0.02:ratio=14:attack=10:release=300[d{k}]")
        n = 1 + len(sounds)
        parts.append(base + "".join(f"[d{k}]" if k in ducked else f"[t{k}]" for k in range(len(sounds))) + f"amix=inputs={n}:duration=first:dropout_transition=0,volume={n},alimiter=limit=0.95[aout]")
        r = subprocess.run(cmd + ["-filter_complex", ";".join(parts), "-map", "[aout]", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", str(mixed)], capture_output=True, text=True, errors="replace")
        if r.returncode != 0 or not mixed.is_file():
            raise ExportError("ffmpeg could not make the video. (the sounds could not be mixed: " + " ".join(r.stderr.strip().splitlines()[-2:])[:200] + ")")
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", "-i", str(plain), "-i", str(mixed), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-movflags", "+faststart", "-shortest", str(tmp)],
                           capture_output=True, text=True, errors="replace")
        if r.returncode != 0 or not Path(tmp).is_file() or Path(tmp).stat().st_size == 0:
            Path(tmp).unlink(missing_ok=True)
            raise ExportError("ffmpeg could not make the video. (the video and sound could not be joined)")
        Path(tmp).replace(out_path)
        on_progress(1.0)
        return Path(out_path)
    finally:
        plain.unlink(missing_ok=True)


def _picture_copies(doc: dict, folder: Path):
    """For an ffmpeg that cannot take a picture as an input (old ones stop with "Failed to inject frame"): the pictures are copied next to the video being made so the
    filter graph can read them itself. Returns (the doc that does this, the copies to delete afterwards)."""
    media, made = dict(doc["media"]), []
    for o in doc.get("overlays") or []:
        m = media.get(o.get("media")) if o.get("kind") == "image" else None
        if m and kind_of(m) == "image" and Path(m["path"]).is_file() and not Path(m["path"]).name.startswith(PIC):
            dest = folder / f"{PIC}{m['id']}.png"
            shutil.copyfile(m["path"], dest)
            made.append(dest)
            media[m["id"]] = {**m, "path": str(dest)}
    return {**doc, "media": media, "_pictures": "movie"}, made


def _without_pictures(doc: dict) -> dict:
    return {**doc, "overlays": [o for o in doc.get("overlays") or [] if o.get("kind") != "image"]}


def _with_sound_plans(doc, steady: Path, out_path, tmp, ass_name, on_progress, cancel) -> Path:
    """The export, and when ffmpeg stops with "Error reinitializing filters" because of the extra sounds: plan B (all sounds mixed into one first), then plan C (three jobs)."""
    try:
        return _export_steady(doc, out_path, tmp, ass_name, on_progress, cancel)
    except ExportError as e:
        if "reinitializing filters" not in str(e) or not doc.get("audio"):
            raise
        plan_b = _premixed(doc, steady)                                           # some ffmpeg versions only manage the sounds one at a time
        if plan_b is not None:
            try:
                return _export_steady(plan_b, out_path, tmp, ass_name, on_progress, cancel)
            except ExportError as e2:
                if "reinitializing filters" not in str(e2):
                    raise
        return _export_in_steps(doc, steady, out_path, tmp, ass_name, on_progress, cancel)      # an old ffmpeg: the video, the sound and the joining are three small jobs


def _a_picture_failed(e: ExportError) -> bool:
    return "reinitializing filters" in str(e) and bool(re.search(r"\.(png|jpe?g|webp)\]", str(e)))


def _export(doc, out_path, tmp, ass_name, on_progress, cancel, notes=None) -> Path:
    steady = Path(tempfile.mkdtemp(prefix="wc_sounds_"))
    copies: list[Path] = []
    try:
        steadied = _steady_sounds(doc, steady)
        try:
            return _with_sound_plans(steadied, steady, out_path, tmp, ass_name, on_progress, cancel)
        except ExportError as e:
            if not _a_picture_failed(e):
                raise
        try:                                                                        # plan P: the pictures are read inside the filter graph
            in_graph, copies = _picture_copies(steadied, Path(out_path).parent)
            return _with_sound_plans(in_graph, steady, out_path, tmp, ass_name, on_progress, cancel)
        except ExportError as e:
            if "reinitializing filters" not in str(e):
                raise
        if notes is not None:
            notes.append("This copy of ffmpeg is too old to put pictures and stickers on the video, so they were left out. Press \"Get newer video tools\" in Settings and export again to have them.")
        return _with_sound_plans(_without_pictures(steadied), steady, out_path, tmp, ass_name, on_progress, cancel)
    finally:
        for f in copies:
            f.unlink(missing_ok=True)
        shutil.rmtree(steady, ignore_errors=True)


def _export_steady(doc, out_path, tmp, ass_name, on_progress, cancel) -> Path:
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
        which = re.search(r"stream #(\d+):", tail)                                   # say which file ffmpeg means (inputs are numbered from 0)
        files = [cmd[i + 1] for i, x in enumerate(cmd) if x == "-i" and i + 1 < len(cmd)]
        if which and int(which.group(1)) < len(files):
            tail += f" [that is the file {Path(files[int(which.group(1))]).name}]"
        try:
            ver = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, errors="replace", timeout=10).stdout.splitlines()[0][:60]
        except (OSError, subprocess.SubprocessError, IndexError):
            ver = ""
        try:
            from .newffmpeg import is_old
            hint = " Your ffmpeg is very old: open Settings and press \"Get newer video tools\" (it is free), then export again." if is_old(ver) else ""
        except Exception:  # noqa: BLE001 - only a hint
            hint = ""
        raise ExportError("ffmpeg could not make the video." + (f" ({tail})" if tail else "") + (f" [{ver}]" if ver else "") + hint)
    tmp.replace(out_path)
    on_progress(1.0)
    return out_path
