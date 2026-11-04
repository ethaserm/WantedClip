"""Build colab/FreeOpusClip.ipynb.  Run:  python colab/build_notebook.py

The notebook carries its own copy of the app's code (as a compressed blob in the setup cell), so a
person only has to upload one file to Colab: no GitHub access, no zip uploads.
"""
from __future__ import annotations

import base64
import io
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "FreeOpusClip.ipynb"


def code_blob() -> str:
    """The engine's python files (not the desktop app's UI), zipped and base64'd."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted((ROOT / "freeopusclip").glob("*.py")):
            z.write(f, f"freeopusclip/{f.name}")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return "\n".join(b64[i:i + 100] for i in range(0, len(b64), 100))


def version() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True).stdout.strip() or "dev"
    except OSError:
        return "dev"


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(True)}


def code(text: str, form: bool = True) -> dict:
    meta = {"cellView": "form"} if form else {}
    return {"cell_type": "code", "metadata": meta, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(True)}


SETUP = '''
#@title 1. Set up (press play, takes about 2 minutes) { display-mode: "form" }
import base64, io, shutil, subprocess, sys, zipfile
from pathlib import Path

BASE = Path("/content") if Path("/content").exists() else Path.cwd()

def _sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True)

print("Installing the speech and video tools (about 1-2 minutes)...")
r = _sh(sys.executable, "-m", "pip", "install", "-q", "faster-whisper", "yt-dlp", "opencv-python-headless<5")
if r.returncode != 0:
    print(r.stderr[-1500:])
_sh("apt-get", "-qq", "update")
_sh("apt-get", "-qq", "-y", "install", "fonts-liberation")  # caption font that looks like Arial

_CODE = """
__CODE__
"""
code_dir = BASE / "_freeopusclip"
zipfile.ZipFile(io.BytesIO(base64.b64decode("".join(_CODE.split())))).extractall(code_dir)
sys.path.insert(0, str(code_dir))

print()
print("ffmpeg :", "ready" if shutil.which("ffmpeg") else "MISSING - run: !apt-get install -y ffmpeg")
try:
    gpu = _sh("nvidia-smi", "-L").stdout.strip()
except OSError:
    gpu = ""
print("graphics card:", gpu.split(" (UUID")[0] if gpu else
      "none found. It will still work, just slower. (Runtime > Change runtime type > T4 GPU)")
print("\\nSet up done. Go on to step 2.")
'''

PICK = '''
#@title 2. Choose your video { display-mode: "form" }
how = "Upload a file" #@param ["Upload a file", "Paste a link", "Google Drive file"]
link = "" #@param {type:"string"}
drive_path = "" #@param {type:"string"}
#@markdown **Upload a file**: press play and click "Choose files" (most reliable).
#@markdown **Paste a link**: put the link above. YouTube often blocks Colab, so if it fails, upload instead.
#@markdown **Google Drive file**: type the path inside My Drive, like `Videos/talk.mp4` (best for very big files).

from freeopusclip import colab
video = colab.get_video(how, link, drive_path, dest=str(BASE / "videos"))
print("\\nUsing:", video)
'''

RUN = '''
#@title 3. Find the best clips and export them { display-mode: "form" }
clips = 5 #@param {type:"slider", min:1, max:15, step:1}
length = "Up to 60 seconds" #@param ["Under 30 seconds", "Up to 60 seconds", "60 to 90 seconds", "Up to 3 minutes"]
topic = "" #@param {type:"string"}
ai = "Basic (no AI)" #@param ["Basic (no AI)", "Groq (free key)"]
groq_key = "" #@param {type:"string"}
speech = "small" #@param ["base", "small", "medium", "large-v3"]
use_gpu = True #@param {type:"boolean"}
language = "" #@param {type:"string"}
caption_style = "pop" #@param ["pop", "green", "minimal", "none"]
framing = "auto" #@param ["auto", "face", "center", "fit"]
hook_title = True #@param {type:"boolean"}
quality = "720" #@param ["720", "1080"]
#@markdown **topic**: what to look for, like "funny moments" or "money advice" (needs the Groq option).
#@markdown **groq_key**: a free key from console.groq.com. Don't share this notebook with the key typed in.
#@markdown **language**: leave blank to auto-detect, or a code like `en`, `es`, `fr`.
#@markdown **use_gpu**: untick this if Colab says "Your session crashed" (then it uses the slower processor).

from freeopusclip import colab
session = colab.analyze(
    video, str(BASE / "output"), clips=clips, length=length, find=topic, whisper=speech, language=language,
    ai=ai, groq_key=groq_key, caption_style=caption_style, reframe=framing, hook=hook_title, res=quality,
    use_gpu=use_gpu)
session.export()
session.show()
print("\\nDone! Scroll up to watch your clips, or run step 5 to download them all.")
'''

TRIM = '''
#@title 4. (Optional) Change where a clip starts and ends { display-mode: "form" }
clip_number = 1 #@param {type:"integer"}
start = "0:00" #@param {type:"string"}
end = "0:30" #@param {type:"string"}
#@markdown Times look like `1:23` or `83.5`. Run this cell again for other clips.

session.trim(clip_number, start, end)
session.show(only=[clip_number - 1])
'''

DOWNLOAD = '''
#@title 5. Download all your clips { display-mode: "form" }
session.download()
'''

INTRO = """
# FreeOpusClip on Colab

Turn a long video into short vertical clips with captions. Free, and nothing to install on your computer.

**How to use it**
1. **Runtime menu > Change runtime type > T4 GPU > Save.** (The free graphics card makes it much faster.)
2. Press the **play** button on each step below, **one at a time, top to bottom**. Wait for each to finish.
3. Step 5 downloads a zip of your clips.

**Good to know**
- Colab is a free Google service. Your video is uploaded to Google's servers while you use it.
- Sessions shut down when idle, and everything in them disappears. Download your clips before you leave.
- Each new session needs step 1 again (about 2 minutes).
"""

HELP = """
## If something goes wrong
- **Colab shows a "Restart session" button after step 1**: click it, then run step 1 again (it's quick the second time).
- **"Your session crashed"** during step 3: untick `use_gpu` in step 3 and run it again.
- **Red error text**: copy it and send it to whoever is helping you.
- **"No speech found"**: the video has no talking, or the wrong language was picked. Fill in `language`.
- **Link download fails**: download the video yourself and use *Upload a file* in step 2.
- **Slow or "no graphics card"**: Runtime > Change runtime type > T4 GPU, then run step 1 again.
- **Clips look wrong**: try `framing` = `fit` (whole video on a blurred background) or `center`.
"""


def build() -> dict:
    sha = version()
    return {
        "cells": [md(INTRO + f"\n<sub>FreeOpusClip build {sha}</sub>"),
                  code(SETUP.replace("__CODE__", code_blob())), code(PICK), code(RUN), code(TRIM),
                  code(DOWNLOAD), md(HELP)],
        "metadata": {
            "colab": {"provenance": [], "name": "FreeOpusClip.ipynb"},
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
            "accelerator": "GPU",
        },
        "nbformat": 4, "nbformat_minor": 0,
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=1), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")
