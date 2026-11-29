"""The app was called FreeOpusClip and is now WantedClip: the new name everywhere, the old one still working where people rely on it."""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = [sys.executable]
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith(("FREEOPUSCLIP_", "WANTEDCLIP_"))}, "PYTHONPATH": str(ROOT)}

# the only places that may still say the old name, and why
MAY_MENTION_OLD_NAME = {
    "wantedclip/__init__.py": "reads the old FREEOPUSCLIP_* settings",
    "wantedclip/_legacy.py": "the alias for the old import name",
    "wantedclip/home.py": "keeps using the old data folder",
    "wantedclip/newffmpeg.py": "looks for the downloaded ffmpeg in the old data folder too",
    "tests/test_home_folder.py": "tests which data folder is used when the old one still exists",
    "wantedclip/watermark.py": "looks for the owner's key in the old data folder too",
    "freeopusclip/__init__.py": "the old import name itself",
    "Watermark On.bat": "removes the key from the old data folder too",
    "Licence.bat": "writes the code into the old data folder when that is the one in use",
    "schedule_autoclip.ps1": "removes the scheduled task made under the old name",
    "stop_wantedclip.ps1": "also closes a copy that is still running from an old folder under the old name",
    "tests/test_rename.py": "this file",
    "README.md": "tells people how the old name maps to the new one",
}


def run(code: str, env: dict | None = None) -> str:
    r = subprocess.run([*PY, "-c", code], capture_output=True, text=True, env={**ENV, **(env or {})}, cwd=ROOT.parent, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_old_import_name_gives_the_very_same_modules():
    """A private add-on (the Today tab) imports freeopusclip.*: it must get the real modules, not a second copy."""
    out = run("import freeopusclip.gui.store as a, freeopusclip.llm as m, freeopusclip.gui.ytauth as y\n"
              "import wantedclip.gui.store as b, wantedclip.llm as n\n"
              "from freeopusclip.gui.store import Store\n"
              "print(a is b, m is n, Store is b.Store, callable(y.auth_options))")
    assert out == "True True True True"


def test_the_old_environment_settings_still_count():
    assert run("import os, wantedclip; print(os.environ.get('WANTEDCLIP_DEFAULT_RES'))", {"FREEOPUSCLIP_DEFAULT_RES": "720"}) == "720"
    assert run("import os, wantedclip; print(os.environ['WANTEDCLIP_DEFAULT_RES'])", {"FREEOPUSCLIP_DEFAULT_RES": "720", "WANTEDCLIP_DEFAULT_RES": "1080"}) == "1080"      # the new name wins


def test_the_data_folder_follows_the_old_one_until_there_is_a_new_one(tmp_path, monkeypatch):
    from wantedclip import home
    monkeypatch.delenv("WANTEDCLIP_HOME", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert home.default_home() == tmp_path / "WantedClip"                      # a fresh install
    (tmp_path / "FreeOpusClip").mkdir()
    assert home.default_home() == tmp_path / "FreeOpusClip"                   # existing projects and settings are still found
    (tmp_path / "WantedClip").mkdir()
    assert home.default_home() == tmp_path / "WantedClip"
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "elsewhere"))
    assert home.default_home() == tmp_path / "elsewhere"


def test_the_name_in_the_app():
    import wantedclip
    assert wantedclip.APP_NAME == "WantedClip"
    page = (ROOT / "wantedclip/gui/static/index.html").read_text(encoding="utf-8")
    assert "<title>WantedClip</title>" in page and "Wanted<b>Clip</b>" in page and "Opus" not in page
    from wantedclip import watermark
    assert watermark.WATERMARK_TEXT == "WantedClip"
    assert (ROOT / "Start WantedClip.bat").is_file() and (ROOT / "Update WantedClip.bat").is_file() and (ROOT / "colab/WantedClip.ipynb").is_file()
    assert not list(ROOT.glob("*FreeOpusClip*"))


def test_the_working_name_reelhound_is_gone_everywhere():
    """The app was briefly going to be called Reelhound; it never shipped under that name, so nothing may mention it."""
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT).stdout.splitlines()
    left = []
    for f in files:
        if f.startswith(".claude/") or f.endswith((".png", ".ico", ".svg", ".webp", ".jpg", ".zip", ".woff2")) or f == "tests/test_rename.py":
            continue
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        if "reelhound" in text.lower() or "reel<b>" in text.lower():
            left.append(f)
    assert left == [] and not list(ROOT.glob("*eelhound*")) and not (ROOT / "reelhound").exists()


def test_nothing_else_still_uses_the_old_name():
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT).stdout.splitlines()
    offenders = []
    for f in files:
        if f.startswith(".claude/") or f.endswith((".png", ".ico", ".svg", ".webp", ".jpg", ".zip", ".woff2")) or f in MAY_MENTION_OLD_NAME:
            continue
        try:
            text = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        text = text.replace("ethaserm/FreeOpusClip", "").replace("FreeOpusClip-main", "")          # the GitHub address keeps its name
        if re.search(r"free\s?opus\s?clip", text, re.I):
            offenders.append(f)
    assert offenders == []
