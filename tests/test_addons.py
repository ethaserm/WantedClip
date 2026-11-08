"""Private add-ons: a folder on your own computer can add routes and a tab, and a broken one is skipped."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from freeopusclip.gui import server as srv
from freeopusclip.gui.store import Store

GOOD = '''
def setup(ctx):
    def hello(req, qs, who):
        req._json({"hello": who, "home": str(ctx.store.root.name), "addon": ctx.name})
    ctx.add_route("GET", r"hello/([a-z]+)", hello)
'''


def start(tmp_path, public=False, password=None):
    home = tmp_path / "home"
    extras = home / "extras"
    (extras / "good").mkdir(parents=True)
    (extras / "good" / "extension.py").write_text(GOOD)
    (extras / "good" / "extension.js").write_text("window.GOOD_LOADED = true;")
    (extras / "good" / "extension.css").write_text("body{}")
    (extras / "good" / "notes.txt").write_text("not for the browser")
    (extras / "broken").mkdir()
    (extras / "broken" / "extension.py").write_text("def setup(ctx):\n    raise RuntimeError('oops')\n")
    (extras / "BadName").mkdir()                                     # not a valid add-on name: ignored
    (extras / "BadName" / "extension.py").write_text(GOOD)
    app = srv.App(Store(home), password=password, public=public)
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(path, token=True, host=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"X-Token": app.token} if token else {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    return app, server, call


@pytest.fixture
def local(tmp_path):
    app, server, call = start(tmp_path)
    yield app, call
    server.shutdown()


def test_a_good_addon_is_listed_and_its_route_works(local):
    app, call = local
    code, body = call("/api/extensions")
    assert code == 200 and json.loads(body) == [{"name": "good", "js": ["extension.js"], "css": ["extension.css"]}]
    code, body = call("/api/x/good/hello/world")
    assert code == 200 and json.loads(body) == {"hello": "world", "home": "home", "addon": "good"}
    assert call("/api/x/good/hello/WORLD")[0] == 404                      # only what the add-on registered
    assert call("/api/x/other/hello/world")[0] == 404


def test_only_js_and_css_files_are_sent_to_the_browser_and_only_with_the_token(local):
    _, call = local
    assert call("/media/x/good/extension.js")[1] == b"window.GOOD_LOADED = true;"
    assert call("/media/x/good/extension.css")[0] == 200
    assert call("/media/x/good/extension.py")[0] == 404                   # the Python code is never served
    assert call("/media/x/good/notes.txt")[0] == 404
    assert call("/media/x/good/..%2F..%2Fsettings.json")[0] == 404
    assert call("/media/x/good/missing.js")[0] == 404 and call("/media/x/nope/extension.js")[0] == 404
    assert call("/media/x/good/extension.js", token=False)[0] == 403


def test_a_broken_addon_is_skipped_and_the_app_still_works(local):
    app, call = local
    assert [e["name"] for e in app.extensions] == ["good"]                # "broken" raised in setup, "BadName" is not a valid name
    assert call("/api/projects")[0] == 200


def test_the_website_version_never_loads_addons(tmp_path):
    app, server, call = start(tmp_path, public=True, password="pw")
    try:
        assert app.extensions == [] and app.addon_routes == []
        assert call("/api/x/good/hello/world")[0] in (401, 403, 404) and call("/media/x/good/extension.js")[0] in (401, 403, 404)
    finally:
        server.shutdown()


def test_no_extras_folder_means_no_addons(tmp_path):
    app = srv.App(Store(tmp_path / "empty"))
    server = srv.make_server(app, port=0)
    try:
        assert app.extensions == []
    finally:
        server.server_close()
