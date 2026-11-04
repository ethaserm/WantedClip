"""The Colab notebook: helper logic, the generated notebook, and a dry run of its cells."""
import base64
import importlib.util
import io
import json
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
    assert notebook["nbformat"] == 4 and len(code_cells(notebook)) == 5
    for i, src in enumerate(code_cells(notebook), 1):
        compile(src, f"cell{i}", "exec")                   # no syntax errors, no stray magics
        assert not any(line.lstrip().startswith(("!", "%")) for line in src.splitlines())
    json.dumps(notebook)


def test_embedded_code_is_self_contained(notebook, tmp_path):
    blob = next(s for s in code_cells(notebook) if "_CODE" in s)
    b64 = blob.split('_CODE = """')[1].split('"""')[0]
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode("".join(b64.split()))))
    names = z.namelist()
    assert "freeopusclip/colab.py" in names and "freeopusclip/presets.py" in names
    assert not any("gui" in n for n in names)               # the desktop app UI isn't needed in Colab
    z.extractall(tmp_path)
    r = subprocess.run([sys.executable, "-I", "-c",
                        f"import sys; sys.path.insert(0, {str(tmp_path)!r}); "
                        "import freeopusclip.colab as c, freeopusclip.pipeline; print(c.__file__)"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert str(tmp_path) in r.stdout                        # imported the embedded copy, not the repo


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
    downloads = []
    google = types.ModuleType("google")
    gc = types.ModuleType("google.colab")
    gc.files = types.SimpleNamespace(download=downloads.append)
    google.colab = gc
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.colab", gc)

    cells = code_cells(notebook)
    cells[2] = (cells[2].replace('clips = 5', 'clips = 1').replace('"Up to 60 seconds" #@param', '"Under 30 seconds" #@param')
                .replace('framing = "auto"', 'framing = "center"'))
    ns = {}
    for src in cells:
        exec(compile(src, "<cell>", "exec"), ns)

    session = ns["session"]
    assert session.files and session.path(0).is_file()
    assert len(downloads) == 1 and Path(downloads[0]).suffix == ".zip" and Path(downloads[0]).is_file()


def test_committed_notebook_matches_the_current_code():
    """If this fails, the code changed but the notebook wasn't rebuilt: python colab/build_notebook.py"""
    committed = json.loads((ROOT / "colab" / "FreeOpusClip.ipynb").read_text(encoding="utf-8"))
    blob = next(s for s in code_cells(committed) if "_CODE" in s)
    b64 = blob.split('_CODE = """')[1].split('"""')[0]
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode("".join(b64.split()))))
    current = sorted((ROOT / "freeopusclip").glob("*.py"))
    assert sorted(z.namelist()) == [f"freeopusclip/{f.name}" for f in current]
    for f in current:
        assert z.read(f"freeopusclip/{f.name}") == f.read_bytes(), f"{f.name} changed; rebuild the notebook"
