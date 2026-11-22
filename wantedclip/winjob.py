"""When the app ends, everything it started ends too (Windows).

The app starts helper programs: ffmpeg recording a stream, yt-dlp downloading, the JavaScript helper. If the app is closed (the black
window, Task Manager, a crash), those could be left running and keep files open, so the app's folder cannot be deleted or replaced.
This puts the app in a Windows "job" that kills every program in it when the app itself is gone. Programs the app starts afterwards
join the job automatically."""
from __future__ import annotations

import ctypes
import sys

JobObjectExtendedLimitInformation = 9
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800            # a program started with CREATE_BREAKAWAY_FROM_JOB may leave the job (the updater's installer must outlive the app)
_JOBS: list = []                                   # keeps the job alive for as long as the app runs


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]


class _IO(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _Extended(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", _IO), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def kill_children_on_exit(kernel32=None, platform: str | None = None) -> bool:
    """True if the app is now in a job that ends its helpers with it. Never raises: if Windows says no, the app simply runs as before."""
    if not (platform or sys.platform).startswith("win"):
        return False
    try:
        k = kernel32 or ctypes.windll.kernel32
        for name, restype, argtypes in (("CreateJobObjectW", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_wchar_p]),
                                        ("SetInformationJobObject", ctypes.c_int, [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]),
                                        ("AssignProcessToJobObject", ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p]),
                                        ("GetCurrentProcess", ctypes.c_void_p, [])):
            fn = getattr(k, name)
            try:                                             # 64-bit handles must not be cut to 32 bits
                fn.restype, fn.argtypes = restype, argtypes
            except AttributeError:
                pass
        job = k.CreateJobObjectW(None, None)
        if not job:
            return False
        info = _Extended()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK
        if not k.SetInformationJobObject(job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)):
            return False
        if not k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
            return False
        _JOBS.append(job)
        return True
    except Exception:  # noqa: BLE001
        return False
