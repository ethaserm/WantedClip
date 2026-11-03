# FreeOpusClip

A free, local alternative to [Opus Clip](https://www.opus.pro/). Give it a long video; it gives you
short vertical clips (9:16) with the speaker kept in frame, animated captions and a hook title.
No subscription, no upload: it runs on your own PC.

```
long video ──► Whisper ──► LLM picks highlights ──► face-tracking reframe ──► captions ──► clip_01.mp4 …
              (words +     (hook / flow / value /     (smooth, camera-          (word-by-word
               timings)      trend score each)          operator style)           highlight)
```

## What it copies from Opus Clip (and what it doesn't)

Built from Opus Clip's publicly described features, using open-source parts. No Opus code or
private API is used.

| Opus Clip feature | Here |
|---|---|
| AI curation / ClipAnything | An LLM reads the transcript and picks self-contained, hook-first moments. `--find "funny moments"` steers it. |
| Virality score | Each clip gets 0-100 scores for **hook, flow, value, trend** plus a combined score. Opus's real formula isn't public; the weights here (35/25/25/15) are my guess. |
| AI reframe | Follows the speaker's face with smooth panning, hard cuts when the subject jumps, and groups nearby faces. No face found? It uses a blurred "fit" layout instead (good for gameplay and screen recordings). |
| Animated captions | Word-by-word highlighted captions (3 styles) burned in with ffmpeg. |
| Hook title | A title card for the first 3 s, written by the LLM. |
| Works with no AI at all | `--llm none` uses a built-in heuristic scorer. Weaker, but zero setup. |

**Not built yet:** active-speaker detection and split-screen for 2+ people, B-roll, emoji, dubbing,
publishing/scheduling, a timeline editor (edit `highlights.json` instead, see below).

## Install (Windows)

1. Install ffmpeg, then open a **new** terminal: `winget install Gyan.FFmpeg`
2. Install Python 3.10-3.12 if you don't have it.
3. In this folder: `pip install -r requirements.txt`
4. For free local highlight picking, have [Ollama](https://ollama.com) running with any chat model
   (`ollama pull llama3.1:8b`). It auto-picks one you've already installed.

## Use

```bash
# 1. just look at which clips it would make (transcribes, picks, doesn't render)
python -m freeopusclip "C:\videos\podcast.mp4" --dry-run

# 2. render them
python -m freeopusclip "C:\videos\podcast.mp4"

# more control
python -m freeopusclip video.mp4 -n 8 --min 25 --max 50 --find "surprising facts" --caption-style green
python -m freeopusclip "https://youtu.be/..." --llm none          # URL needs: pip install yt-dlp
```

Output goes to `output/<video name>/`: `clip_01_<title>.mp4`, `highlights.json` (scores, reasons),
`transcript.json`, `clips.json`.

**Fixing a cut by hand:** open `highlights.json`, change a clip's `start` / `end` (seconds), then run
the same command again. It reuses your edited file and the cached transcript, so only rendering reruns.
(`--redo` throws the caches away.)

### Who picks the highlights (`--llm`)

| Value | Cost | Notes |
|---|---|---|
| `ollama` (default) | free, local | Needs Ollama running. Falls back to heuristics automatically if it isn't. |
| `groq`, `cerebras`, `openrouter` | free tiers | Set `GROQ_API_KEY` / `CEREBRAS_API_KEY` / `OPENROUTER_API_KEY`. Default model names may go stale: override with `--llm-model`. |
| `openai` | varies | Any OpenAI-compatible server: `--llm-base-url`, `--llm-model`, key in `OPENAI_API_KEY`. |
| `none` | free | Heuristic scorer, no AI. |

### Speed and quality

- Transcription is the slow part (cached after the first run). `--whisper-model base` is faster,
  `medium`/`large-v3` more accurate. The GPU is tried first and falls back to CPU if its libraries are
  missing (or force it with `--device cpu`).
- `--size 720x1280` renders faster than the default 1080x1920.
- Captions use the font named by `--font` (default Arial; try `Impact`).

## How it picks clips

The transcript is split into numbered lines. The LLM is shown `[id|mm:ss] text` and answers with line
**ids**; the code maps those to exact times (small local models can't be trusted to copy timestamps).
Clips always start and end on whole lines, are padded slightly, de-duplicated and ranked.

## Development

```bash
pip install pytest && python -m pytest
```

## Status

What has been verified (46 automated tests, plus manual checks on a synthetic video):

- Highlight selection, JSON parsing, caption timing/escaping, camera-path smoothing, the whole
  pipeline through real ffmpeg (clip size, audio, duration), caching and hand-edited highlights.
- Face-following on a video where a portrait photo slides across a wide frame and cuts back, using the
  Haar fallback detector. The crop stayed on the face and the captions rendered correctly.

**Not yet run for real** (the test machine couldn't reach these), so expect to report bugs:

- Actual Whisper transcription (and GPU mode), actual Ollama/Groq/etc. calls with real models.
  The LLM paths are tested with a fake model only.
- The YuNet face detector (the default; downloads a ~230 KB model on first use). Only the Haar
  fallback was exercised.
- Windows specifics (fonts, paths).

Only clip videos you have the rights to use.
