"""The Downloader and add-on tabs on Colab: a password-protected app on your own session."""
import http.client
import io
import json
import threading
import zipfile

import pytest

from freeopusclip.colab import extract_addon_zip
from freeopusclip.gui import server as srv
from freeopusclip.gui.store import Store

PASSWORD = "pw12345678"
GOOD = "def setup(ctx):\n    ctx.add_route('GET', r'hello', lambda req, qs: req._json({'hi': 1}))\n"


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_the_installer_zip_unpacks_into_extras_and_nothing_else(tmp_path):
    data = _zip({"Install Today.bat": "echo", "today/extension.py": GOOD, "today/plan.py": "x=1", "today/extension.js": "//",
                 "today/__pycache__/plan.pyc": "junk", "today/evil.exe": "MZ", "../outside/extension.py": "bad",
                 "today/../../escape/extension.py": "bad", "Bad Name/extension.py": "bad", "today/.hidden.py": "x"})
    root = tmp_path / "extras"
    assert extract_addon_zip(data, root) == ["today"]
    assert sorted(p.name for p in (root / "today").iterdir()) == ["extension.js", "extension.py", "plan.py"]
    assert [p.name for p in root.iterdir()] == ["today"]
    assert not (tmp_path / "outside").exists() and not (tmp_path / "escape").exists()
    assert extract_addon_zip(_zip({"wrapper/today/extension.py": GOOD}), tmp_path / "e2") == ["today"]      # a wrapper folder is fine
    assert extract_addon_zip(_zip({"readme.txt": "x"}), tmp_path / "e3") == []
    with pytest.raises(ValueError):
        extract_addon_zip(_zip({"big/a.txt": "x" * 100}), tmp_path / "e4", max_bytes=10)


def _start(tmp_path, tabs):
    home = tmp_path / "home"
    (home / "extras" / "good").mkdir(parents=True)
    (home / "extras" / "good" / "extension.py").write_text(GOOD)
    (home / "extras" / "good" / "extension.js").write_text("window.GOOD = 1;")
    app = srv.App(Store(home), password=PASSWORD, public=True, tools=tabs)
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        h = {"Host": "abc.trycloudflare.com", "X-Token": app.token, "Cookie": cookie[0]}
        data = json.dumps(body).encode() if body is not None else None
        if data:
            h.update({"Content-Type": "application/json", "Content-Length": str(len(data))})
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw
    cookie = [""]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    b = json.dumps({"password": PASSWORD}).encode()
    c.request("POST", "/login", body=b, headers={"Host": "abc.trycloudflare.com", "Content-Type": "application/json", "Content-Length": str(len(b))})
    cookie[0] = c.getresponse().getheader("Set-Cookie").split(";")[0]
    return app, server, call


def test_with_tabs_on_the_downloader_and_addons_work_behind_the_password(tmp_path):
    app, server, call = _start(tmp_path, True)
    try:
        assert call("GET", "/api/status")[1]["tools"] is True and call("GET", "/api/status")[1]["public"] is True
        assert call("GET", "/api/downloads")[0] == 200
        assert call("GET", "/api/extensions")[1] == [{"name": "good", "js": ["extension.js"], "css": []}]
        assert call("GET", "/api/x/good/hello")[1] == {"hi": 1}
        assert call("GET", "/media/x/good/extension.js")[0] == 200
        assert call("POST", "/api/downloads/abc/open-folder")[0] in (404, 501)               # no folder to open on a link
    finally:
        server.shutdown()


def test_with_tabs_off_it_stays_the_plain_website_version(tmp_path):
    app, server, call = _start(tmp_path, False)
    try:
        assert call("GET", "/api/status")[1]["tools"] is False
        assert call("GET", "/api/downloads")[0] == 501
        assert app.extensions == [] and call("GET", "/api/x/good/hello")[0] == 404
    finally:
        server.shutdown()


def test_a_download_can_be_used_for_a_project_but_other_server_files_cannot(tmp_path):
    app, server, call = _start(tmp_path, True)
    try:
        done = app.fetcher.dir / "d1"
        done.mkdir(parents=True)
        (done / "clip.mp4").write_bytes(b"x" * 20)
        assert call("POST", "/api/projects", {"path": str(done / "clip.mp4"), "options": {}})[0] in (200, 201, 400)
        code, body = call("POST", "/api/projects", {"path": str(done / "clip.mp4"), "options": {}})
        assert "Upload your video" not in json.dumps(body)                                    # not refused for being outside uploads
        secret = tmp_path / "secret.mp4"
        secret.write_bytes(b"x")
        code, body = call("POST", "/api/projects", {"path": str(secret), "options": {}})
        assert code == 400 and "Upload your video" in json.dumps(body)                        # other files on the server stay off limits
    finally:
        server.shutdown()
