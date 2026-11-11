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


def embedded_files() -> list[Path]:
    """Everything the app needs at run time: the engine, the app server, and its web pages."""
    pkg = ROOT / "freeopusclip"
    files = sorted(pkg.glob("*.py")) + sorted((pkg / "gui").glob("*.py")) + sorted((pkg / "gui" / "static").glob("*"))
    return [f for f in files if f.is_file()]


def code_blob() -> str:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in embedded_files():
            z.write(f, f.relative_to(ROOT).as_posix())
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


INTRO = """
# FreeOpusClip on Colab

Turn a long video into short vertical clips with captions. Free, and nothing to install on your computer.
Colab does the heavy work on a free Google graphics card; **you use the normal app in your browser.**

**How to use it**
1. **Runtime menu > Change runtime type > T4 GPU > Save.**
2. Press the **play** button on **step 1** and wait until it says "Set up done." (about 3 minutes).
3. (Optional) Press play on **step 1b** to add the **Today** tab or a YouTube login. Then press the **play** button on **step 2**. After a few seconds it shows a **link** and a **password**.
4. Click the link (it opens in a new tab), type the password, and use the app. Drop in a video or paste a link.

**Good to know**
- **Keep this Colab tab open and your laptop awake** while you use the app. If it sleeps, Colab disconnects.
- Everything is deleted when the session ends, so **download your clips** in the app before you leave.
- Your video is uploaded to Google's servers while you use it.
- Uploading a file through the link is limited to about 95 MB. For bigger videos, **paste a YouTube link** in the app instead.
- Each new session needs step 1 again.
"""

SETUP = '''
#@title 1. Set up (press play, takes about 3 minutes) { display-mode: "form" }
import base64, io, shutil, subprocess, sys, zipfile
from pathlib import Path

BASE = Path("/content") if Path("/content").exists() else Path.cwd()

def _sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True)

print("Installing the speech and video tools (about 2-3 minutes)...")
r = _sh(sys.executable, "-m", "pip", "install", "-q", "faster-whisper", "yt-dlp[default]", "opencv-python-headless<5",
        "nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*")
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
try:
    from freeopusclip.cuda import preload_pip_cuda_libs
    preload_pip_cuda_libs()
    import ctranslate2
    print("speech recognition can use the graphics card:",
          "yes" if ctranslate2.get_cuda_device_count() > 0 else "NO (it will use the slower processor)")
except Exception as e:  # noqa: BLE001
    print("graphics card check failed:", e)
print("\\nSet up done. Go on to step 2.")
'''

ADDONS = '''
#@title 1b. (Optional) Add the Today tab or a YouTube login { display-mode: "form" }
#@markdown Run this **before step 2**, only if you have an add-on zip (like `today-installer.zip`) or a `cookies.txt` file.
#@markdown Press play, then click **Choose files** and pick them. You can pick both. Zips are unpacked into the app, and a
#@markdown `cookies.txt` becomes the YouTube login for the Downloader. Everything here is deleted when the session ends,
#@markdown so run this each time. YouTube often blocks Colab, so lookups may fail without a `cookies.txt`.

from freeopusclip import colab
colab.install_addons(str(BASE / "freeopusclip_data"))
'''

APP = '''
#@title 2. Open the app (press play, then use the link it shows) { display-mode: "form" }
open_with = "Cloudflare link (recommended)" #@param ["Cloudflare link (recommended)", "Colab's own link"]
speech = "small" #@param ["base", "small", "medium", "large-v3"]
groq_key = "" #@param {type:"string"}
tabs = True #@param {type:"boolean"}
save_in_google_drive = True #@param {type:"boolean"}
keep_original_videos = False #@param {type:"boolean"}
#@markdown **open_with**: how the link is made. If one doesn't work, try the other.
#@markdown **speech**: speech-recognition model. `small` is a good balance on the free graphics card.
#@markdown **tabs**: show the **Downloader** tab (save videos from a link) and any add-on tabs you added in step 1b, like **Today**.
#@markdown **save_in_google_drive**: keep your projects, finished clips, settings and add-ons in a `FreeOpusClip` folder in your Google Drive, so they are still there next time. Google asks you to allow it the first time.
#@markdown **keep_original_videos**: also keep the big videos you put in. Leave this OFF to use much less Drive space (finished clips still work; you just can't change a clip's start/end later without putting the video in again).
#@markdown **groq_key**: optional free key from console.groq.com that turns on the AI clip picker. **Better: save it once in Colab Secrets** (the key icon on the left, name `GROQ_API_KEY`, switch on Notebook access) and leave this box empty. Then it works every time. Don't share this notebook with a key typed in.
#@markdown
#@markdown **This step keeps running while you use the app. That is normal.** Press the stop button on it to turn the app off.

from freeopusclip import colab
colab.serve_app(open_with, whisper=speech, groq_key=groq_key, home=str(BASE / "freeopusclip_data"), tabs=tabs,
                 save_in_drive=save_in_google_drive, keep_originals=keep_original_videos)
'''

ALT = """
---
## Optional: use this notebook instead of the app
If you'd rather not use the app, these steps do the same job right here in the notebook.
Run **step 1** above first, then these in order. You don't need them if you use the app.
"""

PICK = '''
#@title A. Choose your video { display-mode: "form" }
how = "Upload a file" #@param ["Upload a file", "Paste a link", "Google Drive file"]
link = "" #@param {type:"string"}
drive_path = "" #@param {type:"string"}
#@markdown **Upload a file**: press play and click "Choose files".
#@markdown **Paste a link**: put the link above. YouTube sometimes blocks Colab, so if it fails, upload instead.
#@markdown **Google Drive file**: type the path inside My Drive, like `Videos/talk.mp4` (best for very big files).

from freeopusclip import colab
video = colab.get_video(how, link, drive_path, dest=str(BASE / "videos"))
print("\\nUsing:", video)
'''

RUN = '''
#@title B. Find the best clips and export them { display-mode: "form" }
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
#@markdown **groq_key**: a free key from console.groq.com, or save it once in Colab Secrets as `GROQ_API_KEY` and leave this empty.
#@markdown **language**: leave blank to auto-detect, or a code like `en`, `es`, `fr`.
#@markdown **use_gpu**: untick this if Colab says "Your session crashed" (then it uses the slower processor).

from freeopusclip import colab
session = colab.analyze(
    video, str(BASE / "output"), clips=clips, length=length, find=topic, whisper=speech, language=language,
    ai=ai, groq_key=groq_key, caption_style=caption_style, reframe=framing, hook=hook_title, res=quality,
    use_gpu=use_gpu)
session.export()
session.show()
print("\\nDone! Scroll up to watch your clips, or run step D to download them all.")
'''

TRIM = '''
#@title C. (Optional) Change where a clip starts and ends { display-mode: "form" }
clip_number = 1 #@param {type:"integer"}
start = "0:00" #@param {type:"string"}
end = "0:30" #@param {type:"string"}
#@markdown Times look like `1:23` or `83.5`. Run this cell again for other clips.

session.trim(clip_number, start, end)
session.show(only=[clip_number - 1])
'''

DOWNLOAD = '''
#@title D. Download all your clips { display-mode: "form" }
session.download()
'''

HELP = """
## If something goes wrong
- **The link in step 2 doesn't open or shows an error**: press stop on step 2, switch `open_with` to the other choice, and press play again.
- **Colab shows a "Restart session" button after step 1**: click it, then run step 1 again (it's quick the second time).
- **"Your session crashed"** while processing: in the app, nothing to change; in the notebook way untick `use_gpu`.
- **It stops working after a while**: Colab disconnects when the laptop sleeps or the tab is closed. Run step 1 and step 2 again.
- **Red error text**: copy it and send it to whoever is helping you.
"""


def build() -> dict:
    sha = version()
    return {
        "cells": [md(INTRO + f"\n<sub>FreeOpusClip build {sha}</sub>"),
                  code(SETUP.replace("__CODE__", code_blob())), code(ADDONS), code(APP),
                  md(ALT), code(PICK), code(RUN), code(TRIM), code(DOWNLOAD), md(HELP)],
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
