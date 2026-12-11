"""The stream radar: finds big live streams, tells you, and starts watching them. All the network parts are faked."""
import json
import sys
import threading
import time
import types
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from wantedclip.gui import radar as rd
from wantedclip.gui.radar import Radar, RadarError, clean_settings, expand_terms, matches, split_keywords
from wantedclip.gui.store import Store


class FakeStreams:
    def __init__(self):
        self.calls, self.stopped, self.watches = [], [], []
        self.full = False
        self.clock = time.time

    def start(self, url, **kw):
        if self.full:
            raise ValueError("You can watch up to 3 streams at once. Stop one first.")
        w = {"id": f"w{len(self.calls) + 1}", "url": url, "status": "waiting", "source": kw.get("source", ""), "started": self.clock(), "name": kw.get("name", "")}
        self.calls.append((url, kw))
        self.watches.append(w)
        return w

    def list(self):
        return list(self.watches)

    def stop(self, wid):
        self.stopped.append(wid)
        for w in self.watches:
            if w["id"] == wid:
                w["status"] = "stopping"


def entry(i, title="GTA 6 LAUNCH DAY", viewers=2000, channel="Streamer"):
    return {"id": i, "url": f"https://www.youtube.com/watch?v={i}", "title": title, "channel": channel, "viewers": viewers}


@pytest.fixture
def radar(tmp_path):
    clock = {"t": 1000.0}
    r = Radar(Store(tmp_path / "home"), FakeStreams(), clock=lambda: clock["t"])
    r.clock_box = clock
    r.streams.clock = lambda: clock["t"]
    r.free_bytes = lambda: 500 * 1024 ** 3
    r.sent = []
    r.send_phone = lambda topic, title, text, url: r.sent.append((topic, title, text, url))
    r.search_youtube = lambda q: [entry("aaa111"), entry("bbb222", title="Minecraft with chat", viewers=9000), entry("ccc333", viewers=120)]
    r.details_youtube = lambda url: None
    r.save({"auto_watch": True})
    return r


# ----------------------------------------------------------------------------- words and settings

def test_the_game_is_found_whichever_way_it_is_spelled():
    terms = expand_terms("gta 6")
    for text in ("GTA 6 launch", "GTA VI gameplay", "gta6 stream", "Grand Theft Auto VI day one", "GTA-VI"):
        assert matches(text, terms), text
    for text in ("GTA vice city", "gta 60 fps", "GTA V roleplay", "Minecraft"):
        assert not matches(text, terms), text
    assert split_keywords(" GTA 6,gta  vi\n, gta 6 ,") == ["gta 6", "gta vi"]


def test_settings_are_kept_within_sensible_limits():
    s = clean_settings({"min_viewers": -5, "max_auto": 99, "every": 1, "max_hours": 100, "keywords": "GTA 6, Rockstar", "on": True, "bogus": 1}, {})
    assert (s["min_viewers"], s["max_auto"], s["every"], s["max_hours"]) == (0, 12, 2, 12) and s["keywords"] == "gta 6, rockstar" and s["on"] is True
    with pytest.raises(ValueError):
        clean_settings({"keywords": " , "}, {})
    with pytest.raises(ValueError):
        clean_settings({"ntfy": "has spaces!"}, {})
    assert clean_settings({"ntfy": "my-secret-topic-123"}, {})["ntfy"] == "my-secret-topic-123"
    kept = clean_settings({"twitch_id": "abc123", "twitch_secret": "sec456"}, {})
    assert clean_settings({"twitch_id": "abc123", "twitch_secret": ""}, kept)["twitch_secret"] == "sec456"       # an empty box keeps the saved secret
    assert clean_settings({"clear_twitch": True}, kept)["twitch_id"] == ""
    with pytest.raises(ValueError):
        clean_settings({"twitch_id": "bad key!"}, {})


def test_the_secret_never_leaves_the_computer_in_the_state(radar):
    radar.save({"twitch_id": "abc123", "twitch_secret": "topsecret99"})
    text = json.dumps(radar.state())
    assert "topsecret99" not in text and radar.state()["settings"]["twitch_secret_set"] is True
    assert radar.settings()["twitch_secret"] == "topsecret99"


# ----------------------------------------------------------------------------- looking and telling

def test_a_big_matching_stream_is_announced_and_watched_once(radar):
    radar.save({"min_viewers": 500, "ntfy": "my-secret-topic-123"})
    radar.check()
    assert [i["id"] for i in radar.found.values()] == ["aaa111", "ccc333"]                  # the Minecraft stream does not match
    assert radar.found["yt:aaa111"]["big"] and not radar.found["yt:ccc333"]["big"]
    live = [e for e in radar.events if e["kind"] == "live"]
    assert len(live) == 1 and "2,000 watching" in live[0]["text"] and live[0]["url"].endswith("aaa111")
    assert radar.sent == [("my-secret-topic-123", "Stream is live", live[0]["text"], live[0]["url"])]
    (url, kw), = radar.streams.calls
    assert url.endswith("aaa111") and kw["auto_export"] is True and kw["lookback"] == 1000 and kw["sensitivity"] == 75 and kw["autoclip"] == 60
    assert any(e["kind"] == "watching" for e in radar.events)
    radar.check()                                                                           # looking again says nothing new
    assert len(radar.streams.calls) == 1 and len([e for e in radar.events if e["kind"] == "live"]) == 1 and len(radar.sent) == 1


def test_it_can_just_tell_you_without_watching(radar):
    radar.save({"auto_watch": False})
    radar.check()
    assert radar.streams.calls == [] and [e["kind"] for e in radar.events] == ["live"]


def test_the_limit_the_disk_and_the_stream_you_already_watch_are_respected(radar):
    radar.search_youtube = lambda q: [entry("a1"), entry("b2"), entry("c3")]
    radar.save({"max_auto": 2})
    radar.check()
    assert [c[0][-2:] for c in radar.streams.calls] == ["a1", "b2"]                          # the third waits: two at once is the limit
    assert any("limit is 2" in e["text"] for e in radar.events)
    r2 = Radar(Store(radar.store.root.parent / "home2"), FakeStreams())
    r2.search_youtube = radar.search_youtube
    r2.send_phone = lambda *a: None
    r2.save({"auto_watch": True})
    r2.free_bytes = lambda: 2 * 1024 ** 3
    r2.check()
    assert r2.streams.calls == [] and any("GB is free" in e["text"] for e in r2.events if e["kind"] == "error")
    r3 = Radar(Store(radar.store.root.parent / "home3"), FakeStreams())
    r3.search_youtube, r3.send_phone, r3.free_bytes = radar.search_youtube, (lambda *a: None), (lambda: 10 ** 12)
    r3.save({"auto_watch": True})
    r3.streams.watches.append({"id": "mine", "url": "https://www.youtube.com/watch?v=a1", "status": "recording"})
    r3.check()
    assert [c[0][-2:] for c in r3.streams.calls] == ["b2", "c3"] and r3.found["yt:a1"]["big"]


def test_a_full_app_is_reported_not_crashed(radar):
    radar.streams.full = True
    radar.check()
    assert any(e["kind"] == "error" and "up to 3 streams" in e["text"] for e in radar.events)


def test_the_audience_is_looked_up_when_the_search_gave_none(radar):
    radar.search_youtube = lambda q: [entry("n1", viewers=None), entry("n2", viewers=None), entry("n3", viewers=None)]
    radar.details_youtube = lambda url: {"n1": {"live": True, "viewers": 4000, "title": "x", "channel": "Found Out"}, "n2": {"live": False, "viewers": None, "title": "", "channel": ""}}.get(url[-2:])
    radar.check()
    assert [i["id"] for i in radar.found.values()] == ["n1"] and radar.found["yt:n1"]["viewers"] == 4000      # n2 is not live, n3 could not be read


def test_a_watch_is_stopped_after_the_hours_you_chose(radar):
    radar.save({"max_hours": 2, "auto_watch": True})
    radar.check()
    wid = radar.streams.calls and radar.streams.watches[0]["id"]
    radar.clock_box["t"] += 2 * 3600 + 5
    radar.check()
    assert radar.streams.stopped == [wid] and any("after 2 hours" in e["text"] for e in radar.events)
    radar.streams.watches[0]["status"] = "stopped"
    radar.search_youtube = lambda q: [entry("zzz999")]
    radar.check()
    assert radar.streams.calls[-1][0].endswith("zzz999")                                      # a free place again


def test_a_youtube_problem_is_shown_and_the_rest_carries_on(radar, tmp_path):
    def boom(q):
        raise RadarError("YouTube is asking this computer to prove it is not a robot.")
    radar.search_youtube = boom
    radar.fetch_twitch = lambda cid, secret, terms, logins=(), anything=False: [{"id": "99", "url": "https://www.twitch.tv/big", "title": "GTA 6 day one", "channel": "Big", "viewers": 7000}]
    radar.save({"twitch_id": "abc", "twitch_secret": "def"})
    radar.check()
    st = radar.state()["status"]
    assert "robot" in st["youtube"] and st["twitch"] == "1 live"
    assert radar.streams.calls[0][0] == "https://www.twitch.tv/big"


def test_a_phone_that_cannot_be_reached_does_not_stop_anything(radar):
    def fail(*a):
        raise OSError("no route")
    radar.send_phone = fail
    radar.save({"ntfy": "my-secret-topic-123"})
    radar.check()
    assert radar.streams.calls and "couldn't send to your phone" in radar.status["phone"]


def test_events_can_be_read_from_a_point(radar):
    radar.check()
    everything = radar.events_since(0)
    assert everything["events"] and everything["last"] == everything["events"][-1]["id"]
    assert radar.events_since(everything["last"])["events"] == []


def test_watch_it_by_hand_even_when_it_is_small(radar):
    radar.save({"auto_watch": False})
    radar.check()
    radar.watch_now("yt:ccc333")
    assert radar.streams.calls[0][0].endswith("ccc333")
    with pytest.raises(ValueError):
        radar.watch_now("yt:ccc333")
    with pytest.raises(KeyError):
        radar.watch_now("yt:gone")
    assert [i["watching"] for i in radar.state()["live"]] == [False, True]


def test_the_loop_starts_and_stops_with_the_switch(radar):
    radar.search_youtube = lambda q: []
    radar.save({"on": True, "every": 60})
    t0 = time.time()
    while radar.status["last"] == 0 and time.time() - t0 < 5:
        time.sleep(0.02)
    assert radar.state()["running"] and radar.status["last"] > 0
    radar.save({"on": False})
    assert radar._halt.is_set()
    radar.save({"on": True})                                                                 # on again straight away: one new loop, not two
    assert not radar._halt.is_set()
    radar.save({"on": False})


# ----------------------------------------------------------------------------- the real parsers, with fake servers and a fake yt-dlp

def test_the_youtube_search_asks_for_live_streams_and_reads_the_answer(monkeypatch):
    asked = {}

    class Y:
        def __init__(self, opts):
            asked["opts"] = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            asked["url"] = url
            return {"entries": [{"id": "x1", "title": "GTA 6", "channel": "A", "view_count": 1234, "live_status": "is_live"},
                                {"id": "x2", "title": "later", "uploader": "B", "view_count": None, "live_status": "is_upcoming"},
                                {"id": "x3", "title": "no count", "uploader": "C"}, {"title": "no id"}]}
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=Y))
    got = rd.yt_search("gta 6", {"js_runtimes": {}})
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(asked["url"]).query)
    assert q["search_query"] == ["gta 6"] and q["sp"] == ["EgJAAQ=="]                          # YouTube's own "Live" filter
    assert asked["opts"]["extract_flat"] is True and "js_runtimes" in asked["opts"]
    assert got == [{"id": "x1", "url": "https://www.youtube.com/watch?v=x1", "title": "GTA 6", "channel": "A", "viewers": 1234},
                   {"id": "x3", "url": "https://www.youtube.com/watch?v=x3", "title": "no count", "channel": "C", "viewers": None}]


def test_a_youtube_robot_check_is_explained(monkeypatch):
    class Y:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, *a, **k): raise Exception("ERROR: [youtube] Sign in to confirm you're not a bot")
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=Y))
    with pytest.raises(RadarError) as e:
        rd.yt_search("gta 6", {})
    assert "prove it is not a robot" in str(e.value)


class FakeTwitch:
    def __init__(self):
        self.hits = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                form = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                outer.hits.append(("token", form))
                if form["client_secret"] != ["right-secret"]:
                    return self._send(403, {"message": "invalid client secret"})
                self._send(200, {"access_token": "tok1", "expires_in": 3600})

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                q = urllib.parse.parse_qs(u.query)
                assert self.headers["Authorization"] == "Bearer tok1" and self.headers["Client-Id"] == "my-id"
                outer.hits.append((u.path, q))
                if u.path.endswith("/search/categories"):
                    names = {"gta 6": [{"id": "11", "name": "Grand Theft Auto VI"}], "grand theft auto": [{"id": "11", "name": "Grand Theft Auto VI"}, {"id": "22", "name": "Grand Theft Auto V"}, {"id": "33", "name": "Just Chatting"}]}
                    return self._send(200, {"data": names.get(q["query"][0], [])})
                self._send(200, {"data": [
                    {"id": "s1", "user_login": "bigguy", "user_name": "BigGuy", "game_name": "Grand Theft Auto VI", "title": "day one!", "viewer_count": 9000, "type": "live"},
                    {"id": "s2", "user_login": "rp", "user_name": "RP", "game_name": "Grand Theft Auto V", "title": "roleplay night", "viewer_count": 8000, "type": "live"},
                    {"id": "s3", "user_login": "small", "user_name": "Small", "game_name": "Grand Theft Auto V", "title": "GTA 6 talk", "viewer_count": 40, "type": "live"}]})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def test_twitch_through_its_official_api():
    fake = FakeTwitch()
    try:
        tw = rd.Twitch(api=fake.base + "/helix", auth=fake.base + "/token")
        got = tw.live("my-id", "right-secret", expand_terms("gta 6"))
        assert [(g["channel"], g["viewers"], g["url"]) for g in got] == [("BigGuy", 9000, "https://www.twitch.tv/bigguy"), ("Small", 40, "https://www.twitch.tv/small")]
        streams_call = [h for h in fake.hits if h[0].endswith("/streams")][0]
        assert sorted(streams_call[1]["game_id"]) == ["11", "22"]                          # the two Grand Theft Auto categories, not "Just Chatting"
        tw.live("my-id", "right-secret", ["gta 6"])
        assert sum(1 for h in fake.hits if h[0] == "token") == 1                         # the token is reused
        with pytest.raises(RadarError) as e:
            rd.Twitch(api=fake.base + "/helix", auth=fake.base + "/token").live("my-id", "wrong", ["gta 6"])
        assert "invalid client secret" in str(e.value) and "Client ID and Secret" in str(e.value)
    finally:
        fake.server.shutdown()


# ----------------------------------------------------------------------------- inside the app

from wantedclip.gui import server as srv  # noqa: E402


@pytest.fixture
def api(tmp_path):
    app = srv.App(Store(tmp_path / "home"))
    app.radar.search_youtube = lambda q: [entry("aaa111", viewers=3000)]
    app.radar.send_phone = lambda *a: None
    app.radar.free_bytes = lambda: 10 ** 12
    app.streams.start = lambda url, **kw: {"id": "w1", "url": url, "status": "waiting"}
    server = srv.make_server(app, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(method, path, body=None):
        import urllib.error
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers={"X-Token": app.token, "Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    call.app = app
    yield call
    app.radar._halt.set()
    server.shutdown()


def test_the_radar_through_the_page(api):
    code, st = api("GET", "/api/radar")
    assert code == 200 and st["settings"]["on"] is False and st["settings"]["keywords"].startswith("gta 6") and st["live"] == []
    code, err = api("POST", "/api/radar", {"keywords": " "})
    assert code == 400 and "at least one word" in err["error"]
    code, st = api("POST", "/api/radar", {"min_viewers": 1000, "auto_watch": False})
    assert code == 200 and st["settings"]["min_viewers"] == 1000
    api("POST", "/api/radar/check", {})
    for _ in range(100):
        st = api("GET", "/api/radar")[1]
        if st["status"]["last"]:
            break
        time.sleep(0.05)
    assert [i["id"] for i in st["live"]] == ["aaa111"] and st["live"][0]["big"] and st["events"][0]["kind"] == "live"
    code, w = api("POST", "/api/radar/watch", {"key": "yt:aaa111"})
    assert code == 201 and w["id"] == "w1"
    assert api("POST", "/api/radar/watch", {"key": "yt:nope"})[0] == 404
    ev = api("GET", "/api/radar/events?since=0")[1]
    assert ev["events"] and api("GET", f"/api/radar/events?since={ev['last']}")[1]["events"] == []


def test_the_website_version_has_no_radar(tmp_path):
    app = srv.App(Store(tmp_path / "home"), password="pw", public=True)
    assert app.radar is None


def test_by_default_a_watch_is_never_stopped_by_the_clock(radar):
    assert radar.settings()["max_hours"] == 0 and radar.settings()["max_auto"] == 4
    radar.check()
    radar.clock_box["t"] += 500 * 3600                                                  # three weeks later and the stream is still watched
    radar.check()
    assert radar.streams.stopped == [] and not any("Stopped watching" in e["text"] for e in radar.events)
    radar.save({"max_hours": 0, "max_auto": 12})
    assert radar.settings()["max_auto"] == 12


def test_a_watch_that_is_trying_again_still_counts_as_running(radar):
    radar.check()
    radar.streams.watches[0]["status"] = "retrying"
    radar.clock_box["t"] += 10
    radar.check()
    assert len(radar._radar_watches()) == 1                                             # not forgotten, not started a second time
    assert len(radar.streams.calls) == 1


def test_an_announced_stream_is_not_announced_again_after_the_app_is_restarted(radar):
    radar.check()
    again = Radar(radar.store, FakeStreams())
    again.search_youtube, again.send_phone, again.free_bytes = radar.search_youtube, (lambda *a: None), (lambda: 10 ** 12)
    again.check()
    assert [e for e in again.events if e["kind"] == "live"] == [] and again.streams.calls == []                  # it already told you, last time
    assert {"yt:aaa111"} <= again.alerted


def test_watches_the_radar_started_still_count_after_a_restart(radar):
    """The radar's watches carry the word "radar", which the app remembers, so the limit and the clock still apply."""
    radar.save({"max_auto": 1})
    radar.check()
    assert [w["source"] for w in radar.streams.watches] == ["radar"]
    radar.search_youtube = lambda q: [entry("zzz999")]
    radar.check()
    assert len(radar.streams.calls) == 1 and any("limit is 1" in e["text"] for e in radar.events)


def test_when_you_are_late_both_watch_it_and_the_automatic_watch_go_back_as_far_as_you_chose(radar):
    assert radar.settings()["lookback"] == 1000                                              # the whole stream, unless you say otherwise
    radar.save({"lookback": 60, "auto_watch": False})
    radar.check()
    radar.watch_now("yt:aaa111")
    assert radar.streams.calls[-1][1]["lookback"] == 60
    for bad in (7, "15", True, None, 5000):                                                  # only the offered choices are kept
        radar.save({"lookback": bad})
        assert radar.settings()["lookback"] == 60
    radar.save({"lookback": 0})
    assert radar.settings()["lookback"] == 0
    radar.save({"lookback": 180, "auto_watch": True})
    radar.search_youtube = lambda q: [entry("zzz999")]
    radar.check()
    assert radar.streams.calls[-1][0].endswith("zzz999") and radar.streams.calls[-1][1]["lookback"] == 180 and radar.streams.calls[-1][1]["source"] == "radar"


def test_nothing_is_recorded_by_itself_until_you_switch_that_on(tmp_path):
    r = Radar(Store(tmp_path / "home"), FakeStreams())
    r.send_phone = lambda *a: None
    r.free_bytes = lambda: 10 ** 12
    r.search_youtube = lambda q: [entry("aaa111")]
    assert r.settings()["auto_watch"] is False                                                # off for a new radar
    r.check()
    assert r.streams.calls == [] and any(e["kind"] == "live" for e in r.events)               # it tells you, it does not record
    r.watch_now("yt:aaa111")
    assert len(r.streams.calls) == 1                                                          # Watch it still does
    r.path.write_text(json.dumps({"auto_watch": True, "min_viewers": 500}), encoding="utf-8")   # a file from an earlier version: it was on
    assert r.settings()["auto_watch"] is False
    r.save({"auto_watch": True})                                                              # switched on by you: kept
    assert r.settings()["auto_watch"] is True and Radar(r.store, FakeStreams()).settings()["auto_watch"] is True
    r.save({"keywords": "gta 6"})
    assert r.settings()["auto_watch"] is True
    r.save({"auto_watch": False})
    assert Radar(r.store, FakeStreams()).settings()["auto_watch"] is False


def test_a_huge_stream_that_a_plain_search_buries_is_found_by_the_most_viewed_search(monkeypatch):
    asked = {}

    class Y:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            asked["url"] = url
            return {"entries": []}
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=Y))
    rd.yt_search("gta 6", {}, 40, "views")
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(asked["url"]).query)["sp"] == ["CAMSAkAB"]      # live, sorted by view count
    import base64
    assert base64.b64decode("CAMSAkAB") == b"\x08\x03" + base64.b64decode("EgJAAQ==")                  # the sort, then the very same live filter as before


def test_the_radar_asks_for_the_words_big_streams_use_and_lists_the_biggest_first(radar):
    asked = []

    def search(q):
        asked.append(q)
        if q == "gta 6 early access":
            return [entry("big999", title="PLAYING GTA 6 EARLY ACCESS GAMEPLAY GET IN HERE!", viewers=251000, channel="IShowSpeed")]
        if q == "gta vi":
            raise RadarError("couldn't look")                                         # one search failing does not stop the others
        return [entry("aaa111", viewers=2000)]
    radar.search_youtube = search
    radar.save({"auto_watch": False})
    radar.check()
    assert {"gta 6", "gta vi", "grand theft auto vi", "gta 6 early access", "gta 6 gameplay", "gta 6 launch", "gta 6 live"} <= set(asked)
    live = [i["id"] for i in radar.found.values()]
    assert live[0] == "big999" and "aaa111" in live and radar.found["yt:big999"]["big"]
    radar.search_youtube = lambda q: (_ for _ in ()).throw(RadarError("YouTube said no"))
    radar.check()
    assert "YouTube said no" in radar.status["youtube"]                                # every search failing is reported


def test_the_radar_does_not_start_a_recording_when_the_disk_would_be_full_within_hours(radar):
    radar.streams.disk_info = lambda: {"free": 100 * 1024 ** 3, "rate_per_hour": 40 * 1024 ** 3, "hours_left": 2.5}
    radar.save({"auto_watch": True})
    radar.check()
    assert radar.streams.calls == [] and any("full in about 2.5 hours" in e["text"] for e in radar.events if e["kind"] == "error")
    radar.streams.disk_info = lambda: {"free": 100 * 1024 ** 3, "rate_per_hour": 5 * 1024 ** 3, "hours_left": 20.0}
    radar.found.clear()
    radar.alerted.clear()
    radar.check()
    assert len(radar.streams.calls) == 1                                                  # plenty of room: it records as before


def test_the_radar_looks_every_two_minutes_and_an_old_five_becomes_two_once(radar):
    assert radar.settings()["every"] == 2                                                    # the new default
    radar.path.write_text(json.dumps({"every": 5, "on": False}), encoding="utf-8")           # what an earlier version saved
    assert radar.settings()["every"] == 2                                                    # moved to 2 minutes
    radar.save({"every": 10})                                                                # now your own choice: kept
    assert radar.settings()["every"] == 10 and radar.settings()["every_v"] == 2
    radar.save({"every": 1})
    assert radar.settings()["every"] == 2                                                    # nothing faster than 2 minutes


# ----------------------------------------------------------------------------- the most watched live streams right now (no words needed)

def tw(login, viewers, title="just chatting", game="Just Chatting"):
    return {"id": login, "url": f"https://www.twitch.tv/{login}", "title": title, "channel": login.title(), "viewers": viewers, "game": game}


def test_the_most_watched_streams_come_from_both_sites_biggest_first_and_skip_24_7_channels(radar):
    radar.top_twitch_public = lambda limit: [tw("kaicenat", 180000, "MOVIE MARATHON"), tw("xqc", 60000)]
    radar.top_youtube_search = lambda q, limit: [entry("yt1", "IShowSpeed live", 120000, "IShowSpeed"), entry("yt2", "lofi hip hop radio 24/7 beats to relax", 90000, "Lofi Girl"),
                                                 entry("yt3", "News LIVE", 80000, "News"), entry("yt4", "no audience count", None)]
    radar.streams.watches.append({"id": "w9", "url": "https://www.twitch.tv/xqc", "status": "recording"})
    r = radar.top_live()
    assert [(i["platform"], i["channel"]) for i in r["items"]] == [("twitch", "Kaicenat"), ("youtube", "IShowSpeed"), ("twitch", "Xqc")]
    assert r["items"][0]["viewers"] == 180000 and r["problems"] == []
    assert [i["watching"] for i in r["items"]] == [False, False, True]              # the one you already record says so


def test_the_most_watched_list_uses_the_twitch_key_when_there_is_one_and_says_what_failed(radar):
    radar.save({"twitch_id": "cid", "twitch_secret": "sec"})
    used = []
    radar.top_twitch_key = lambda cid, secret, limit: used.append((cid, secret)) or [tw("kaicenat", 5000)]
    radar.top_twitch_public = lambda limit: pytest.fail("the public list must not be used when there is a key")

    def broken(q, limit):
        raise RadarError("Couldn't reach YouTube from this computer.")
    radar.top_youtube_search = broken
    r = radar.top_live()
    assert used == [("cid", "sec")] and [i["channel"] for i in r["items"]] == ["Kaicenat"]
    assert r["problems"] == ["YouTube: Couldn't reach YouTube from this computer."]


def test_the_most_watched_list_is_kept_for_two_minutes(radar):
    calls = []
    radar.top_twitch_public = lambda limit: calls.append(1) or [tw("a", 10)]
    radar.top_youtube_search = lambda q, limit: []
    radar.top_live()
    radar.top_live()
    assert len(calls) == 1
    radar.clock_box["t"] += 121
    radar.top_live()
    assert len(calls) == 2
    radar.top_live(fresh=True)
    assert len(calls) == 3


def test_the_public_twitch_list_is_read_from_twitchs_answer():
    answer = {"data": {"streams": {"edges": [{"node": {"id": "1", "title": "MOVIE NIGHT", "viewersCount": 150000, "broadcaster": {"login": "kaicenat", "displayName": "KaiCenat"},
                                                       "game": {"displayName": "Just Chatting"}}},
                                             {"node": {"id": "2", "title": "no login", "viewersCount": 5, "broadcaster": {}}}]}}}
    sent = {}
    got = rd.twitch_top_public(30, post=lambda url, headers, body: sent.update(url=url, headers=headers, body=json.loads(body)) or answer)
    assert got == [{"id": "1", "url": "https://www.twitch.tv/kaicenat", "title": "MOVIE NIGHT", "channel": "KaiCenat", "viewers": 150000, "game": "Just Chatting"}]
    assert sent["url"] == rd.TWITCH_GQL and sent["headers"]["Client-Id"] and "streams(first: 30)" in sent["body"]["query"]
    with pytest.raises(RadarError):
        rd.twitch_top_public(30, post=lambda *a: {"data": {"streams": {"edges": []}}})
