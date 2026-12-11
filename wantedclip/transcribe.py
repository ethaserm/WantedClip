"""Speech to text with word-level timestamps (faster-whisper, runs locally)."""
from __future__ import annotations

import gc
import os
import re
import sys
import threading


def _cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


_gpu_failed = False      # once the graphics card has failed in this session, don't try it again


def _cuda_usable() -> bool:
    """A graphics card that is present AND whose NVIDIA libraries load (and hasn't already failed)."""
    if _gpu_failed or not _cuda_available():
        return False
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from .cuda import preload_pip_cuda_libs
            preload_pip_cuda_libs()
            ctypes.WinDLL("cublas64_12.dll")
        except (OSError, AttributeError):
            return False
    return True


def decode_audio(path: str):
    """Any video/audio file -> 16 kHz mono float32 samples, using ffmpeg.

    faster-whisper can decode files itself, but through PyAV, and PyAV 19 removed an argument
    faster-whisper 1.2 still passes (every fresh install failed with "open() got an unexpected
    keyword argument 'metadata_errors'"). We need ffmpeg anyway, so use it directly.
    """
    import subprocess

    import numpy as np

    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
         "-f", "f32le", "-"],
        capture_output=True,
    )
    err = proc.stderr.decode("utf-8", "replace").strip()
    if proc.returncode != 0 or not proc.stdout:
        if "does not contain any stream" in err or (proc.returncode == 0 and not proc.stdout):
            raise SystemExit("This video has no audio track, so there is no speech to transcribe.")
        raise RuntimeError(f"ffmpeg couldn't read the audio from this video: {err[-300:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32)


def speech_hints(vocabulary: str = "", title: str = "") -> str:
    """Words to give the speech model so it spells names right ("Lucia", "Vice City"): the ones you typed plus the video's name.
    Kept short: the model only reads a few hundred characters of this."""
    names = re.sub(r"\s+", " ", str(vocabulary or "")).strip(" ,;")
    name = re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", re.sub(r"\[[A-Za-z0-9_-]{6,}\]", " ", str(title or "")))).strip()      # no [video id]
    if name and re.search(r"\bytdown\b|youtube media|^video from link$", name, re.I):
        name = ""                                                     # a download site's file name says nothing about the video
    parts = [p for p in (f"Names and words in this video: {names}." if names else "", f"Video: {name}." if name else "") if p]
    return " ".join(parts)[:400]


def _spoken_language(model, audio) -> str | None:
    """The language of the first half minute of sound (a code like "pt"), or None when the model is not sure or cannot say."""
    try:
        found = model.detect_language(audio)
        lang, prob = found[0], float(found[1])
    except Exception:  # noqa: BLE001 - an older model without this, or sound with nothing to hear: translate by what it hears
        return None
    return lang if lang and prob >= 0.5 else None


_loaded: dict = {"key": None, "model": None}     # the speech model stays loaded between clips: loading it takes many seconds on a laptop, and a stream project asks for it once per clip
_load_lock = threading.Lock()


def cpu_threads() -> int:
    """How many processor cores the speech model may use. Its own default is 4 whatever the computer has; a laptop without a graphics card
    does all the listening on the processor, so use its real cores (about half the "logical" ones Windows counts), at least 4.
    WANTEDCLIP_ASR_THREADS sets it by hand."""
    chosen = os.environ.get("WANTEDCLIP_ASR_THREADS", "")
    if chosen.isdigit() and int(chosen) > 0:
        return min(32, int(chosen))
    logical = os.cpu_count() or 4
    return max(4, min(12, logical // 2 if logical >= 8 else logical))


def _get_model(size: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel
    key = (WhisperModel, size, device, compute_type)
    with _load_lock:
        if _loaded["key"] == key:
            return _loaded["model"]
        _loaded.update(key=None, model=None)                       # only one model is kept, so a bigger one never sits next to the old one in memory
        gc.collect()
        model = WhisperModel(size, device=device, compute_type=compute_type, **({"cpu_threads": cpu_threads()} if device == "cpu" else {}))
        _loaded.update(key=key, model=model)
        return model


def forget_model() -> None:
    with _load_lock:
        _loaded.update(key=None, model=None)
    gc.collect()


def _run(path: str, model_size: str, language: str | None, device: str, compute_type: str, log,
         on_progress=None, hints: str = "", translate: bool = False, beam_size: int = 5):
    audio = decode_audio(path)
    if device == "cuda":
        from .cuda import preload_pip_cuda_libs
        preload_pip_cuda_libs()
    model = _get_model(model_size, device, compute_type)
    task, translated = "transcribe", False
    heard = language                                                   # the spoken language, when it is known for sure (a stream keeps it for its next clips)
    if translate:                                                      # captions in English, whatever is spoken
        spoken = language or _spoken_language(model, audio)
        heard = spoken
        if spoken != "en":
            task, translated = "translate", True
            log(f"  speech is {spoken or 'not English'}: writing the captions in English")
        language = spoken or language
    args = dict(word_timestamps=True, vad_filter=True, language=language, beam_size=beam_size)
    if translated:
        args["task"] = task
    if hints:
        args["initial_prompt"] = hints                                # steers spelling toward these names
        try:
            segments, info = model.transcribe(audio, hotwords=hints, **args)       # newer faster-whisper also boosts them
        except TypeError:
            segments, info = model.transcribe(audio, **args)
    else:
        segments, info = model.transcribe(audio, **args)
    total = float(info.duration or 0)
    words: list[dict] = []
    last_pct = -1
    for seg in segments:
        seg_words = getattr(seg, "words", None) or []
        if seg_words:
            for w in seg_words:
                text = (w.word or "").strip()
                if text:
                    words.append({"w": text, "s": round(float(w.start), 3), "e": round(float(w.end), 3)})
        else:  # no word timings: spread the words evenly across the segment
            toks = (seg.text or "").split()
            span = (seg.end - seg.start) / max(1, len(toks))
            for i, tok in enumerate(toks):
                words.append({"w": tok, "s": round(seg.start + i * span, 3),
                              "e": round(seg.start + (i + 1) * span, 3)})
        if total:
            if on_progress:
                on_progress(min(seg.end, total) / total)
            pct = int(100 * min(seg.end, total) / total)
            if pct // 10 != last_pct // 10:
                log(f"  transcribing... {pct}%")
                last_pct = pct
    if not heard and float(getattr(info, "language_probability", 0) or 0) >= 0.7:
        heard = info.language
    return {"language": "en" if translated else info.language, "duration": total, "model": model_size, "words": words, "heard": heard or "",
            **({"spoken": info.language} if translated else {})}


def transcribe(path: str, model_size: str = "small", language: str | None = None,
               device: str = "auto", log=print, on_progress=None, hints: str = "", translate: bool = False, beam_size: int = 5) -> dict:
    """Return {"language", "duration", "model", "words": [{"w","s","e"}, ...]}. translate: write English whatever is spoken (free, on this computer)."""
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        raise SystemExit("faster-whisper is not installed. Run:  pip install faster-whisper")

    attempts: list[tuple[str, str]] = []
    if device in ("auto", "cuda") and _cuda_usable():
        attempts.append(("cuda", "float16"))
    elif device == "cuda":
        log("  (no CUDA GPU found, using CPU)")
    attempts.append(("cpu", "int8"))

    for dev, compute in attempts:
        try:
            log(f"Transcribing with Whisper '{model_size}' on {dev} (first run downloads the model)...")
            return _run(path, model_size, language, dev, compute, log, on_progress, hints, **({"translate": True} if translate else {}), **({"beam_size": beam_size} if beam_size != 5 else {}))
        except Exception as e:  # noqa: BLE001
            if dev == "cuda":
                global _gpu_failed
                _gpu_failed = True
                forget_model()
                log(f"  GPU transcription failed ({e}); falling back to CPU. Use --device cpu to skip this.")
                continue
            text = f"{type(e).__name__}: {e}"
            hint = ""
            if re.search(r"connect|proxy|ssl|certificate|resolve|timed? ?out|huggingface|offline|403|404",
                         text, re.I):
                hint = ("\nThe first run downloads the Whisper model from huggingface.co. Check your internet "
                        "connection, VPN/proxy and antivirus, then try again "
                        "(a smaller speech model is a smaller download).")
            raise SystemExit(f"Transcription failed: {text}{hint}") from e
    raise RuntimeError("transcription failed")  # pragma: no cover
