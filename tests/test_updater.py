"""The app updates itself from GitHub Releases: look, download, run the installer (checked here against a small fake GitHub on this computer)."""
import http.server
import json
import threading
from pathlib import Path

import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import updater as up

ROOT = Path(__file__).resolve().parent.parent
BIG = b"x" * 1_200_000                                                       # the installer is big; this is big enough to count as one


class FakeGitHub(http.server.BaseHTTPRequestHandler):
    seen: list = []
    release: dict = {}

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", headers=None, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        FakeGitHub.seen.append((self.path, self.headers.get("Authorization"), self.headers.get("Accept")))
        if self.path == "/repos/me/proj/releases/latest":
            if self.headers.get("Authorization") != "Bearer goodtoken":
                return self._send(404 if not self.headers.get("Authorization") else 401, b"{}")
            return self._send(200, json.dumps(FakeGitHub.release).encode())
        if self.path == "/assets/1":                                           # the API answers with a redirect to a signed address
            return self._send(302, b"", {"Location": f"http://127.0.0.1:{self.server.server_address[1]}/blob/abc"})
        if self.path == "/blob/abc":
            return self._send(200, BIG, ctype="application/octet-stream")
        if self.path == "/blob/short":
            return self._send(200, BIG[:500_000], ctype="application/octet-stream")
        self._send(404, b"{}")


@pytest.fixture
def github():
    FakeGitHub.seen = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeGitHub)
    port = server.server_address[1]
    FakeGitHub.release = {"tag_name": "v0.3.0", "body": "What is new\n- a thing", "assets": [
        {"name": "other.txt", "state": "uploaded", "size": 5, "url": f"http://127.0.0.1:{port}/assets/9"},
        {"name": "WantedClip-Setup.exe", "state": "uploaded", "size": len(BIG), "url": f"http://127.0.0.1:{port}/assets/1"}]}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def test_versions_are_compared_by_their_numbers_not_their_letters():
    assert up.parse_version("v0.2.10") == (0, 2, 10) and up.parse_version("1.0") == (1, 0) and up.parse_version("nonsense") == ()
    assert up.is_newer("v0.2.10", "0.2.9") and up.is_newer("0.3.0", "0.2.99") and up.is_newer("1.0", "0.9.9")
    assert not up.is_newer("0.2.0", "0.2.0") and not up.is_newer("0.1.9", "0.2.0") and not up.is_newer("junk", "0.1.0") and not up.is_newer("1.0.0.0", "1.0")


def test_the_newest_release_is_found_with_the_token_and_the_installer_is_picked_out(github):
    rel = up.latest_release("goodtoken", "me/proj", github)
    assert rel["version"] == "0.3.0" and rel["tag"] == "v0.3.0" and rel["asset"]["name"] == "WantedClip-Setup.exe" and rel["asset"]["size"] == len(BIG)
    assert "a thing" in rel["notes"] and rel["asset"]["url"].endswith("/assets/1")
    assert FakeGitHub.seen[0][1] == "Bearer goodtoken"
    with pytest.raises(up.UpdateError, match="private.*token"):                                          # a private project and no token
        up.latest_release("", "me/proj", github)
    with pytest.raises(up.UpdateError, match="did not accept the token"):
        up.latest_release("wrong", "me/proj", github)
    FakeGitHub.release["assets"] = [{"name": "other.txt", "state": "uploaded", "size": 5, "url": "x"}]
    with pytest.raises(up.UpdateError, match="no installer"):                                            # a release whose build has not finished attaching it
        up.latest_release("goodtoken", "me/proj", github)
    with pytest.raises(up.UpdateError, match="Could not reach GitHub"):
        up.latest_release("goodtoken", "me/proj", "http://127.0.0.1:1")


def test_the_download_follows_the_redirect_without_the_token_and_checks_the_size(github, tmp_path):
    rel = up.latest_release("goodtoken", "me/proj", github)
    seen_progress = []
    path = up.download(rel["asset"], "goodtoken", tmp_path / "WantedClip-Setup.exe", lambda d, t: seen_progress.append((d, t)))
    assert path.read_bytes() == BIG and not list(tmp_path.glob("*.part")) and seen_progress[-1][0] == len(BIG)
    asked = {p: (auth, acc) for p, auth, acc in FakeGitHub.seen}
    assert asked["/assets/1"] == ("Bearer goodtoken", "application/octet-stream")                         # GitHub gets the token ...
    assert asked["/blob/abc"][0] is None                                                                 # ... the signed address it redirects to must not
    short = {"url": f"{github}/blob/short", "size": len(BIG)}
    with pytest.raises(up.UpdateError, match="not complete"):                                            # half a download is never installed
        up.download(short, "", tmp_path / "bad.exe")
    assert not (tmp_path / "bad.exe").exists() and not list(tmp_path.glob("*.part"))
    with pytest.raises(up.UpdateError, match="bigger than expected"):
        up.download({"url": github + "/blob/abc", "size": up.MAX_SIZE + 1}, "", tmp_path / "huge.exe")


def test_the_updater_checks_installs_and_says_when_the_installer_did_not_take_over(tmp_path):
    from wantedclip.gui.store import Store
    store = Store(tmp_path / "home")
    store.save_settings({"update_token": "tok"})
    calls = []
    rel = {"version": "0.3.0", "tag": "v0.3.0", "notes": "n", "asset": {"name": "WantedClip-Setup.exe", "size": len(BIG), "url": "x"}}

    def fetch(token):
        calls.append(("fetch", token))
        return rel

    def fetch_file(asset, token, dest, progress):
        calls.append(("download", token))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(BIG)
        progress(1, 2)
        return dest
    launched = []
    u = up.Updater(store, "0.2.0", fetch=fetch, fetch_file=fetch_file, launch=launched.append, can_install=lambda: True, folder=tmp_path / "dl",
                   sleep=lambda s: None, wait_for_installer=0)
    assert u.public()["available"] is False and u.public()["token_set"] is True and u.auto() is True
    state = u.check()
    assert state["available"] is True and state["version"] == "0.3.0" and state["notes"] == "n" and state["error"] == "" and calls[0] == ("fetch", "tok")
    u2 = up.Updater(store, "0.3.0", fetch=fetch, can_install=lambda: True)
    assert u2.check()["available"] is False                                                              # already the newest
    with pytest.raises(up.UpdateError, match="nothing newer|no newer"):
        u2.install()
    u.install()
    for _ in range(100):                                                                                 # it runs in the background
        if u.state["phase"] == "idle" and u.state["error"]:
            break
        import time
        time.sleep(0.05)
    assert ("download", "tok") in calls and launched == [tmp_path / "dl" / "WantedClip-Setup.exe"]
    assert "did not start the update" in u.state["error"] and u.state["phase"] == "idle"                  # the installer would have ended this app: it did not
    assert u._busy is False
    cannot = up.Updater(store, "0.2.0", fetch=fetch, can_install=lambda: False)
    cannot.check()
    with pytest.raises(up.UpdateError, match="installed with WantedClip-Setup.exe"):
        cannot.install()
    bad = up.Updater(store, "0.2.0", fetch=lambda t: (_ for _ in ()).throw(up.UpdateError("GitHub is down")), can_install=lambda: True)
    assert bad.check()["error"] == "GitHub is down" and bad.public()["available"] is False


def test_only_the_installed_app_can_replace_itself(tmp_path):
    root = tmp_path / "WantedClip"
    (root / "python").mkdir(parents=True)
    (root / "WantedClip.exe").write_bytes(b"MZ")
    (root / "python" / "python.exe").write_bytes(b"MZ")
    assert up.can_self_update(root, str(root / "python" / "python.exe"), "win32") is True
    assert up.can_self_update(root, str(tmp_path / "other" / "python.exe"), "win32") is False             # the zip version runs another Python
    assert up.can_self_update(root, str(root / "python" / "python.exe"), "linux") is False
    (root / "WantedClip.exe").unlink()
    assert up.can_self_update(root, str(root / "python" / "python.exe"), "win32") is False


def test_the_installer_is_started_on_its_own_silently_and_out_of_the_apps_job(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(up.subprocess, "Popen", lambda args, **k: got.append((args, k)))
    up.launch_installer(tmp_path / "WantedClip-Setup.exe")
    args, kw = got[0]
    assert args[1:5] == ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"] and args[5] == f"/LOG={tmp_path / 'setup.log'}"
    assert kw["creationflags"] == 0x00000008 | 0x00000200 | 0x01000000                                    # detached, its own group, out of the app's job
    tries = []

    def popen(args, **k):
        tries.append(k["creationflags"])
        if k["creationflags"] & 0x01000000:
            raise OSError("access denied")                                                              # a job that does not allow leaving
    monkeypatch.setattr(up.subprocess, "Popen", popen)
    up.launch_installer(tmp_path / "x.exe")
    assert tries == [0x01000208, 0x00000208]                                                              # then it is tried without
    from wantedclip import winjob
    assert winjob.JOB_OBJECT_LIMIT_BREAKAWAY_OK == 0x800 and winjob.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE == 0x2000


def test_the_build_can_stand_in_a_newer_release_with_a_local_installer(monkeypatch, tmp_path):
    exe = tmp_path / "WantedClip-Setup.exe"
    exe.write_bytes(BIG)
    assert up.test_release() is None
    monkeypatch.setenv("WANTEDCLIP_UPDATE_TEST_FILE", str(exe))
    monkeypatch.setenv("WANTEDCLIP_UPDATE_TEST_VERSION", "99.0.0")
    rel = up.latest_release("")
    assert rel["version"] == "99.0.0" and rel["asset"]["size"] == len(BIG) and rel["asset"]["url"].startswith("file:")
    got = up.download(rel["asset"], "", tmp_path / "dl" / "WantedClip-Setup.exe")
    assert got.read_bytes() == BIG


def test_the_update_endpoints_the_status_and_the_secret_token(api):
    store = api.app.store
    api.app.updater.fetch = lambda token: {"version": "9.0.0", "tag": "v9.0.0", "notes": "n", "asset": {"name": "WantedClip-Setup.exe", "size": 5, "url": "x"}}
    code, st, _ = api.call("GET", "/api/update")
    assert code == 200 and st["available"] is False and st["current"] and st["can_install"] is False                  # (not the installed app here)
    code, st, _ = api.call("POST", "/api/update/check", {})
    assert code == 200 and st["available"] is True and st["version"] == "9.0.0"
    assert api.call("GET", "/api/status")[1]["update"] == {"available": True, "version": "9.0.0", "phase": "idle"}
    code, err, _ = api.call("POST", "/api/update/install", {})
    assert code == 400 and "installed with WantedClip-Setup.exe" in err["error"]
    # the token: kept, never sent back, never copied into a project
    assert api.call("POST", "/api/settings", {"update_token": "github_pat_ABC-123 <x>"})[1]["update_token_set"] is True
    assert store.settings()["update_token"] == "github_pat_ABC-123x"
    assert "update_token" not in api.call("GET", "/api/settings")[1]
    from wantedclip.gui.server import clean_options
    assert "update_token" not in clean_options({}, store.settings())
    assert api.call("POST", "/api/settings", {"update_auto": False})[1]["update_auto"] is False and api.app.updater.auto() is False
    assert api.call("POST", "/api/settings", {"update_token": ""})[1]["update_token_set"] is False


def test_the_website_version_does_not_update_itself(tmp_path):
    from wantedclip.gui import server as srv
    from wantedclip.gui.store import Store
    assert srv.App(Store(tmp_path / "home"), public=True).updater is None


def test_the_installer_restarts_the_app_after_a_silent_update_and_the_page_offers_the_button():
    iss = (ROOT / "installer" / "WantedClip.iss").read_text(encoding="utf-8")
    assert 'Flags: nowait skipifnotsilent' in iss and 'Flags: nowait postinstall skipifsilent' in iss
    js = (ROOT / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert "'/api/update/install'" in js and "Update now" in js and "paintUpdate" in js and "GitHub token for updates" in js
    assert 'id="update-card"' in (ROOT / "wantedclip" / "gui" / "static" / "index.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------- a copy unpacked from the zip updates itself too

def make_update_zip(path, version="0.3.0", requirements="requests\n", extra=None, top="WantedClip"):
    import zipfile
    files = {f"{top}/wantedclip/__init__.py": f'__version__ = "{version}"\n', f"{top}/Start WantedClip.bat": "@echo off\r\necho NEW\r\n",
             f"{top}/requirements.txt": requirements, f"{top}/README.md": "new readme", f"{top}/wantedclip/newthing.py": "x = 1\n", **(extra or {})}
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return path


def an_old_folder(root):
    (root / "wantedclip").mkdir(parents=True)
    (root / "wantedclip" / "__init__.py").write_text('__version__ = "0.2.0"\n')
    (root / "Start WantedClip.bat").write_text("@echo off\r\necho OLD\r\n")
    (root / "requirements.txt").write_text("requests\n")
    (root / "extras" / "today").mkdir(parents=True)
    (root / "extras" / "today" / "mine.py").write_text("private = True\n")                # not in the zip: must be left alone
    return root


def test_a_release_can_hold_the_installer_the_zip_or_both(github):
    port = github.rsplit(":", 1)[1]
    rel = up.latest_release("goodtoken", "me/proj", github)
    assert rel["zip"] is None and rel["asset"]["name"] == "WantedClip-Setup.exe"                       # only the installer is attached
    FakeGitHub.release["assets"].append({"name": "WantedClip.zip", "state": "uploaded", "size": 99, "url": f"http://127.0.0.1:{port}/assets/2"})
    rel = up.latest_release("goodtoken", "me/proj", github)
    assert rel["zip"]["name"] == "WantedClip.zip" and rel["zip"]["size"] == 99 and rel["asset"]["name"] == "WantedClip-Setup.exe"
    FakeGitHub.release["assets"] = [a for a in FakeGitHub.release["assets"] if a["name"] != "WantedClip-Setup.exe"]
    rel = up.latest_release("goodtoken", "me/proj", github)
    assert rel["asset"] is None and rel["zip"]["name"] == "WantedClip.zip"                              # only the zip: enough for a copy from the zip


def test_a_copy_from_the_zip_is_recognised_and_the_installed_one_is_not(tmp_path):
    root = an_old_folder(tmp_path / "app")
    assert up.can_zip_update(root, "win32") is True and up.can_zip_update(root, "linux") is False        # Windows only
    (root / "WantedClip.exe").write_bytes(b"x")                                                          # the installed layout: it updates with the installer
    assert up.can_zip_update(root, "win32") is False
    assert up.can_zip_update(tmp_path / "empty", "win32") is False


def test_the_update_zip_is_put_over_the_folder_and_nothing_else_is_touched(tmp_path):
    root = an_old_folder(tmp_path / "app")
    calls = []
    count = up.apply_zip(make_update_zip(tmp_path / "u.zip", requirements="requests\nnewpart\n"), root, run=lambda *a, **k: calls.append(a[0]) or __import__("types").SimpleNamespace(returncode=0), python="py")
    assert count >= 4 and '0.3.0' in (root / "wantedclip" / "__init__.py").read_text() and (root / "wantedclip" / "newthing.py").is_file() and (root / "README.md").read_text() == "new readme"
    assert (root / "extras" / "today" / "mine.py").read_text() == "private = True\n"                      # what the zip does not hold stays
    assert "OLD" in (root / "Start WantedClip.bat").read_text()                                         # the start script is never replaced while it may be running
    assert calls and calls[0][:4] == ["py", "-m", "pip", "install"] and calls[0][-1].endswith("requirements.txt")        # the new requirement was installed first
    again = []
    up.apply_zip(make_update_zip(tmp_path / "u2.zip", requirements="requests\nnewpart\n"), root, run=lambda *a, **k: again.append(a) or __import__("types").SimpleNamespace(returncode=0))
    assert again == []                                                                                    # the same requirements: nothing to install


def test_a_failed_install_of_new_parts_changes_nothing_and_a_bad_zip_is_refused(tmp_path):
    import types
    import zipfile
    root = an_old_folder(tmp_path / "app")
    failing = lambda *a, **k: types.SimpleNamespace(returncode=1)
    with pytest.raises(up.UpdateError, match="could not be installed"):
        up.apply_zip(make_update_zip(tmp_path / "u.zip", requirements="a\nb\n"), root, run=failing)
    assert '0.2.0' in (root / "wantedclip" / "__init__.py").read_text() and not (root / "wantedclip" / "newthing.py").exists()
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("WantedClip/wantedclip/__init__.py", "x")                                              # parts missing
        zf.writestr("WantedClip/../escape.txt", "x")
    with pytest.raises(up.UpdateError, match="not what it should be"):
        up.apply_zip(bad, root)
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("WantedClip/wantedclip/__init__.py", "x")
    with pytest.raises(up.UpdateError, match="missing parts"):
        up.apply_zip(bad, root)
    (tmp_path / "junk.zip").write_bytes(b"not a zip at all")
    with pytest.raises(up.UpdateError, match="could not be opened"):
        up.apply_zip(tmp_path / "junk.zip", root)
    assert not (tmp_path / "escape.txt").exists()


def test_the_zip_copy_restarts_through_a_helper_that_waits_for_it_to_end(tmp_path, monkeypatch):
    import sys
    seen = []
    monkeypatch.setattr(up.subprocess, "Popen", lambda args, **k: seen.append((args, k)))
    up.restart_from_zip(tmp_path, pid=4242)
    args, kw = seen[0]
    assert args[:2] == [sys.executable, "-c"] and args[3:] == ["4242", str(tmp_path / "Start WantedClip.bat"), str(tmp_path)] and kw["cwd"] == str(tmp_path)
    assert kw["creationflags"] & 0x01000000 and kw["creationflags"] & 0x08000000                          # out of the app's job (it must outlive this app), with no window
    helper = args[2]
    assert "WaitForSingleObject" in helper and "Start" not in helper.split("subprocess.Popen")[0] and '"startup"' in helper and "STARTF_USESHOWWINDOW" in helper
    compile(helper, "helper", "exec")                                                                     # the helper is valid Python


def test_the_updater_updates_a_copy_from_the_zip_end_to_end(tmp_path):
    from wantedclip.gui.store import Store
    store = Store(tmp_path / "home")
    store.save_settings({"update_token": "tok"})
    rel = {"version": "0.3.0", "tag": "v0.3.0", "notes": "n", "asset": None, "zip": {"name": "WantedClip.zip", "size": 9, "url": "x"}}
    steps = []

    def fetch_file(asset, token, dest, progress, min_size=0):
        steps.append(("download", asset["name"], token, min_size))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"zip")
        return dest
    u = up.Updater(store, "0.2.0", fetch=lambda t: rel, fetch_file=fetch_file, kind=lambda: "zip", can_install=lambda: True,
                   apply=lambda path, root: steps.append(("apply", path.name)) or 7, restart=lambda: steps.append(("restart",)),
                   quit_app=lambda: steps.append(("quit",)), folder=tmp_path / "dl", sleep=lambda s: None, wait_for_installer=0, before_quit=0)
    assert u.check()["kind"] == "zip" and u.public()["can_install"] is True
    u.install()
    for _ in range(100):
        if u.state["phase"] == "idle" and u.state["error"]:
            break
        import time
        time.sleep(0.05)
    assert steps == [("download", "WantedClip.zip", "tok", 50_000), ("apply", "WantedClip.zip"), ("restart",), ("quit",)]       # files, then the helper, then this app ends
    assert "did not start by itself" in u.state["error"]                                                  # (only seen if ending this app did not work)
    no_zip = up.Updater(store, "0.2.0", fetch=lambda t: {**rel, "zip": None, "asset": {"name": "WantedClip-Setup.exe", "size": 1, "url": "x"}},
                        fetch_file=fetch_file, kind=lambda: "zip", can_install=lambda: True, folder=tmp_path / "dl", sleep=lambda s: None, wait_for_installer=0)
    no_zip.check()
    no_zip.install()
    for _ in range(100):
        if no_zip.state["error"]:
            break
        time.sleep(0.05)
    assert "no update file for copies from the zip" in no_zip.state["error"]


def test_a_certificate_python_refuses_is_downloaded_with_windows_own_tool_instead(github, tmp_path, monkeypatch):
    import ssl
    import urllib.error
    rel = up.latest_release("goodtoken", "me/proj", github)
    real_urlopen = up.urllib.request.urlopen

    def refuse_the_signed_address(req, *a, **k):
        if "/blob/" in (req.full_url if hasattr(req, "full_url") else str(req)):
            raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: Missing Authority Key Identifier"))
        return real_urlopen(req, *a, **k)
    monkeypatch.setattr(up.urllib.request, "urlopen", refuse_the_signed_address)
    asked = []

    def windows_download(url, dest):
        asked.append(url)
        dest.write_bytes(BIG)
    path = up.download(rel["asset"], "goodtoken", tmp_path / "a.exe", fallback=windows_download)
    assert path.read_bytes() == BIG and len(asked) == 1 and asked[0].endswith("/blob/abc") and not list(tmp_path.glob("*.part"))
    with pytest.raises(up.UpdateError, match="CERTIFICATE_VERIFY_FAILED"):                              # no fallback (not Windows): the reason is said plainly
        up.download(rel["asset"], "goodtoken", tmp_path / "b.exe", fallback=None)
    other = up.urllib.error.URLError(OSError("connection reset"))
    assert up._is_certificate_problem(other) is False and up._is_certificate_problem(ssl.SSLCertVerificationError("x")) is True


def test_the_updates_connection_checks_the_chain_but_not_the_strict_fine_print():
    import ssl
    ctx = up._ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True                           # still checks who it talks to
    if hasattr(ssl, "VERIFY_X509_STRICT"):
        assert not (ctx.verify_flags & ssl.VERIFY_X509_STRICT)
