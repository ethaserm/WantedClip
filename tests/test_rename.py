"""The app was called FreeOpusClip and is now Reelhound: the new name everywhere, the old one still working where people rely on it."""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = [sys.executable]
ENV = {**{k: v for k, v in os.environ.items() if not k.startswith(("FREEOPUSCLIP_", "REELHOUND_"))}, "PYTHONPATH": str(ROOT)}

# the only places that may still say the old name, and why
MAY_MENTION_OLD_NAME = {
    "reelhound/__init__.py": "reads the old FREEOPUSCLIP_* settings",
    "reelhound/_legacy.py": "the alias for the old import name",
    "reelhound/home.py": "keeps using the old data folder",
    "reelhound/watermark.py": "looks for the owner's key in the old data folder too",
    "freeopusclip/__init__.py": "the old import name itself",
    "Watermark On.bat": "removes the key from the old data folder too",
    "schedule_autoclip.ps1": "removes the scheduled task made under the old name",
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
              "import reelhound.gui.store as b, reelhound.llm as n\n"
              "from freeopusclip.gui.store import Store\n"
              "print(a is b, m is n, Store is b.Store, callable(y.auth_options))")
    assert out == "True True True True"


def test_the_old_environment_settings_still_count():
    assert run("import os, reelhound; print(os.environ.get('REELHOUND_DEFAULT_RES'))", {"FREEOPUSCLIP_DEFAULT_RES": "720"}) == "720"
    assert run("import os, reelhound; print(os.environ['REELHOUND_DEFAULT_RES'])", {"FREEOPUSCLIP_DEFAULT_RES": "720", "REELHOUND_DEFAULT_RES": "1080"}) == "1080"      # the new name wins


def test_the_data_folder_follows_the_old_one_until_there_is_a_new_one(tmp_path, monkeypatch):
    from reelhound import home
    monkeypatch.delenv("REELHOUND_HOME", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert home.default_home() == tmp_path / "Reelhound"                      # a fresh install
    (tmp_path / "FreeOpusClip").mkdir()
    assert home.default_home() == tmp_path / "FreeOpusClip"                   # existing projects and settings are still found
    (tmp_path / "Reelhound").mkdir()
    assert home.default_home() == tmp_path / "Reelhound"
    monkeypatch.setenv("REELHOUND_HOME", str(tmp_path / "elsewhere"))
    assert home.default_home() == tmp_path / "elsewhere"


def test_the_name_in_the_app():
    import reelhound
    assert reelhound.APP_NAME == "Reelhound"
    page = (ROOT / "reelhound/gui/static/index.html").read_text(encoding="utf-8")
    assert "<title>Reelhound</title>" in page and "Reel<b>hound</b>" in page and "Opus" not in page
    from reelhound import watermark
    assert watermark.WATERMARK_TEXT == "Reelhound"
    assert (ROOT / "Start Reelhound.bat").is_file() and (ROOT / "Update Reelhound.bat").is_file() and (ROOT / "colab/Reelhound.ipynb").is_file()
    assert not list(ROOT.glob("*FreeOpusClip*"))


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
