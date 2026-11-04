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


def test_does_nothing_off_linux(fake_nvidia, monkeypatch):
    monkeypatch.setattr(cuda.sys, "platform", "win32")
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
