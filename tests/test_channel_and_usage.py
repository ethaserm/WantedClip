"""The free ways to get something back from an app that costs nothing: a link to the channel, a switchable line at the end of YouTube descriptions,
a code that takes the WantedClip mark off, and a count of users that is only ever done for people who said yes."""
import json
from pathlib import Path
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import REAL_WATERMARK_ACTIVE
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import promo, stats as st, watermark, ytupload
from wantedclip.gui.store import Store


# ----------------------------------------------------------------------------- the channel and the credit line

def test_the_channel_and_the_line_it_adds_to_descriptions():
    assert promo.CHANNEL_URL == "https://www.youtube.com/@wantedclipapp" and promo.SUBSCRIBE_URL.startswith(promo.CHANNEL_URL)
    assert promo.credit_for({}) == promo.CREDIT_LINE and promo.CHANNEL_URL in promo.CREDIT_LINE and promo.CHANNEL_NAME in promo.CREDIT_LINE
    assert promo.credit_for({"credit_line": True}) == promo.CREDIT_LINE
    assert promo.credit_for({"credit_line": False}) == ""                                      # switched off
    assert promo.credit_for({}, {"id": "c1", "name": "ClipUp"}) == ""                          # a campaign's own rules come first
    pub = promo.public({"credit_line": False})
    assert pub["name"] == "WantedClip" and pub["credit_on"] is False and pub["credit"] == "" and pub["subscribe"] == promo.SUBSCRIBE_URL


def test_a_description_ends_with_the_line_once_and_only_when_asked():
    clip = {"start": 0.0, "end": 30.0, "title": "Cops unite", "post": {"title": "Cops unite", "description": "Wild moment. #gta6", "hashtags": ["gta6"], "edited": True}}
    plain = ytupload.clip_fields(clip, "Typical Gamer")
    assert promo.CREDIT_LINE not in plain["description"]
    f = ytupload.clip_fields(clip, "Typical Gamer", credit=promo.CREDIT_LINE)
    assert f["description"].startswith("Wild moment. #gta6") and f["description"].endswith("\n\n" + promo.CREDIT_LINE) and f["description"].count(promo.CREDIT_LINE) == 1
    again = {**clip, "post": {**clip["post"], "description": f["description"]}}
    assert ytupload.clip_fields(again, "Typical Gamer", credit=promo.CREDIT_LINE)["description"].count(promo.CREDIT_LINE) == 1      # never twice
    bare = {"start": 0.0, "end": 30.0, "title": "x", "post": {"title": "x", "description": "", "edited": True}}
    assert ytupload.clip_fields(bare, "T", credit="Hello")["description"].endswith("Hello")


def test_the_page_knows_about_the_line_and_the_switch_works(api):
    status = api.call("GET", "/api/status")[1]
    assert status["promo"]["name"] == "WantedClip" and status["promo"]["credit_on"] is True and status["promo"]["url"] == promo.CHANNEL_URL
    assert api.call("GET", "/api/youtube")[1]["credit"] == promo.CREDIT_LINE                  # the upload window can say what descriptions end with
    assert api.call("POST", "/api/settings", {"credit_line": False})[0] == 200
    assert api.call("GET", "/api/youtube")[1]["credit"] == "" and api.call("GET", "/api/status")[1]["promo"]["credit_on"] is False
    api.call("POST", "/api/settings", {"credit_line": "no"})                                    # not a real true/false: ignored
    assert api.call("GET", "/api/youtube")[1]["credit"] == ""


# ----------------------------------------------------------------------------- the code that takes the mark off

def test_the_free_code_takes_the_mark_off_and_can_put_it_back(api, tmp_path, monkeypatch):
    monkeypatch.setattr(watermark, "active", REAL_WATERMARK_ACTIVE)                           # (the other tests run without the mark)
    monkeypatch.setenv("WANTEDCLIP_HOME", str(tmp_path / "markhome"))
    monkeypatch.setattr(watermark, "KEY_HASH", watermark.fingerprint("free-code-123"))
    assert api.call("GET", "/api/status")[1]["mark_removed"] is False and watermark.effective("", None)[0] == watermark.WATERMARK_TEXT
    code, err, _ = api.call("POST", "/api/licence", {"code": "not-the-code"})
    assert code == 400 and "not right" in err["error"] and not (tmp_path / "markhome" / "watermark.key").exists()
    code, body, _ = api.call("POST", "/api/licence", {"code": "FREE code 123"})                 # capitals, dashes and spaces do not matter
    assert code == 200 and body["mark_removed"] is True and (tmp_path / "markhome" / "watermark.key").is_file()
    assert api.call("GET", "/api/status")[1]["mark_removed"] is True and watermark.effective("", None)[0] == ""
    code, body, _ = api.call("POST", "/api/licence", {"code": ""})                              # an empty box puts it back
    assert code == 200 and body["mark_removed"] is False and not (tmp_path / "markhome" / "watermark.key").exists() and watermark.effective("", None)[0] == watermark.WATERMARK_TEXT


# ----------------------------------------------------------------------------- the count of users

class Form:
    """A pretend Google Form that keeps every answer."""

    def __init__(self):
        self.answers = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                outer.answers.append({k: v[0] for k, v in urllib.parse.parse_qs(body).items()})
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/formResponse"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


FIELDS = {"id": "entry.1", "version": "entry.2", "os": "entry.3", "name": "entry.4", "counts": "entry.5"}


@pytest.fixture
def form(monkeypatch):
    f = Form()
    monkeypatch.setattr(st, "FORM_URL", f.url)
    monkeypatch.setattr(st, "FIELDS", FIELDS)
    yield f
    f.server.shutdown()


def test_nothing_is_asked_counted_or_sent_until_a_form_is_set_up(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "FORM_URL", "")                                                    # a fork of this app with no form of its own stays quiet
    monkeypatch.setattr(st, "FIELDS", {"id": "", "version": "", "os": "", "name": "", "counts": ""})
    s = st.Stats(Store(tmp_path / "home"))
    assert st.configured() is False and s.state() == {"configured": False, "choice": None, "name": "", "ask": False}
    s.choose(True, "Alex")
    s.note("POST", "/api/projects")
    assert s._load()["counts"] == {} and s.send_if_due() is False


def test_the_shipped_form_is_wired_up():
    assert st.FORM_URL.startswith("https://docs.google.com/forms/d/e/") and st.FORM_URL.endswith("/formResponse")
    assert all(re.fullmatch(r"entry\.\d+", v) for v in st.FIELDS.values()) and len(set(st.FIELDS.values())) == 5 and st.configured() is True


def test_the_question_is_asked_once_and_a_no_sends_and_keeps_nothing(tmp_path, form):
    s = st.Stats(Store(tmp_path / "home"), clock=lambda: 10_000_000.0)
    assert s.state()["ask"] is True and s.state()["choice"] is None
    s.note("POST", "/api/projects")
    assert s._load()["counts"] == {}                                                          # not counted before an answer
    s.choose(True, "Alex")
    s.note("POST", "/api/projects")
    s.note("POST", "/api/projects")
    assert s._load()["counts"] == {"projects": 2}
    after = s.choose(False, "ignored")
    assert after["ask"] is False and after["choice"] is False and after["name"] == "" and s._load()["counts"] == {}
    s.note("POST", "/api/projects")
    assert s._load()["counts"] == {} and s.send_if_due() is False and form.answers == []


def test_only_the_listed_actions_are_counted_and_never_what_was_in_them(tmp_path, form):
    s = st.Stats(Store(tmp_path / "home"))
    s.choose(True)
    for method, path in [("POST", "/api/projects"), ("POST", "/api/projects/0123456789/export"), ("POST", "/api/streams"), ("POST", "/api/streamer/watch"),
                         ("POST", "/api/videoeditor/01234567/export"), ("POST", "/api/streamer/look"), ("GET", "/api/projects"), ("POST", "/api/settings"), ("POST", "/api/youtube/connect"),
                         ("POST", "/api/projects/0123456789/youtube")]:
        s.note(method, path)
    assert s._load()["counts"] == {"projects": 1, "exports": 1, "streams": 2, "editor_exports": 1, "streamer_lookups": 1}
    p = s.payload()
    assert set(p) == {"id", "version", "os", "name", "counts"} and re.fullmatch(r"[0-9a-f]{16}", p["id"]) and p["name"] == ""


def test_the_note_goes_once_a_day_with_exactly_what_was_promised(tmp_path, form):
    now = {"t": 50_000_000.0}
    s = st.Stats(Store(tmp_path / "home"), clock=lambda: now["t"], version="9.9.9")
    s.choose(True, "  Alex <script>  Smith ")
    s.note("POST", "/api/streams")
    assert s.send_if_due() is True and len(form.answers) == 1
    a = form.answers[0]
    assert a["entry.2"] == "9.9.9" and a["entry.4"] == "Alex script Smith" and a["entry.5"] == "Streams watched: 1\nTotal: 1" and a["entry.1"] == s.payload()["id"] and a["entry.3"]
    assert set(a) == {"entry.1", "entry.2", "entry.3", "entry.4", "entry.5"}                    # nothing else goes with it
    assert s.send_if_due() is False                                                            # not again the same day
    s.note("POST", "/api/projects")
    now["t"] += 21 * 3600
    assert s.send_if_due() is True and form.answers[1]["entry.5"] == "Projects started: 1\nTotal: 1"      # what was sent before is not sent again
    assert st.Stats(Store(tmp_path / "home")).payload()["id"] == a["entry.1"]                  # the same random number next time


def test_a_note_that_does_not_arrive_changes_nothing_for_the_person_using_the_app(tmp_path, form):
    def broken(url, fields):
        raise OSError("no internet")
    s = st.Stats(Store(tmp_path / "home"), send=broken)
    s.choose(True)
    s.note("POST", "/api/projects")
    assert s.send_if_due() is False and s._load()["counts"] == {"projects": 1} and s._load()["last_sent"] == 0.0         # kept, to be sent when it works


def test_through_the_page_the_answer_the_counting_and_the_status(api, form):
    status = api.call("GET", "/api/status")[1]["stats"]
    assert status == {"configured": True, "choice": None, "name": "", "ask": True}
    assert api.call("POST", "/api/stats", {"choice": "yes"})[0] == 400
    code, state, _ = api.call("POST", "/api/stats", {"choice": True, "name": "Alex"})
    assert code == 200 and state["choice"] is True and state["name"] == "Alex" and api.call("GET", "/api/status")[1]["stats"]["ask"] is False
    api.call("POST", "/api/streamer/look", {"query": " "})                                     # a counted action (it does not matter that it was refused)
    assert api.app.stats._load()["counts"] == {"streamer_lookups": 1}
    assert api.call("POST", "/api/stats", {"choice": False})[1]["choice"] is False and api.app.stats._load()["counts"] == {}


def test_the_website_version_counts_nobody(tmp_path):
    from wantedclip.gui import server as srv
    assert srv.App(Store(tmp_path / "home"), password="pw", public=True).stats is None


# ----------------------------------------------------------------------------- the question cannot be skipped past, but "No" is always real

def test_the_usage_question_cannot_be_closed_without_an_answer_but_no_thanks_still_works():
    """The one dialog in the app that is not dismissible any other way (no Escape, no click outside, no X): see openModal's "blocking" option
    in app.js. The point is that everyone answers, never that "No" is harder to reach than "Yes" - both are full buttons, and "No thanks"
    sends the choice:false that stats.py treats exactly like any other no (nothing counted, nothing sent, never asked again)."""
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    fn = re.search(r"function openModal\(content, \{ wide = false, onClose, blocking = false \} = \{\}\) \{(.*?)\n\}", js, re.S).group(1)
    assert "if (e.key === 'Escape' && !blocking) close();" in fn and "if (e.target === bg && !blocking) close();" in fn   # blocking really stops both
    ask = re.search(r"function askUsage\(\) \{(.*?)\n\}", js, re.S).group(1)
    assert "{ blocking: true }" in ask                                                          # only this one question uses it
    assert "'No thanks'" in ask and "answer(false)" in ask and "'btn primary'" not in re.search(r"'No thanks'.{0,80}", ask, re.S).group(0)  # a plain, full-size button, not styled to be skipped
    assert re.search(r"openModal\(h\('div'", js).group(0) != ""                                 # (sanity: openModal is still called the usual way elsewhere, i.e. blocking is opt-in, not the default)
    assert "blocking: true" not in js.replace(ask, "")                                           # no other dialog in the app is blocking


def test_the_counts_are_written_in_plain_words_one_per_line():
    assert st.readable({"exports": 4, "projects": 2, "streamer_lookups": 1}) == "Projects started: 2\nClips exported: 4\nStreamers looked up: 1\nTotal: 7"
    assert st.readable({}) == "Opened the app, nothing else counted."


def test_the_discord_invite_is_offered_next_to_the_channel():
    assert promo.DISCORD_URL.startswith("https://discord.gg/") and promo.public({})["discord"] == promo.DISCORD_URL
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "app.js").read_text(encoding="utf-8")
    assert js.count("Join the Discord") == 2                                                  # the Dashboard card and the Settings row
