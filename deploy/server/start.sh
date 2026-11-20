#!/usr/bin/env bash
# What the server runs: look for a newer yt-dlp (YouTube changes all the time), then start the app. Docker starts it again if it ever stops.
set -u
python -m wantedclip.ytupdate || true
exec python -m wantedclip.gui --no-browser --port 8795
