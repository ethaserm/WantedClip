"""Private add-ons: extra tabs and features kept in a folder on your own computer, outside the app.

Each add-on is a folder in <your FreeOpusClip folder>/extras/<name>/ with, optionally:
  extension.py   def setup(ctx): ...        (ctx.add_route(method, pattern, handler), ctx.app, ctx.store)
  extension.js   runs in the page; can add a tab with FOC.addTab({id, label, view})
  extension.css  extra styling
Only loaded on your own computer, never on the website version. A broken add-on is skipped, not fatal.
"""
from __future__ import annotations

import importlib.util
import re
import traceback
from pathlib import Path

NAME = re.compile(r"[a-z0-9_-]{1,40}")
FILES = re.compile(r"[A-Za-z0-9_.-]{1,80}")
SERVED = (".js", ".css")


class Context:
    """What an add-on's setup() gets to use."""

    def __init__(self, name: str, app, routes: list):
        self.name, self.app, self.store, self._routes = name, app, app.store, routes
        self.folder = app.store.root / "extras" / name

    def add_route(self, method: str, pattern: str, handler) -> None:
        """Handle /api/x/<name>/<pattern>. handler(request, qs, *groups) answers with request._json(...)."""
        self._routes.append((method, re.compile(rf"/api/x/{self.name}/{pattern}"), handler))


def load(app, routes: list, log=print) -> list[dict]:
    """Find and set up the add-ons. Returns [{"name", "js": [...], "css": [...]}] for the page."""
    if app.public and not getattr(app, "tools", False):
        return []
    root = app.store.root / "extras"
    found: list[dict] = []
    if not root.is_dir():
        return found
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and NAME.fullmatch(p.name)):
        info = {"name": folder.name, "js": [f.name for f in sorted(folder.glob("*.js"))],
                "css": [f.name for f in sorted(folder.glob("*.css"))]}
        entry = folder / "extension.py"
        if entry.is_file():
            try:
                spec = importlib.util.spec_from_file_location(f"foc_extra_{folder.name.replace('-', '_')}", entry)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.setup(Context(folder.name, app, routes))
            except Exception:  # noqa: BLE001  (a broken add-on must never stop the app)
                log(f"! add-on '{folder.name}' could not start and was skipped:\n{traceback.format_exc()}")
                continue
        found.append(info)
    return found


def file_for(app, name: str, filename: str) -> Path | None:
    """The .js/.css file of an add-on that may be sent to the browser, or None."""
    if (app.public and not getattr(app, "tools", False)) or not NAME.fullmatch(name) or not FILES.fullmatch(filename) or not filename.endswith(SERVED):
        return None
    f = (app.store.root / "extras" / name / filename)
    return f if f.is_file() and f.resolve().parent == (app.store.root / "extras" / name).resolve() else None
