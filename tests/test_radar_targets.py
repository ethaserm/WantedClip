"""The radar looks for what you choose: words or a tag, streamers you name, or any big stream (not only GTA). The network parts are faked."""
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_radar import FakeStreams, api, entry  # noqa: F401  (the fakes and the app fixture live in test_radar.py)

from wantedclip.gui import radar as rd
from wantedclip.gui.radar import Radar, RadarError, clean_settings, parse_streamer, same_channel, split_streamers
from wantedclip.gui.store import Store


@pytest.fixture
def radar(tmp_path):
    r = Radar(Store(tmp_path / "home"), FakeStreams(), clock=lambda: 1000.0)
    r.free_bytes = lambda: 500 * 1024 ** 3
    r.sent = []
    r.send_phone = lambda topic, title, text, url: r.sent.append((topic, title, text, url))
    r.alert_async = False
    asked = {"search": [], "streamer": [], "details": [], "twitch_details": []}
    r.asked = asked
    r.search_youtube = lambda q: asked["search"].append(q) or []
    r.search_streamer = lambda q: asked["streamer"].append(q) or []
    r.details_youtube = lambda url: asked["details"].append(url)
    r.details_twitch = lambda url: asked["twitch_details"].append(url)
    return r


# ----------------------------------------------------------------------------- understanding what you typed

def test_streamers_are_understood_from_names_handles_and_links():
    assert split_streamers(" Kai Cenat,xqc\n, kai  cenat ,@Ibai") == ["Kai Cenat", "xqc", "@Ibai"]                   # no repeats, spaces tidied
    assert len(split_streamers(",".join(f"s{i}" for i in range(40)))) == 20
    assert parse_streamer("Kai Cenat") == {"name": "kai cenat", "twitch": "kaicenat", "youtube": ""}                  # a name: a Twitch login to try and a YouTube search
    assert parse_streamer("xQc")["twitch"] == "xqc"
    assert parse_streamer("@Ibai") == {"name": "ibai", "twitch": "ibai", "youtube": "https://www.youtube.com/@Ibai/live"}   # a handle is also a channel address
    assert parse_streamer("https://www.twitch.tv/Kaicenat/videos")["twitch"] == "kaicenat"
    assert parse_streamer("twitch.tv/xqc") == {"name": "xqc", "twitch": "xqc", "youtube": ""}
    assert parse_streamer("https://www.youtube.com/@MrBeast/streams") == {"name": "mrbeast", "twitch": "", "youtube": "https://www.youtube.com/@MrBeast/live"}
    assert parse_streamer("https://www.youtube.com/channel/UCX6OQ3DkcsbYNE6H8uQQuVA")["youtube"].endswith("/channel/UCX6OQ3DkcsbYNE6H8uQQuVA/live")
    assert parse_streamer("a b")["twitch"] == ""                                                                      # too short to be a Twitch login
    for bad in ("https://www.youtube.com/watch?v=abc123", "https://youtu.be/abc123", "https://example.com/somebody", "", "x" * 80):
        with pytest.raises(ValueError):
            parse_streamer(bad)


def test_a_channel_is_the_streamer_when_the_names_agree():
    assert same_channel("kai cenat", "Kai Cenat") and same_channel("kai cenat", "KaiCenat Live") and same_channel("xqc", "xQc")
    assert not same_channel("kai cenat", "Somebody Else") and not same_channel("kai cenat", "Kai Cenzo")            # another channel; a name that only starts alike
    assert not same_channel("xqc", "xqcow") and not same_channel("ab", "abc") and not same_channel("", "x") and not same_channel("x", "")


def test_the_settings_keep_what_to_look_for_in_order():
    s = clean_settings({"streamers": "Kai Cenat, xqc , Kai Cenat", "keywords": "", "anything": False}, {"keywords": "gta 6"})
    assert s["streamers"] == "Kai Cenat, xqc" and s["keywords"] == "" and s["anything"] is False                        # only streamers is fine
    assert clean_settings({"anything": True, "keywords": ""}, {})["anything"] is True                                    # so is "any big stream"
    assert clean_settings({"on": True}, {"streamers": "xqc", "keywords": ""})["streamers"] == "xqc"                      # the other settings never lose them
    with pytest.raises(ValueError) as e:
        clean_settings({"keywords": " , "}, {})                                                                          # nothing to look for at all
    assert "at least one word" in str(e.value) and "streamer" in str(e.value)
    with pytest.raises(ValueError):
        clean_settings({"streamers": "", "keywords": ""}, {})
    with pytest.raises(ValueError) as e:
        clean_settings({"streamers": "https://www.youtube.com/watch?v=abc123"}, {})
    assert "one video" in str(e.value)


# ----------------------------------------------------------------------------- the radar looks for streamers

def test_a_streamer_you_named_is_found_on_youtube_by_the_channel_not_the_title(radar):
    radar.save({"keywords": "", "streamers": "kai cenat", "youtube": True, "min_viewers": 500, "ntfy": "my-secret-topic-123"})
    radar.search_streamer = lambda q: radar.asked["streamer"].append(q) or [
        entry("k1", title="making my own song LIVE", channel="Kai Cenat", viewers=30000),            # his channel, a title that has nothing to do with his name
        entry("k2", title="Kai Cenat reacts live!!", channel="Some Random Fan", viewers=90000),     # his name in the title, but not him
        entry("k3", title="stream", channel="Kai Cenat Live", viewers=None)]
    radar.details_youtube = lambda url: {"live": True, "viewers": 7000, "title": "stream", "channel": "Kai Cenat Live"} if url.endswith("k3") else None
    radar.check()
    assert radar.asked["streamer"] == ["kai cenat"] and radar.asked["search"] == []                    # only the streamer was searched for: no word searches
    assert sorted(radar.found) == ["yt:k1", "yt:k3"] and radar.found["yt:k1"]["channel"] == "Kai Cenat" and radar.found["yt:k3"]["viewers"] == 7000
    assert radar.status["youtube"] == "2 live"
    assert all(i["big"] for i in radar.found.values()) and [e["kind"] for e in radar.events] == ["live", "live"]
    assert radar.sent[0][1] == "Stream is live" and "Kai Cenat" in radar.sent[0][2]                    # the alert is not about GTA any more


def test_a_youtube_handle_is_asked_directly_and_a_channel_that_is_not_live_is_skipped(radar):
    radar.save({"keywords": "", "streamers": "@Ibai, https://www.youtube.com/@Offline", "twitch_id": ""})
    calls = []

    def details(url):
        calls.append(url)
        if "Ibai" in url:
            return {"live": True, "viewers": 5200, "id": "vid77", "url": "https://www.youtube.com/watch?v=vid77", "title": "Velada", "channel": "Ibai"}
        return None                                                                                    # the other channel is not live: the page cannot be read
    radar.details_youtube = details
    radar.check()
    assert sorted(calls) == ["https://www.youtube.com/@Ibai/live", "https://www.youtube.com/@Offline/live"]
    assert list(radar.found) == ["yt:vid77"] and radar.found["yt:vid77"]["url"] == "https://www.youtube.com/watch?v=vid77" and radar.found["yt:vid77"]["viewers"] == 5200


def test_without_a_twitch_key_a_streamer_is_asked_about_by_name(radar):
    radar.save({"keywords": "", "streamers": "xqc, https://www.twitch.tv/Ludwig, @Ibai", "youtube": False})
    radar.details_twitch = lambda url: radar.asked["twitch_details"].append(url) or (
        {"live": True, "viewers": 41000, "id": "9981", "title": "chatting", "channel": "xQc"} if url.endswith("/xqc") else None)
    radar.check()
    assert sorted(radar.asked["twitch_details"]) == ["https://www.twitch.tv/ibai", "https://www.twitch.tv/ludwig", "https://www.twitch.tv/xqc"]
    assert list(radar.found) == ["tw:9981"] and radar.found["tw:9981"]["url"] == "https://www.twitch.tv/xqc" and radar.found["tw:9981"]["platform"] == "twitch"
    assert radar.status["twitch"] == "1 live (by name, no key)" and radar.status["youtube"] == "off"
    assert radar.asked["streamer"] == [] and radar.asked["details"] == []                              # YouTube is off: nothing asked there


def test_with_a_twitch_key_the_streamers_and_the_switch_go_to_twitch_in_one_go(radar):
    radar.save({"keywords": "valorant", "streamers": "xqc, Kai Cenat, @Ibai", "anything": True, "twitch_id": "abc123", "twitch_secret": "sec456", "youtube": False})
    got = []
    radar.fetch_twitch = lambda cid, secret, terms, logins=(), anything=False: got.append((cid, secret, terms, list(logins), anything)) or [
        {"id": "s1", "url": "https://www.twitch.tv/xqc", "title": "hi", "channel": "xQc", "viewers": 50000}]
    radar.check()
    assert got == [("abc123", "sec456", ["valorant"], ["xqc", "kaicenat", "ibai"], True)]
    assert list(radar.found) == ["tw:s1"] and radar.status["twitch"] == "1 live"


def test_any_big_stream_without_a_key_says_what_is_missing_and_a_youtube_problem_is_still_shown(radar):
    radar.save({"keywords": "", "streamers": "", "anything": True})
    radar.check()
    assert "free Twitch key" in radar.status["twitch"] and radar.found == {} and radar.status["youtube"] == "none live right now"
    radar.save({"keywords": "", "streamers": "kai cenat"})
    radar.search_streamer = lambda q: (_ for _ in ()).throw(RadarError("YouTube said no"))
    radar.check()
    assert "YouTube said no" in radar.status["youtube"]


def test_words_and_streamers_together_do_not_list_a_stream_twice(radar):
    radar.save({"keywords": "just chatting", "streamers": "kai cenat", "twitch_id": ""})
    radar.search_youtube = lambda q: radar.asked["search"].append(q) or [entry("k1", title="Just Chatting with the boys", channel="Kai Cenat", viewers=20000)]
    radar.search_streamer = lambda q: [entry("k1", title="Just Chatting with the boys", channel="Kai Cenat", viewers=20000)]
    radar.check()
    assert list(radar.found) == ["yt:k1"]
    assert {"just chatting", "just chatting live", "just chatting gameplay"} <= set(radar.asked["search"])       # words for any tag, not the GTA ones
    assert "just chatting early access" not in radar.asked["search"] and "just chatting launch" not in radar.asked["search"]


# ----------------------------------------------------------------------------- Twitch's own API

class FakeHelix:
    """Twitch's API with a few categories and streams. It records every question it is asked."""

    def __init__(self):
        self.hits = []
        outer = self
        streams = [
            {"id": "a1", "user_login": "valguy", "user_name": "ValGuy", "game_name": "VALORANT", "title": "ranked grind", "viewer_count": 12000, "type": "live", "tags": ["English"]},
            {"id": "a2", "user_login": "chatter", "user_name": "Chatter", "game_name": "Just Chatting", "title": "talking about stuff", "viewer_count": 9000, "type": "live", "tags": ["IRL", "English"]},
            {"id": "a3", "user_login": "xqc", "user_name": "xQc", "game_name": "Slots", "title": "gambling", "viewer_count": 40000, "type": "live", "tags": []},
            {"id": "a4", "user_login": "late", "user_name": "Late", "game_name": "Chess", "title": "friday chess", "viewer_count": 300, "type": "live", "tags": ["Chill"]}]

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _send(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self._send({"access_token": "tok1", "expires_in": 3600})

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                q = urllib.parse.parse_qs(u.query)
                outer.hits.append((u.path.rsplit("/", 1)[-1], q))
                if u.path.endswith("/search/categories"):
                    cats = {"valorant": [{"id": "516575", "name": "VALORANT"}], "just chatting": [{"id": "509658", "name": "Just Chatting"}, {"id": "1", "name": "Just Dance"}]}
                    return self._send({"data": cats.get(q["query"][0], [])})
                if "user_login" in q:
                    return self._send({"data": [s for s in streams if s["user_login"] in q["user_login"]]})
                if "game_id" in q:
                    names = {"516575": "VALORANT", "509658": "Just Chatting"}
                    return self._send({"data": [s for s in streams if s["game_name"] in [names.get(g) for g in q["game_id"]]]})
                self._send({"data": sorted(streams, key=lambda s: -s["viewer_count"])})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def helix():
    fake = FakeHelix()
    yield fake, rd.Twitch(api=fake.base + "/helix", auth=fake.base + "/token")
    fake.server.shutdown()


def test_twitch_finds_streamers_by_login_in_one_question(helix):
    fake, tw = helix
    got = tw.live("id", "secret", [], ["xqc", "nobodyhere", "XQC"])
    assert [(g["channel"], g["viewers"]) for g in got] == [("xQc", 40000)]                    # only the one that is live (Twitch leaves the others out)
    asks = [h for h in fake.hits if h[0] == "streams"]
    assert len(asks) == 1 and asks[0][1]["user_login"] == ["xqc", "nobodyhere"] and not [h for h in fake.hits if h[0] == "categories"]   # no category search for no words


def test_twitch_finds_a_game_or_tag_that_is_not_gta(helix):
    fake, tw = helix
    got = tw.live("id", "secret", rd.expand_terms("valorant"))
    assert [g["channel"] for g in got] == ["ValGuy"]                                          # the VALORANT category; no GTA categories were asked about
    assert not [h for h in fake.hits if h[0] == "categories" and "grand theft auto" in h[1]["query"]]
    got = tw.live("id", "secret", rd.expand_terms("just chatting, irl"))
    assert sorted(g["channel"] for g in got) == ["Chatter"]                                   # the category, and the IRL tag on the same stream (no repeat)
    got = tw.live("id", "secret", rd.expand_terms("chill"))                                   # a tag with no category of that name: found among the biggest streams
    assert [g["channel"] for g in got] == ["Late"]


def test_twitch_any_big_stream_lists_them_all_biggest_first(helix):
    fake, tw = helix
    got = tw.live("id", "secret", [], (), True)
    assert [g["channel"] for g in got] == ["xQc", "ValGuy", "Chatter", "Late"] and got[0]["url"] == "https://www.twitch.tv/xqc"
    both = tw.live("id", "secret", rd.expand_terms("valorant"), ["xqc"], True)
    assert sorted(g["id"] for g in both) == ["a1", "a2", "a3", "a4"] and len({g["id"] for g in both}) == 4          # a stream asked for twice is listed once


# ----------------------------------------------------------------------------- through the page

def test_the_page_saves_what_to_look_for_and_refuses_nothing_to_look_for(api):
    code, st = api("POST", "/api/radar", {"streamers": "Kai Cenat, xqc", "keywords": "", "anything": False})
    assert code == 200 and st["settings"]["streamers"] == "Kai Cenat, xqc" and st["settings"]["keywords"] == "" and st["settings"]["anything"] is False
    code, err = api("POST", "/api/radar", {"streamers": " "})
    assert code == 400 and "at least one word" in err["error"]
    code, st = api("POST", "/api/radar", {"anything": True})
    assert code == 200 and st["settings"]["anything"] is True
    code, err = api("POST", "/api/radar", {"streamers": "https://www.youtube.com/watch?v=abc"})
    assert code == 400 and "one video" in err["error"]
    assert api("GET", "/api/radar")[1]["settings"]["streamers"] == "Kai Cenat, xqc"                       # a refused change keeps what was saved
