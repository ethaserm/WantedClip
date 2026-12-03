---
description: Scan WantedClip for security holes with Strix (open-source AI pentester). Runs on the owner's own PC, against the owner's own app only.
argument-hint: "[quick | app | deep | setup]"
---

Use Strix (https://github.com/usestrix/strix) to look for vulnerabilities in WantedClip. Only ever point it at the owner's OWN code and the owner's OWN locally running copy (http://127.0.0.1:8795). Never at anyone else's site, and never at the live Supabase project.

What Strix needs (it cannot run in the cloud session; run it on the owner's Windows PC):
- Docker Desktop, running.
- Python 3.12+ and Strix: `pipx install strix-agent` (or `pip install strix-agent`).
- An AI key. Set `STRIX_LLM` and `LLM_API_KEY` first (any provider Strix supports; a free OpenRouter or Groq key can work).
- Turn off its anonymous usage stats first: `$env:STRIX_TELEMETRY = "0"` (PowerShell).

Argument `$ARGUMENTS`:

- `setup` (or Strix is not installed): tell the owner, in plain short steps, how to install the three things above, and stop. Do not paste secrets anywhere.
- `quick` (default): read the code only, no running app needed:
  `strix -n -m quick --target ./ --instruction "Whitebox review of WantedClip. Focus on the local web server in wantedclip/gui/server.py (auth token, path traversal, command injection into ffmpeg/yt-dlp, SSRF in URL downloads, unsafe file writes), the accounts code in wantedclip/account.py and supabase/schema.sql (can a normal user become admin, read other people's rows, or dodge a switch-off?), licence/watermark handling, and the updater (wantedclip/updater.py: is the downloaded file checked?)."`
- `app`: start WantedClip first (`Start WantedClip.bat`), then scan the running copy and the code together:
  `strix -n -m standard --target ./ --target http://127.0.0.1:8795 --instruction "Local app. The page URL carries a per-run token. Test the /api/* endpoints with and without it, from another origin (CSRF / DNS rebinding), and with hostile file names and URLs."`
- `deep`: same as `app` with `-m deep`. Warn the owner it is slow and uses a lot of AI tokens.

After the run:
1. Read the report in `strix_runs/<run-name>`.
2. For each finding, say in plain words: what it is, how bad (high / medium / low), and whether it is real for a local desktop app.
3. Fix the real ones in small commits and add a test for each. Do not "fix" things that are not real; say why.
4. Never commit `strix_runs/` (it can hold tokens and the owner's data). Add it to `.gitignore` if it is not there.
