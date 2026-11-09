"""The Colab notebook: helper logic, the generated notebook, and a dry run of its cells."""
import base64
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest
from conftest import make_words

from freeopusclip import colab, pipeline
from freeopusclip.media import probe

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """serve_app sets environment variables for the app; don't let them leak into other tests."""
    for name in ("FREEOPUSCLIP_DEFAULT_RES", "FREEOPUSCLIP_DEFAULT_WHISPER", "GROQ_API_KEY"):
        monkeypatch.setenv(name, "")  # (delenv records nothing to undo when the variable is absent)


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    f = tmp_path_factory.mktemp("vid") / "talk.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=24",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=24",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True)
    return f


@pytest.fixture
def fake_whisper(monkeypatch):
    monkeypatch.setattr(pipeline, "transcribe", lambda *a, **k: {
        "language": "en", "duration": 24.0, "model": "small", "words": make_words(23)})


# ---------------------------------------------------------------- helpers

@pytest.mark.parametrize("text,expected", [("83.5", 83.5), (83, 83.0), ("1:23", 83.0), ("1:23.5", 83.5),
                                           ("1:02:03", 3723.0), ("  0:05 ", 5.0)])
def test_parse_clock(text, expected):
    assert colab.parse_clock(text) == expected


@pytest.mark.parametrize("bad", ["abc", "1:2:3:4", "-5", "", "1:xx"])
def test_parse_clock_rejects_nonsense(bad):
    with pytest.raises(SystemExit, match="isn't a time"):
        colab.parse_clock(bad)


def test_asking_for_groq_without_a_key_is_explained(video, tmp_path):
    with pytest.raises(SystemExit, match="Groq key"):
        colab.analyze(str(video), str(tmp_path / "o"), ai="Groq (free key)", groq_key="  ")


def test_pasting_an_empty_link_is_explained(tmp_path):
    with pytest.raises(SystemExit, match="Paste a video link"):
        colab.get_video("Paste a link", "  ", dest=str(tmp_path))


def test_session_analyze_export_trim_zip(video, tmp_path, fake_whisper):
    s = colab.analyze(str(video), str(tmp_path / "out"), clips=2, length="Under 30 seconds",
                      reframe="center", res="720", log=lambda *_: None)
    assert s.clips and all(10 <= c.duration <= 31 for c in s.clips)
    s.export()
    first = s.path(0)
    info = probe(str(first))
    assert (info.width, info.height) == (720, 1280) and info.has_audio

    s.trim(1, "0:02", "0:09.5")
    assert abs(probe(str(s.path(0))).duration - 7.5) < 0.4
    with pytest.raises(SystemExit, match="at least 3"):
        s.trim(1, "0:02", "0:03")
    with pytest.raises(SystemExit, match="no clip #9"):
        s.trim(9, "0:02", "0:09")

    z = zipfile.ZipFile(s.zip())
    assert sorted(z.namelist()) == sorted(s.files.values()) and len(z.namelist()) == len(s.clips)


# ---------------------------------------------------------------- the generated notebook

@pytest.fixture(scope="module")
def notebook():
    spec = importlib.util.spec_from_file_location("build_notebook", ROOT / "colab" / "build_notebook.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build()


def code_cells(nb):
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]


def test_notebook_is_valid_and_every_cell_compiles(notebook):
    assert notebook["nbformat"] == 4 and len(code_cells(notebook)) == 7
    for i, src in enumerate(code_cells(notebook), 1):
        compile(src, f"cell{i}", "exec")                   # no syntax errors, no stray magics
        assert not any(line.lstrip().startswith(("!", "%")) for line in src.splitlines())
    json.dumps(notebook)


def test_embedded_code_is_self_contained(notebook, tmp_path):
    blob = next(s for s in code_cells(notebook) if "_CODE" in s)
    b64 = blob.split('_CODE = """')[1].split('"""')[0]
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode("".join(b64.split()))))
    names = z.namelist()
    for needed in ("freeopusclip/colab.py", "freeopusclip/presets.py", "freeopusclip/cuda.py",
                   "freeopusclip/gui/server.py", "freeopusclip/gui/static/index.html",
                   "freeopusclip/gui/static/login.html", "freeopusclip/gui/static/app.js",
                   "freeopusclip/gui/static/style.css"):
        assert needed in names, needed
    z.extractall(tmp_path)
    r = subprocess.run([sys.executable, "-I", "-c",
                        f"import sys; sys.path.insert(0, {str(tmp_path)!r}); "
                        "import freeopusclip.colab as c, freeopusclip.gui.server as s; print(s.STATIC)"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert str(tmp_path) in r.stdout                        # imported the embedded copy, not the repo
    assert (tmp_path / "freeopusclip" / "gui" / "static" / "login.html").is_file()


def test_notebook_cells_run_in_order(notebook, video, tmp_path, monkeypatch, fake_whisper):
    """Run the cells the way Colab would, with Colab's own bits (pip, upload, download) stubbed."""
    pytest.importorskip("IPython")
    monkeypatch.chdir(tmp_path)

    real_run = subprocess.run

    def fake_run(cmd, *a, **k):
        if cmd[0] in ("apt-get", "nvidia-smi") or "pip" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(colab, "get_video", lambda *a, **k: str(video))
    served = []
    monkeypatch.setattr(colab, "serve_app", lambda *a, **k: served.append((a, k)))
    downloads = []
    google = types.ModuleType("google")
    gc = types.ModuleType("google.colab")
    gc.files = types.SimpleNamespace(download=downloads.append)
    google.colab = gc
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.colab", gc)

    cells = code_cells(notebook)
    setup, app, pick, run, trim, download = cells
    run = (run.replace('clips = 5', 'clips = 1').replace('"Up to 60 seconds" #@param', '"Under 30 seconds" #@param')
           .replace('framing = "auto"', 'framing = "center"'))
    ns = {}
    for src in (setup, app, pick, run, trim, download):
        exec(compile(src, "<cell>", "exec"), ns)

    assert len(served) == 1 and served[0][0][0].startswith("Cloudflare") and served[0][1]["whisper"] == "small"
    session = ns["session"]
    assert session.files and session.path(0).is_file()
    assert len(downloads) == 1 and Path(downloads[0]).suffix == ".zip" and Path(downloads[0]).is_file()


def test_committed_notebook_matches_the_current_code():
    """If this fails, the code changed but the notebook wasn't rebuilt: python colab/build_notebook.py"""
    spec = importlib.util.spec_from_file_location("build_notebook", ROOT / "colab" / "build_notebook.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    committed = json.loads((ROOT / "colab" / "FreeOpusClip.ipynb").read_text(encoding="utf-8"))
    blob = next(s for s in code_cells(committed) if "_CODE" in s)
    b64 = blob.split('_CODE = """')[1].split('"""')[0]
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode("".join(b64.split()))))
    current = builder.embedded_files()
    assert sorted(z.namelist()) == sorted(f.relative_to(ROOT).as_posix() for f in current)
    for f in current:
        assert z.read(f.relative_to(ROOT).as_posix()) == f.read_bytes(), f"{f.name} changed; rebuild the notebook"


# ---------------------------------------------------------------- the app inside Colab

def test_serve_app_gives_a_working_password_protected_site(tmp_path, monkeypatch):
    handle = colab.serve_app("No link (testing)", port=18865, home=str(tmp_path / "data"), block=False)
    try:
        import http.client
        assert len(handle.password) == 8 and handle.url.startswith("http://127.0.0.1:")
        conn = http.client.HTTPConnection("127.0.0.1", handle.port, timeout=5)
        conn.request("GET", "/", headers={"Host": "anything.trycloudflare.com"})
        r = conn.getresponse()
        assert r.status == 200 and b"Sign in" in r.read()                       # login page for visitors
        conn = http.client.HTTPConnection("127.0.0.1", handle.port, timeout=5)
        conn.request("POST", "/login", body=json.dumps({"password": handle.password}),
                     headers={"Content-Type": "application/json", "Host": "anything.trycloudflare.com"})
        assert conn.getresponse().status == 200
        assert os.environ["FREEOPUSCLIP_DEFAULT_RES"] == "720"
    finally:
        handle.stop()


def test_serve_app_finds_another_port_if_one_is_busy(tmp_path):
    a = colab.serve_app("No link (testing)", port=18880, home=str(tmp_path / "a"), block=False)
    b = colab.serve_app("No link (testing)", port=18880, home=str(tmp_path / "b"), block=False)
    try:
        assert a.port != b.port
    finally:
        a.stop()
        b.stop()


def test_groq_key_typed_in_the_notebook_becomes_the_default(tmp_path, monkeypatch):
    h = colab.serve_app("No link (testing)", port=18890, home=str(tmp_path / "d"), groq_key=" gsk_abc ", block=False)
    try:
        assert os.environ["GROQ_API_KEY"] == "gsk_abc"
    finally:
        h.stop()


def test_cloudflare_tunnel_link_is_picked_out_of_its_output(tmp_path):
    fake = tmp_path / "cloudflared"
    fake.write_text("#!/bin/sh\necho 'INF Requesting new quick Tunnel'\n"
                    "echo 'INF |  https://funny-purple-cats-1234.trycloudflare.com  |'\nsleep 30\n")
    fake.chmod(0o755)
    url, proc = colab.start_cloudflare_tunnel(1234, fake, timeout=10)
    try:
        assert url == "https://funny-purple-cats-1234.trycloudflare.com"
    finally:
        proc.terminate()


def test_cloudflare_tunnel_failure_is_reported(tmp_path):
    fake = tmp_path / "cloudflared"
    fake.write_text("#!/bin/sh\necho 'ERR could not reach the edge'\nexit 1\n")
    fake.chmod(0o755)
    with pytest.raises(RuntimeError, match="no link appeared"):
        colab.start_cloudflare_tunnel(1234, fake, timeout=5)


def test_cloudflare_mode_caps_uploads_under_its_own_100mb_limit(tmp_path):
    fake = tmp_path / "cloudflared"
    fake.write_text("#!/bin/sh\necho 'https://abc-def.trycloudflare.com'\nsleep 30\n")
    fake.chmod(0o755)
    h = colab.serve_app("Cloudflare link (recommended)", port=18900, home=str(tmp_path / "d"), block=False,
                        cloudflared=str(fake))
    try:
        assert h.url == "https://abc-def.trycloudflare.com"
        assert h.app.max_upload == 95 * 1024 * 1024
    finally:
        h.stop()


# ---------------------------------------------------------------- Groq key from Colab Secrets

def fake_secrets(monkeypatch, values=None, boom=None):
    """Pretend google.colab.userdata holds `values` (or raises `boom`)."""
    def get(name):
        if boom:
            raise boom
        if name not in (values or {}):
            raise KeyError(name)
        return values[name]
    google = types.ModuleType("google")
    gc = types.ModuleType("google.colab")
    gc.userdata = types.SimpleNamespace(get=get)
    google.colab = gc
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.colab", gc)


def test_saved_colab_secret_is_used_when_the_box_is_empty(tmp_path, monkeypatch):
    fake_secrets(monkeypatch, {"GROQ_API_KEY": " gsk_saved "})
    h = colab.serve_app("No link", port=18910, home=str(tmp_path / "d"), groq_key="", block=False, log=lambda *_: None)
    try:
        assert os.environ["GROQ_API_KEY"] == "gsk_saved"
    finally:
        h.stop()


def test_a_key_typed_in_the_box_wins_over_the_saved_one(tmp_path, monkeypatch):
    fake_secrets(monkeypatch, {"GROQ_API_KEY": "gsk_saved"})
    h = colab.serve_app("No link", port=18920, home=str(tmp_path / "d"), groq_key="gsk_typed", block=False,
                        log=lambda *_: None)
    try:
        assert os.environ["GROQ_API_KEY"] == "gsk_typed"
    finally:
        h.stop()


@pytest.mark.parametrize("problem", [KeyError("GROQ_API_KEY"), PermissionError("notebook access is off")])
def test_missing_or_blocked_secret_is_not_an_error(tmp_path, monkeypatch, problem):
    fake_secrets(monkeypatch, boom=problem)
    assert colab.colab_secret("GROQ_API_KEY") == ""
    h = colab.serve_app("No link", port=18930, home=str(tmp_path / "d"), block=False, log=lambda *_: None)
    try:
        assert os.environ.get("GROQ_API_KEY", "") == ""
    finally:
        h.stop()


def test_classic_notebook_path_also_falls_back_to_the_secret(monkeypatch):
    fake_secrets(monkeypatch, {"GROQ_API_KEY": "gsk_saved"})
    seen = {}

    def fake_analyze(video, out_dir, **kw):
        seen.update(kw)
        raise SystemExit("stop here")
    monkeypatch.setattr(pipeline, "analyze", fake_analyze)
    with pytest.raises(SystemExit, match="stop here"):
        colab.analyze("v.mp4", "out", ai="Groq (free key)", groq_key="")
    assert seen["llm_provider"] == "groq" and seen["llm_api_key"] == "gsk_saved"
