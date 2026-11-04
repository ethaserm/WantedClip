"""Build dist/FreeOpusClip-Space.zip, everything to upload to a Hugging Face Space.

Run:  python deploy/make_space_bundle.py
"""
from __future__ import annotations

import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Path(__file__).resolve().parent / "huggingface"


def build(out_dir: Path) -> Path:
    """Write the bundle folder and a zip of it next to each other; return the zip's path."""
    bundle = out_dir / "FreeOpusClip-Space"
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    for name in ("Dockerfile", "space_start.sh", "README.md"):
        shutil.copy(TEMPLATES / name, bundle / name)
    shutil.copy(ROOT / "requirements.txt", bundle / "requirements.txt")
    shutil.copytree(ROOT / "freeopusclip", bundle / "freeopusclip",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    archive = out_dir / "FreeOpusClip-Space.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(bundle.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(bundle).as_posix())
    return archive


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"
    dest.mkdir(parents=True, exist_ok=True)
    print("wrote", build(dest))
