"""Cut, reframe and caption one clip in a single pass (one ffmpeg decode -> Python -> one encode)."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .captions import build_ass, clip_words
from .highlights import Clip
from .media import VideoInfo
from .reframe import FaceDetector, plan_reframe
from .tighten import kept_seconds, plan_segments, words_on_cut_timeline


@dataclass
class RenderOptions:
    size: tuple[int, int] = (1080, 1920)
    reframe: str = "auto"          # auto | face | center | fit
    caption_style: str = "pop"     # pop | green | minimal | none
    font: str = "Arial"
    hook: bool = True
    captions_available: bool = True  # False if ffmpeg has no libass
    design: dict | None = None     # caption/hook style overrides (font, colours, size, position...)
    tighten: str = "off"           # off | natural | tight: cut ums and long pauses


@dataclass
class Rendered:
    mode: str                      # the layout that was used
    removed: float = 0.0           # seconds cut out by tightening


def _compose_fit(frame: np.ndarray, out_w: int, out_h: int) -> np.ndarray:
    """Whole frame centred over a blurred, zoomed copy of itself (for content without a face)."""
    h, w = frame.shape[:2]
    target = out_w / out_h
    if w / h > target:
        cw, ch = int(h * target), h
    else:
        cw, ch = w, int(w / target)
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    small = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (max(2, out_w // 8), max(2, out_h // 8)),
                       interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 3)
    canvas = (cv2.resize(small, (out_w, out_h), interpolation=cv2.INTER_LINEAR) * 0.55).astype(np.uint8)
    fh = int(round(h * out_w / w))
    fg = cv2.resize(frame, (out_w, fh), interpolation=cv2.INTER_AREA if w > out_w else cv2.INTER_LINEAR)
    top = (out_h - fh) // 2
    if top >= 0:
        canvas[top:top + fh] = fg
    else:  # source narrower than the output: just centre-crop it
        canvas = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (out_w, out_h))
    return canvas


def _audio_graph(pieces: list[tuple[float, float]], clip_start: float) -> str:
    """ffmpeg filter graph that keeps only `pieces` of input 1's audio and joins them without clicks."""
    n = len(pieces)
    fade = 0.012
    parts = ["[1:a:0]asplit=%d%s" % (n, "".join(f"[s{k}]" for k in range(n)))] if n > 1 else []
    for k, (a, b) in enumerate(pieces):
        ra, rb = a - clip_start, b - clip_start
        src = f"[s{k}]" if n > 1 else "[1:a:0]"
        parts.append(f"{src}atrim=start={ra:.4f}:end={rb:.4f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={fade},afade=t=out:st={max(0.0, rb - ra - fade):.4f}:d={fade}[a{k}]")
    parts.append("".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[aout]")
    return ";".join(parts)


def render_clip(src: str, info: VideoInfo, clip: Clip, words: list[dict], out_path: Path,
                work: Path, opts: RenderOptions, detector: FaceDetector | None, name: str,
                log=print, on_progress=None) -> Rendered:
    """Render one clip to out_path. Returns the layout that was used and how much tightening removed."""
    out_w, out_h = opts.size
    src = str(Path(src).resolve())   # the encoder runs inside the work folder, so a relative path would break
    full_dur = clip.end - clip.start
    fps = 30 if info.fps >= 29 else max(1, int(round(info.fps)))

    # which parts of the clip to keep (the whole clip unless tightening cuts something out)
    pieces = plan_segments(words, clip.start, clip.end, opts.tighten, fps)
    tightened = len(pieces) > 1 or pieces[0] != (clip.start, clip.end)
    dur = kept_seconds(pieces) if tightened else full_dur
    spans = [(max(0, int(round((a - clip.start) * fps))), max(1, int(round((b - a) * fps)))) for a, b in pieces]
    n_frames = max(1, sum(n for _, n in spans))
    if tightened:
        log(f"    tightened: {full_dur:.1f}s -> {dur:.1f}s ({len(pieces)} pieces)")

    plan = plan_reframe(src, info, clip.start, full_dur, fps, opts.size, opts.reframe, detector, log)

    use_captions = opts.captions_available and opts.caption_style != "none"
    use_hook = opts.captions_available and opts.hook and bool(clip.hook.strip())
    ass_name = f"{name}.ass"
    vf = None
    if use_captions or use_hook:
        if not use_captions:
            cw = []
        elif tightened:
            cw = words_on_cut_timeline(words, pieces)
        else:
            cw = clip_words(words, clip.start, clip.end)
        (work / ass_name).write_text(
            build_ass(cw, dur, opts.size, opts.caption_style if use_captions else "pop", opts.font,
                      hook=clip.hook if use_hook else "", design=opts.design),
            encoding="utf-8",
        )
        vf = f"ass={ass_name}"  # relative name + cwd=work avoids Windows drive-letter escaping

    frame_bytes = info.width * info.height * 3
    enc_cmd = ["ffmpeg", "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{out_w}x{out_h}", "-framerate", str(fps),
               "-i", "pipe:0", "-ss", f"{clip.start:.3f}", "-t", f"{full_dur:.3f}", "-i", src]
    if tightened and info.has_audio:
        enc_cmd += ["-filter_complex", _audio_graph(pieces, clip.start), "-map", "0:v:0", "-map", "[aout]"]
    elif tightened:
        enc_cmd += ["-map", "0:v:0"]
    else:
        enc_cmd += ["-map", "0:v:0", "-map", "1:a:0?"]
    if vf:
        enc_cmd += ["-vf", vf]
    enc_cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest",
                "-t", f"{dur:.3f}", str(out_path.resolve())]
    err_path = work / f"{name}.ffmpeg.log"
    with open(err_path, "wb") as err:
        encoder = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=err, cwd=str(work))
        last = None
        written = 0
        try:
            for (first, count), (a, _b) in zip(spans, pieces):
                decoder = subprocess.Popen(
                    ["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{count / fps + 0.5 / fps:.3f}", "-i", src,
                     "-an", "-vf", f"fps={fps}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=frame_bytes)
                try:
                    for j in range(count):
                        buf = decoder.stdout.read(frame_bytes)
                        if len(buf) == frame_bytes:
                            last = np.frombuffer(buf, np.uint8).reshape(info.height, info.width, 3)
                        elif last is None:
                            break  # decoder produced nothing
                        frame = last  # on early EOF repeat the final frame
                        i = first + j  # position on the original clip timeline, which the crop path follows
                        if plan.mode == "fit":
                            out = _compose_fit(frame, out_w, out_h)
                        else:
                            x, y = int(plan.x0[min(i, len(plan.x0) - 1)]), int(plan.y0[min(i, len(plan.y0) - 1)])
                            x = max(0, min(info.width - plan.cw, x))
                            y = max(0, min(info.height - plan.ch, y))
                            crop = frame[y:y + plan.ch, x:x + plan.cw]
                            up = out_w > plan.cw
                            out = cv2.resize(crop, (out_w, out_h),
                                             interpolation=cv2.INTER_CUBIC if up else cv2.INTER_AREA)
                        encoder.stdin.write(out.tobytes())
                        written += 1
                        if on_progress and written % 8 == 0:
                            on_progress(written / n_frames)  # may raise to cancel; the finally below cleans up
                finally:
                    decoder.stdout.close()
                    decoder.terminate()
                    decoder.wait()
                if last is None:
                    break
        except BrokenPipeError:
            pass
        finally:
            try:
                encoder.stdin.close()
            except BrokenPipeError:
                pass
            encoder.wait()
    if encoder.returncode != 0 or not out_path.exists():
        tail = err_path.read_text(errors="replace")[-800:]
        raise RuntimeError(f"ffmpeg failed while rendering {out_path.name}:\n{tail}")
    if on_progress:
        on_progress(1.0)
    return Rendered(plan.mode, round(full_dur - dur, 2) if tightened else 0.0)
