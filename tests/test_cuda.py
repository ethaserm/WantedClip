import ctypes
import sys

import pytest

from freeopusclip import cuda


@pytest.fixture
def fake_nvidia(tmp_path, monkeypatch):
    """A pretend pip install of nvidia-cublas-cu12 and nvidia-cudnn-cu12."""
    for name in [n for n in sys.modules if n == "nvidia" or n.startswith("nvidia.")]:
        monkeypatch.delitem(sys.modules, name)
    for pkg, files in (("cublas", ["libcublas.so.12", "libcublasLt.so.12", "libnvblas.so.12"]),
                       ("cudnn", ["libcudnn.so.9", "libcudnn_ops.so.9", "libcudnn_graph.so.9", "libother.so"])):
        lib = tmp_path / "nvidia" / pkg / "lib"
        lib.mkdir(parents=True)
        (tmp_path / "nvidia" / pkg / "__init__.py").write_text("")
        (lib / "__init__.py").write_text("")
        for f in files:
            (lib / f).write_bytes(b"x")
    (tmp_path / "nvidia" / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    return tmp_path


def test_loads_cublas_before_cudnn_and_only_the_right_libraries(fake_nvidia, monkeypatch):
    seen = []
    monkeypatch.setattr(cuda.sys, "platform", "linux")
    monkeypatch.setattr(ctypes, "CDLL", lambda path, mode=0: seen.append((path.split("/")[-1], mode)))
    loaded = cuda.preload_pip_cuda_libs()
    assert loaded[:2] == ["libcublasLt.so.12", "libcublas.so.12"]          # Lt first: cuBLAS needs it
    assert "libcudnn.so.9" in loaded and loaded.index("libcudnn.so.9") < loaded.index("libcudnn_ops.so.9")
    assert "libnvblas.so.12" not in loaded and "libother.so" not in loaded
    assert all(mode == ctypes.RTLD_GLOBAL for _, mode in seen)


def test_a_library_that_will_not_load_does_not_stop_the_rest(fake_nvidia, monkeypatch):
    monkeypatch.setattr(cuda.sys, "platform", "linux")

    def flaky(path, mode=0):
        if path.endswith("libcudnn_ops.so.9"):
            raise OSError("missing dependency")
    monkeypatch.setattr(ctypes, "CDLL", flaky)
    loaded = cuda.preload_pip_cuda_libs()
    assert "libcudnn_ops.so.9" not in loaded and "libcudnn_graph.so.9" in loaded and "libcublas.so.12" in loaded


def test_nothing_installed_is_fine(monkeypatch):
    for name in [n for n in sys.modules if n == "nvidia" or n.startswith("nvidia.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(cuda.sys, "platform", "linux")
    assert cuda.preload_pip_cuda_libs() == []


def test_does_nothing_on_a_mac(fake_nvidia, monkeypatch):
    monkeypatch.setattr(cuda.sys, "platform", "darwin")
    assert cuda.preload_pip_cuda_libs() == []


def test_transcribe_preloads_before_loading_the_model_on_gpu(monkeypatch, tmp_path):
    import types
    import numpy as np
    import faster_whisper
    from freeopusclip import transcribe as tr

    order = []
    monkeypatch.setattr(cuda, "preload_pip_cuda_libs", lambda: order.append("preload") or [])
    monkeypatch.setattr(tr, "decode_audio", lambda p: np.zeros(16000, dtype=np.float32))

    class Model:
        def __init__(self, *a, **k):
            order.append("model")

        def transcribe(self, audio, **k):
            return iter([]), types.SimpleNamespace(language="en", duration=1.0)

    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    tr._run("x.mp4", "small", None, "cuda", "float16", lambda *_: None)
    assert order == ["preload", "model"]
    order.clear()
    tr._run("x.mp4", "small", None, "cpu", "int8", lambda *_: None)
    assert order == ["model"]                                               # not needed on the CPU


# ---------------------------------------------------------------- Windows

@pytest.fixture
def fake_windows_nvidia(tmp_path, monkeypatch):
    """A pretend pip install on Windows: DLLs live in nvidia/<package>/bin."""
    for name in [n for n in sys.modules if n == "nvidia" or n.startswith("nvidia.")]:
        monkeypatch.delitem(sys.modules, name)
    for pkg, files in (("cublas", ["cublas64_12.dll"]), ("cudnn", ["cudnn64_9.dll"])):
        (tmp_path / "nvidia" / pkg / "bin").mkdir(parents=True)
        (tmp_path / "nvidia" / pkg / "__init__.py").write_text("")
        for f in files:
            (tmp_path / "nvidia" / pkg / "bin" / f).write_bytes(b"x")
    (tmp_path / "nvidia" / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    return tmp_path


def test_windows_adds_the_nvidia_dll_folders_to_the_search_path(fake_windows_nvidia, monkeypatch):
    import os
    added = []
    monkeypatch.setattr(cuda.sys, "platform", "win32")
    monkeypatch.setattr(os, "add_dll_directory", lambda p: added.append(p), raising=False)
    monkeypatch.setenv("PATH", "existing")
    out = cuda.preload_pip_cuda_libs()
    expected = [str(fake_windows_nvidia / "nvidia" / "cublas" / "bin"), str(fake_windows_nvidia / "nvidia" / "cudnn" / "bin")]
    assert out == expected and added == expected
    path = os.environ["PATH"].split(os.pathsep)
    assert set(expected) <= set(path[:2]) and path[-1] == "existing"      # in front, so these DLLs win


def test_windows_without_the_pip_packages_is_fine(monkeypatch):
    for name in [n for n in sys.modules if n == "nvidia" or n.startswith("nvidia.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(cuda.sys, "platform", "win32")
    monkeypatch.setattr(cuda, "_windows_dll_dirs", lambda: [])
    assert cuda.preload_pip_cuda_libs() == []


def test_windows_survives_add_dll_directory_failing(fake_windows_nvidia, monkeypatch):
    import os
    monkeypatch.setattr(cuda.sys, "platform", "win32")

    def boom(path):
        raise OSError("nope")
    monkeypatch.setattr(os, "add_dll_directory", boom, raising=False)
    monkeypatch.setenv("PATH", "")
    assert len(cuda.preload_pip_cuda_libs()) == 2          # still put on PATH
    assert "cublas" in os.environ["PATH"]


def test_the_gpu_helper_batch_file_is_windows_ready():
    from pathlib import Path
    bat = (Path(__file__).resolve().parent.parent / "Enable GPU.bat").read_bytes()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")         # CRLF line endings throughout
    assert b"nvidia-cublas-cu12" in bat and b"nvidia-cudnn-cu12" in bat and b"nvidia-smi" in bat


def test_the_update_batch_file_is_windows_ready_and_leaves_projects_alone():
    from pathlib import Path
    bat = (Path(__file__).resolve().parent.parent / "Update FreeOpusClip.bat").read_bytes()
    text = bat.decode()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")
    assert "archive/refs/heads/main.zip" in text and "robocopy" in text and "FreeOpusClip-main" in text
    assert "/MIR" not in text.upper() and "/PURGE" not in text.upper()           # never deletes anything of theirs


def test_the_start_file_explains_what_to_do_when_run_from_inside_the_zip():
    from pathlib import Path
    bat = (Path(__file__).resolve().parent.parent / "Start FreeOpusClip.bat").read_bytes()
    text = bat.decode()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")
    assert text.index('if not exist "requirements.txt"') < text.index('call "%~dp0find_python.bat"') < text.index("pip install")
    assert "Extract All" in text
