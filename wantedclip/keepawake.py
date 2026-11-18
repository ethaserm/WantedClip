"""Keep the computer awake while streams are being watched (Windows).

A watch is recording a live stream, so if Windows goes to sleep because nobody touched the keyboard, the recording stops. While anything
needs the app to keep working, this tells Windows "the system is in use" (the screen may still turn off). It does NOT stop a laptop
sleeping when its lid is closed: that is a separate Windows setting, see power.py."""
from __future__ import annotations

import sys
import threading

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _windows_set_state(flags: int) -> None:
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))


class KeepAwake:
    """One background thread that says "keep the system awake" while active() is true. (The setting belongs to the thread that made it,
    so it must be one long-lived thread that repeats it.)"""

    def __init__(self, active, interval: float = 30.0, set_state=None, platform: str | None = None):
        self.active, self.interval = active, interval
        self.platform = platform or sys.platform
        self.set_state = set_state or (_windows_set_state if self.platform.startswith("win") else (lambda flags: None))
        self.keeping = False
        self._halt = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def supported(self) -> bool:
        return self.platform.startswith("win")

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._halt.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="keep-awake")
            self._thread.start()

    def stop(self) -> None:
        self._halt.set()
        if self._thread is not None:
            self._thread.join(timeout=3)

    def _loop(self) -> None:
        try:
            while not self._halt.is_set():
                try:
                    want = bool(self.active())
                except Exception:  # noqa: BLE001
                    want = False
                try:
                    self.set_state(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if want else 0))
                    self.keeping = want
                except Exception:  # noqa: BLE001 - never let this break the app
                    self.keeping = False
                self._halt.wait(self.interval)
        finally:
            try:
                self.set_state(ES_CONTINUOUS)                   # leave Windows as it was found
            except Exception:  # noqa: BLE001
                pass
            self.keeping = False
