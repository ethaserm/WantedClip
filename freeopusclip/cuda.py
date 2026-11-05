"""Let CTranslate2 (faster-whisper's engine) find CUDA 12 libraries that were installed with pip.

On hosted notebooks the system's CUDA libraries often don't match what CTranslate2 was built for.
`pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` supplies matching ones, but the dynamic loader only
reads LD_LIBRARY_PATH when the process starts, which is too late inside a running notebook. Loading the
libraries by full path first makes them available no matter what.
"""
from __future__ import annotations

import ctypes
import importlib
import os
import sys
from pathlib import Path

_PATTERNS = {
    "nvidia.cublas.lib": ["libcublasLt.so.12*", "libcublas.so.12*"],
    "nvidia.cudnn.lib": ["libcudnn.so.9*", "libcudnn_*.so.9*"],
}


def _windows_dll_dirs() -> list[Path]:
    """Folders holding the DLLs that `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` puts on Windows."""
    dirs: list[Path] = []
    for package in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            module = importlib.import_module(package)
        except ImportError:
            continue
        for base in getattr(module, "__path__", []):
            folder = Path(base) / "bin"
            if folder.is_dir() and folder not in dirs:
                dirs.append(folder)
    return dirs


def preload_pip_cuda_libs() -> list[str]:
    """Make pip-installed cuBLAS and cuDNN findable. Returns what was made available (empty if none installed).

    Linux: loads the libraries by full path. Windows: adds their folders to the DLL search path,
    because Python does not look in site-packages for DLLs by itself."""
    if sys.platform.startswith("win"):
        added: list[str] = []
        for folder in _windows_dll_dirs():
            try:
                os.add_dll_directory(str(folder))        # for DLLs loaded by Python itself
            except (AttributeError, OSError):
                pass
            os.environ["PATH"] = str(folder) + os.pathsep + os.environ.get("PATH", "")   # and for native loads
            added.append(str(folder))
        return added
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
