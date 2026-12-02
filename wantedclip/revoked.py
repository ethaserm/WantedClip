"""Codes the owner has switched off.

A code that was shared around can be cut off without waiting for anyone to install a new version: the app reads a small list of switched-off codes (only their
fingerprints, never the codes) from the project's website files, when it starts and every few hours, and keeps the last copy it got so it also works without
internet. A code on the list stops working at once; the mark comes back on the next clip. A copy of the app that is too old to know about the list, or that is
never connected to the internet, cannot be reached: the owner's files only change what a copy asks for."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/ethaserm/WantedClip/main/docs/revoked.json"
CHECK_EVERY = 6 * 3600.0
HEX = re.compile(r"[0-9a-f]{64}")
MAX_ENTRIES = 2000
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "hashes": frozenset()}


def cache_file() -> Path:
    from .home import default_home
    return default_home() / "revoked.json"


def parse(text: str) -> frozenset:
    """The fingerprints in a list: {"revoked": ["64 hex", ...]}. Anything odd is dropped, never trusted."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return frozenset()
    items = data.get("revoked") if isinstance(data, dict) else None
    return frozenset(x.lower() for x in (items if isinstance(items, list) else [])[:MAX_ENTRIES] if isinstance(x, str) and HEX.fullmatch(x.lower()))


def load() -> frozenset:
    """The fingerprints switched off, from the last copy kept on this computer (read again only every few seconds)."""
    with _lock:
        if time.time() - _cache["at"] < 5:
            return _cache["hashes"]
    try:
        got = parse(cache_file().read_text(encoding="utf-8"))
    except OSError:
        got = frozenset()
    with _lock:
        _cache.update(at=time.time(), hashes=got)
    return got


def fetch(url: str = URL, opener=None) -> bool:
    """Get the list from the internet and keep it. True when a good list was kept; a failure changes nothing."""
    try:
        from .net import relaxed_context
        req = urllib.request.Request(url, headers={"User-Agent": "WantedClip"})
        with (opener or urllib.request.urlopen)(req, timeout=15, **({} if opener else {"context": relaxed_context()})) as r:
            text = r.read(200_000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - no internet, a blocked network, a page that is gone: the last copy stays
        return False
    try:
        if not isinstance(json.loads(text), dict):
            return False
    except ValueError:
        return False                                                   # not a list at all (a page that says "not found", say): the last copy stays
    got = parse(text)
    try:
        f = cache_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"revoked": sorted(got)}), encoding="utf-8")
    except OSError:
        return False
    with _lock:
        _cache.update(at=0.0)
    return True


def run_forever(first_delay: float = 30.0) -> None:
    def loop():
        time.sleep(first_delay)
        while True:
            fetch()
            time.sleep(CHECK_EVERY)
    threading.Thread(target=loop, daemon=True, name="revoked-codes").start()
