#!/bin/sh
# Mac / Linux launcher: ./start.sh
cd "$(dirname "$0")" || exit 1
python3 -c "import faster_whisper, cv2" 2>/dev/null || python3 -m pip install -r requirements.txt
exec python3 -m freeopusclip.gui
