# FreeOpusClip

A free, local alternative to Opus Clip. It takes a long video and produces short vertical clips with burned-in captions, with no monthly subscription.

## Pipeline

1. **Transcribe** with Whisper (local), producing word-level timestamps.
2. **Find highlights** by sending the transcript to a local LLM through Ollama (e.g. llama3). It returns the most engaging 30-60s segments as JSON: `[{start, end, reason, hook_score}]`.
3. **Cut clips** with ffmpeg, using those timestamps.
4. **Auto-reframe** from 16:9 to 9:16 with OpenCV or MediaPipe, tracking the speaker's face.
5. **Burn captions** with ffmpeg and ASS subtitles, styled with word-by-word highlighting.

## Build order

1. Transcription and captions (the most reusable foundation)
2. Highlight scoring via Ollama
3. Auto-reframe (the most complex part)

## Stack

Python, Whisper, Ollama, OpenCV / MediaPipe, ffmpeg. CLI first, GUI maybe later.

## Status

Planning. No code yet.
