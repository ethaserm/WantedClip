"""What closing a laptop's lid does (Windows): sleep (which stops every watch) or nothing (so the screen can be closed and the
streams keep being watched). Read and changed with Windows' own powercfg command, for the current power plan only, and reversible."""
from __future__ import annotations

import re
import subprocess
import sys

SUB_BUTTONS = "4f971e89-eebd-4455-a8de-9e59040e7347"
LIDACTION = "5ca83367-6e45-459f-a27b-476b1d01c936"
DO_NOTHING, SLEEP = 0, 1
NAMES = {0: "Do nothing", 1: "Sleep", 2: "Hibernate", 3: "Shut down"}


def supported(platform: str | None = None) -> bool:
    return (platform or sys.platform).startswith("win")


def _run(args: list[str], run=subprocess.run):
    return run(["powercfg", *args], capture_output=True, text=True, timeout=20, errors="replace")


def lid_state(run=subprocess.run, platform: str | None = None) -> dict | None:
    """{"ac": n, "dc": n} (0 do nothing, 1 sleep, 2 hibernate, 3 shut down) for plugged in and on battery, or None (not Windows, or a
    computer with no lid). The words in powercfg's answer depend on the language of Windows, the numbers do not."""
    if not supported(platform):
        return None
    try:
        r = _run(["/query", "SCHEME_CURRENT", SUB_BUTTONS, LIDACTION], run)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if getattr(r, "returncode", 1) != 0:
        return None
    hexes = re.findall(r"0x[0-9a-fA-F]{8}", r.stdout or "")
    if len(hexes) < 2:
        return None
    ac, dc = int(hexes[-2], 16), int(hexes[-1], 16)
    return {"ac": ac, "dc": dc, "ac_name": NAMES.get(ac, str(ac)), "dc_name": NAMES.get(dc, str(dc))}


def set_lid(action: int, run=subprocess.run, platform: str | None = None) -> dict:
    """Make closing the lid do `action` (DO_NOTHING or SLEEP), plugged in and on battery. Returns the new state; raises RuntimeError with a
    plain message if Windows refuses."""
    if not supported(platform):
        raise RuntimeError("This only works on Windows.")
    if action not in (DO_NOTHING, SLEEP):
        raise ValueError("action")
    for verb in ("/setacvalueindex", "/setdcvalueindex"):
        try:
            r = _run([verb, "SCHEME_CURRENT", SUB_BUTTONS, LIDACTION, str(action)], run)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"Windows did not answer: {e}")
        if getattr(r, "returncode", 1) != 0:
            raise RuntimeError("Windows refused the change: " + ((r.stderr or r.stdout or "").strip()[:200] or "no reason given") +
                               " (a work or school computer may not allow it).")
    try:
        r = _run(["/setactive", "SCHEME_CURRENT"], run)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"Windows did not answer: {e}")
    if getattr(r, "returncode", 1) != 0:
        raise RuntimeError("Windows refused to apply the change.")
    state = lid_state(run, platform)
    if state is None:
        raise RuntimeError("The change was sent but the setting could not be read back. This computer may have no lid.")
    return state
