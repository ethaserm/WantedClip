"""Speech to text with word-level timestamps (faster-whisper, runs locally)."""
from __future__ import annotations


def _cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _run(path: str, model_size: str, language: str | None, device: str, compute_type: str, log,
         on_progress=None):
    from faster_whisper import WhisperModel

    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, info = model.transcribe(
        path, word_timestamps=True, vad_filter=True, language=language, beam_size=5
    )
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
    return {"language": info.language, "duration": total, "model": model_size, "words": words}


def transcribe(path: str, model_size: str = "small", language: str | None = None,
               device: str = "auto", log=print, on_progress=None) -> dict:
    """Return {"language", "duration", "model", "words": [{"w","s","e"}, ...]}."""
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        raise SystemExit("faster-whisper is not installed. Run:  pip install faster-whisper")

    attempts: list[tuple[str, str]] = []
    if device in ("auto", "cuda") and _cuda_available():
        attempts.append(("cuda", "float16"))
    elif device == "cuda":
        log("  (no CUDA GPU found, using CPU)")
    attempts.append(("cpu", "int8"))

    for dev, compute in attempts:
        try:
            log(f"Transcribing with Whisper '{model_size}' on {dev} (first run downloads the model)...")
            return _run(path, model_size, language, dev, compute, log, on_progress)
        except Exception as e:  # noqa: BLE001
            if dev == "cuda":
                log(f"  GPU transcription failed ({e}); falling back to CPU. Use --device cpu to skip this.")
                continue
            raise SystemExit(
                f"Transcription failed: {type(e).__name__}: {e}\n"
                "The first run downloads the Whisper model from huggingface.co. If that is the problem, "
                "check your internet connection, VPN/proxy and antivirus, then try again "
                "(--whisper-model base is a smaller download).") from e
    raise RuntimeError("transcription failed")  # pragma: no cover
