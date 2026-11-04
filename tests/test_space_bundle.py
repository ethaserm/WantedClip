"""The Hugging Face bundle: right files, consistent settings, and it really starts like the container will."""
import importlib.util
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("make_space_bundle", ROOT / "deploy" / "make_space_bundle.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path_factory.mktemp("space")
    archive = mod.build(out)
    return out / "FreeOpusClip-Space", archive


def test_bundle_has_everything_a_space_needs(bundle):
    folder, archive = bundle
    for name in ("Dockerfile", "README.md", "requirements.txt", "space_start.sh"):
        assert (folder / name).is_file(), name
    names = zipfile.ZipFile(archive).namelist()
    for needed in ("freeopusclip/gui/server.py", "freeopusclip/gui/static/index.html",
                   "freeopusclip/gui/static/login.html", "freeopusclip/gui/static/app.js",
                   "freeopusclip/gui/static/style.css", "freeopusclip/colab.py"):
        assert needed in names, needed
    assert not any("__pycache__" in n or n.endswith(".pyc") or n.startswith("tests/") for n in names)


def test_port_and_settings_agree_everywhere(bundle):
    folder, _ = bundle
    readme = (folder / "README.md").read_text(encoding="utf-8")
    front = readme.split("---")[1]
    assert "sdk: docker" in front and "app_port: 7860" in front
    assert (folder / "README.md").read_text().startswith("---\n")
    docker = (folder / "Dockerfile").read_text()
    assert "EXPOSE 7860" in docker and 'CMD ["bash", "space_start.sh"]' in docker
    assert "USER user" in docker and "useradd -m -u 1000 user" in docker       # Spaces run as user 1000
    start = (folder / "space_start.sh").read_text()
    assert "--host 0.0.0.0" in start and "--port 7860" in start


def test_requirements_cover_what_the_site_imports(bundle):
    folder, _ = bundle
    req = (folder / "requirements.txt").read_text().lower()
    for pkg in ("faster-whisper", "opencv-python-headless", "numpy", "yt-dlp"):
        assert pkg in req


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_bundle_refuses_to_start_without_a_password(bundle, tmp_path):
    folder, _ = bundle
    env = {k: v for k, v in os.environ.items() if k != "APP_PASSWORD"}
    r = subprocess.run([sys.executable, "-m", "freeopusclip.gui", "--host", "0.0.0.0", "--port", str(free_port())],
                       cwd=folder, env={**env, "PYTHONPATH": str(folder), "FREEOPUSCLIP_HOME": str(tmp_path)},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "APP_PASSWORD" in (r.stdout + r.stderr)


def test_bundle_starts_like_the_container_and_shows_the_login_page(bundle, tmp_path):
    folder, _ = bundle
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "freeopusclip.gui", "--host", "0.0.0.0", "--port", str(port), "--no-browser"],
        cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env={**os.environ, "PYTHONPATH": str(folder), "APP_PASSWORD": "pw", "FREEOPUSCLIP_HOME": str(tmp_path)})
    try:
        page = None
        for _ in range(100):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{port}/", headers={"Host": "me-freeopusclip.hf.space"})
                page = urllib.request.urlopen(req, timeout=2).read().decode()
                break
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.2)
        assert page and "Sign in" in page, "server didn't come up"
        # the health check a host would use: the front page answers 200 with no login
        assert urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=2).read() == b"freeopusclip"
    finally:
        proc.terminate()
        out = proc.communicate(timeout=10)[0]
    assert "password protected" in out
    assert re.search(r"running at", out)
