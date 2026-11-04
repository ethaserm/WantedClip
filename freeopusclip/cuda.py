"""Let CTranslate2 (faster-whisper's engine) find CUDA 12 libraries that were installed with pip.

On hosted notebooks the system's CUDA libraries often don't match what CTranslate2 was built for.
`pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` supplies matching ones, but the dynamic loader only
reads LD_LIBRARY_PATH when the process starts, which is too late inside a running notebook. Loading the
libraries by full path first makes them available no matter what.
"""
from __future__ import annotations

import ctypes
import importlib
import sys
from pathlib import Path

_PATTERNS = {
    "nvidia.cublas.lib": ["libcublasLt.so.12*", "libcublas.so.12*"],
    "nvidia.cudnn.lib": ["libcudnn.so.9*", "libcudnn_*.so.9*"],
}


def preload_pip_cuda_libs() -> list[str]:
    """Load pip-installed cuBLAS and cuDNN. Returns the file names loaded (empty if none installed)."""
    if not sys.platform.startswith("linux"):
        return []
    loaded: list[str] = []
    for package, patterns in _PATTERNS.items():
        try:
            module = importlib.import_module(package)
        except ImportError:
            continue
        paths = list(getattr(module, "__path__", []))
        if not paths:
            continue
        for pattern in patterns:
            for lib in sorted(Path(paths[0]).glob(pattern)):
                try:
                    ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)
                    loaded.append(lib.name)
                except OSError:
                    pass  # a library that needs something we don't have: skip it, the rest may still work
    return loaded
