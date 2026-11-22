"""The Windows installer: the folder it packs (installer/stage.py) and the files that build it."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_stage():
    spec = importlib.util.spec_from_file_location("stage", ROOT / "installer" / "stage.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_stage_folder_holds_the_app_its_python_ffmpeg_and_the_launcher(tmp_path):
    stage = load_stage()
    py, ff = tmp_path / "py", tmp_path / "ff"
    (py / "Lib" / "test").mkdir(parents=True)
    (py / "Lib" / "test" / "big.py").write_text("x")
    (py / "Lib" / "site-packages" / "pkg" / "__pycache__").mkdir(parents=True)
    (py / "Lib" / "site-packages" / "pkg" / "__pycache__" / "m.pyc").write_bytes(b"x")
    (py / "Lib" / "site-packages" / "pkg" / "m.py").write_text("x")
    (py / "python.exe").write_bytes(b"MZ")
    (ff / "bin").mkdir(parents=True)
    (ff / "bin" / "ffmpeg.exe").write_bytes(b"MZ")
    (ff / "bin" / "ffprobe.exe").write_bytes(b"MZ")
    exe = tmp_path / "WantedClip.exe"
    exe.write_bytes(b"MZ")
    out = tmp_path / "stage"
    assert stage.main(["--out", str(out), "--python", str(py), "--ffmpeg", str(ff), "--launcher", str(exe), "--version", "9.9.9"]) == 0
    for needed in ("WantedClip.exe", "python/python.exe", "ffmpeg/bin/ffmpeg.exe", "ffmpeg/bin/ffprobe.exe", "wantedclip/__init__.py", "Start WantedClip.bat",
                   "Licence.bat", "stop_wantedclip.ps1", "requirements.txt", "VERSION.txt", "find_python.bat"):
        assert (out / needed).exists(), needed
    assert (out / "VERSION.txt").read_text().strip() == "9.9.9"
    assert 'python\\python.exe' in (out / "find_python.bat").read_text() and "py -3" not in (out / "find_python.bat").read_text()      # the installed app carries its own Python
    assert not (out / "Update WantedClip.bat").exists()                                                  # an installed copy is updated by installing the new version
    for gone in ("tests", "colab", "deploy", "installer", ".github", ".claude"):
        assert not (out / gone).exists(), gone
    assert not list(out.rglob("__pycache__")) and not list(out.rglob("*.pyc")) and not (out / "python" / "Lib" / "test").exists()      # nothing the app never uses
    assert (out / "python" / "Lib" / "site-packages" / "pkg" / "m.py").is_file()                         # but the packages stay
    assert not list(out.rglob("*.exe.config")) and not (out / "wantedclip" / "gui" / "__pycache__").exists()


def test_the_installer_script_installs_for_the_user_with_an_icon_a_startup_choice_and_a_clean_uninstall():
    iss = (ROOT / "installer" / "WantedClip.iss").read_text(encoding="utf-8")
    assert "PrivilegesRequired=lowest" in iss and "DefaultDirName={localappdata}\\Programs\\WantedClip" in iss                 # no administrator needed
    assert 'Name: "desktopicon"' in iss and 'Name: "startup"' in iss and 'ValueData: """{app}\\WantedClip.exe"" startup"' in iss
    assert "stop_wantedclip.ps1" in iss and "ssInstall" in iss and "InitializeUninstall" in iss                              # a running copy is stopped first
    assert 'Type: filesandordirs; Name: "{app}"' in iss and "OutputBaseFilename=WantedClip-Setup" in iss
    assert (ROOT / "installer" / "icon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"                                         # a real .ico


def test_the_launcher_runs_the_start_script_out_of_sight_and_keeps_a_log():
    cs = (ROOT / "installer" / "launcher.cs").read_text(encoding="utf-8")
    assert "CreateNoWindow = true" in cs and "Start WantedClip.bat" in cs and "launcher.log" in cs and '"startup"' in cs
    assert "<nul" in cs                                                                                                      # the "press a key" at the end of the script must not wait for anyone


def test_the_build_checks_the_installed_app_and_the_uninstall_on_a_clean_windows_machine():
    import yaml
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8"))
    steps = " ".join(s.get("name", "") for s in wf["jobs"]["build"]["steps"])
    for part in ("Python", "ffmpeg", "launcher", "installer", "Install it, start it, uninstall it", "Check the staged app runs"):
        assert part in steps, part
    text = (ROOT / ".github" / "workflows" / "windows-installer.yml").read_text(encoding="utf-8")
    assert "runs-on: windows-latest" in text and "WantedClip-Setup.exe" in text and "8795" in text and "unins000.exe" in text
