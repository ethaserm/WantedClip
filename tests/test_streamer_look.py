"""Look a streamer up: live now, streamed lately, posted lately. The parts that touch Twitch and YouTube are faked."""
import time

import pytest
from test_radar import api, entry  # noqa: F401  (the app fixture lives in test_radar.py)

from wantedclip.gui import radar as rd
from wantedclip.gui import streamerlook as sl
from wantedclip.gui.store import Store

NOW = 1_800_000_000.0
H, D = 3600.0, 86400.0


def row(i, title="a video", ago=H, seconds=600, views=1000, status="", channel="", url=None):
    return {"id": i, "url": url or f"https://www.youtube.com/watch?v={i}", "title": title, "ts": None if ago is None else NOW - ago, "seconds": seconds, "views": views, "status": status,
            "channel": channel}


@pytest.fixture
def look(tmp_path):
    s = sl.StreamerLook(Store(tmp_path / "home"), clock=lambda: NOW)
    s.asked = []
    s.find_channels = lambda name: s.asked.append(("find", name)) or []
    s.list_youtube = lambda url: s.asked.append(("yt", url)) or []
    s.list_twitch = lambda login: s.asked.append(("twitch", login)) or []
    s.details = lambda url, strict=False: s.asked.append(("details", url))
    return s


# ----------------------------------------------------------------------------- what is asked, where

def test_a_name_is_looked_up_on_both_sites_and_a_link_only_on_its_own_site(look):
    look.look("Kai Cenat")
    assert ("find", "kai cenat") in look.asked and ("details", "https://www.twitch.tv/kaicenat") in look.asked and ("twitch", "kaicenat") in look.asked
    look.asked.clear()
    look.look("https://www.twitch.tv/xqc/videos")
    assert {a[0] for a in look.asked} == {"details", "twitch"} and ("twitch", "xqc") in look.asked                 # a Twitch link: Twitch only
    look.asked.clear()
    look.look("https://www.youtube.com/@Ibai")
    assert {a[0] for a in look.asked} == {"yt"} and ("yt", "https://www.youtube.com/@Ibai/streams") in look.asked and ("yt", "https://www.youtube.com/@Ibai/videos") in look.asked
    for bad in ("https://www.youtube.com/watch?v=abc123", "https://example.com/x", ""):
        with pytest.raises(ValueError):
            look.look(bad)


# ----------------------------------------------------------------------------- Twitch

def test_twitch_live_now_and_the_past_streams_with_their_age(look):
    vods = [{"id": "v3", "url": "https://www.twitch.tv/videos/3", "title": "tonight (still going)", "ts": NOW - 2 * H, "seconds": 2 * H - 60, "views": 5, "status": "", "channel": ""},
            {"id": "v2", "url": "https://www.twitch.tv/videos/2", "title": "yesterday", "ts": NOW - 30 * H, "seconds": 5 * H, "views": 90000, "status": "", "channel": ""},
            {"id": "v1", "url": "https://www.twitch.tv/videos/1", "title": "last month", "ts": NOW - 40 * D, "seconds": 4 * H, "views": 1000, "status": "", "channel": ""}]
    look.list_twitch = lambda login: vods
    look.details = lambda url, strict=False: {"live": True, "viewers": 41000, "id": "9981", "title": "tonight", "channel": "xQc", "url": url}
    r = look.look("xqc")
    kinds = [(i["kind"], i["title"]) for i in r["items"] if i["platform"] == "twitch"]
    assert kinds == [("live", "tonight"), ("stream", "yesterday"), ("stream", "last month")]                       # the stream that is still going on is not listed twice
    assert r["channels"][0] == {"platform": "twitch", "name": "xQc", "url": "https://www.twitch.tv/xqc", "live": True, "viewers": 41000}
    flags = {i["title"]: i["recent"] for i in r["items"]}
    assert flags == {"tonight": True, "yesterday": True, "last month": False} and r["newest"] == NOW - 30 * H


def test_a_past_stream_without_a_date_is_asked_about_one_by_one(look):
    look.list_twitch = lambda login: [{"id": "v9", "url": "https://www.twitch.tv/videos/9", "title": "no date", "ts": None, "seconds": None, "views": None, "status": "", "channel": ""}]
    look.details = lambda url, strict=False: None if "videos" not in url else {"live": False, "viewers": 7000, "title": "no date", "timestamp": NOW - 5 * H, "duration": 3 * H, "channel": "x"}
    r = look.look("https://www.twitch.tv/somebody")
    assert [(i["kind"], i["ts"], i["seconds"], i["views"], i["recent"]) for i in r["items"]] == [("stream", NOW - 5 * H, 3 * H, 7000, True)]
    assert r["channels"][0]["live"] is False and r["channels"][0]["name"] == "somebody"


def test_a_twitch_channel_that_is_not_there_is_said_so(look):
    r = look.look("https://www.twitch.tv/nobodyhere")
    assert r["channels"] == [] and r["items"] == [] and any("No Twitch channel found" in n for n in r["notes"])


# ----------------------------------------------------------------------------- YouTube

def test_the_youtube_channel_is_the_one_with_that_name_and_both_lists_are_read(look):
    look.find_channels = lambda name: [{"url": "https://www.youtube.com/@kaicenatclips", "title": "Kai Cenat Clips Daily"}, {"url": "https://www.youtube.com/@KaiCenat", "title": "Kai Cenat"}]
    lists = {"https://www.youtube.com/@KaiCenat/streams": [row("s1", "LIVE: day 20", ago=0, status="is_live", views=88000, channel="Kai Cenat"),
                                                           row("s2", "yesterday's stream", ago=26 * H, seconds=4 * H, status="was_live", channel="Kai Cenat"),
                                                           row("up", "next week", status="is_upcoming")],
             "https://www.youtube.com/@KaiCenat/videos": [row("v1", "new video", ago=2 * H, seconds=840, views=300000, channel="Kai Cenat"), row("s2", "yesterday's stream", ago=26 * H, status="was_live"),
                                                          row("v0", "old video", ago=20 * D, seconds=500)]}
    look.list_youtube = lambda url: lists[url]
    r = look.look("kai cenat")
    youtube = [(i["kind"], i["title"], i["recent"]) for i in r["items"] if i["platform"] == "youtube"]
    assert youtube == [("live", "LIVE: day 20", True), ("video", "new video", True), ("stream", "yesterday's stream", True), ("video", "old video", False)]          # newest first, no repeat, no "upcoming"
    assert r["channels"][0]["name"] == "Kai Cenat" and r["channels"][0]["url"] == "https://www.youtube.com/@KaiCenat" and r["channels"][0]["live"] is True and r["channels"][0]["viewers"] == 88000
    assert [i["channel"] for i in r["items"] if i["platform"] == "youtube"] == ["Kai Cenat"] * 4                   # every row names the channel (also the ones the list gave none for)


def test_a_youtube_channel_that_only_looks_alike_is_not_taken(look):
    look.find_channels = lambda name: [{"url": "https://www.youtube.com/@someoneelse", "title": "Someone Else"}]
    r = look.look("kai cenat")
    assert r["channels"] == [] and any("No YouTube channel found" in n for n in r["notes"])


def test_one_side_failing_does_not_hide_the_other(look):
    look.find_channels = lambda name: (_ for _ in ()).throw(rd.RadarError("YouTube said no"))
    look.list_twitch = lambda login: [{"id": "v1", "url": "https://www.twitch.tv/videos/1", "title": "a stream", "ts": NOW - H, "seconds": 3600.0, "views": 10, "status": "", "channel": ""}]
    look.details = lambda url, strict=False: None
    r = look.look("somebody")
    assert [c["platform"] for c in r["channels"]] == ["twitch"] and len(r["items"]) == 1 and any("YouTube" in n and "said no" in n for n in r["notes"])


# ----------------------------------------------------------------------------- the real yt-dlp calls (yt-dlp itself faked)

class FakeYDL:
    seen = []

    def __init__(self, opts):
        FakeYDL.seen.append(opts)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=False):
        FakeYDL.seen.append(url)
        if "results?" in url:
            return {"entries": [{"url": "https://www.youtube.com/channel/UC123", "title": "Kai Cenat"}, {"url": "https://www.youtube.com/watch?v=zzz", "title": "a video"},
                                {"url": "https://www.youtube.com/@handle", "channel": "Handle"}]}
        return {"entries": [{"id": "a", "url": "https://www.youtube.com/watch?v=a", "title": "T", "duration": 120, "view_count": 55, "live_status": "was_live", "timestamp": 1_799_000_000},
                            {"id": "b", "title": "no url", "upload_date": "20271215", "duration": None}, {"title": "no id and no url"}, None]}


def test_the_real_lists_ask_for_dates_and_read_what_comes_back(monkeypatch):
    import yt_dlp
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    FakeYDL.seen.clear()
    got = sl.yt_list("https://www.youtube.com/@x/streams", {"cookiefile": "c.txt", "extractor_args": {"youtube": {"player_client": ["web"]}}}, 5)
    opts = FakeYDL.seen[0]
    assert opts["extract_flat"] == "in_playlist" and opts["playlistend"] == 5 and opts["skip_download"] and opts["cookiefile"] == "c.txt"
    assert opts["extractor_args"]["youtubetab"] == {"approximate_date": [""]} and opts["extractor_args"]["youtube"] == {"player_client": ["web"]}        # the app's own settings are kept
    assert [g["id"] for g in got] == ["a", "b"] and got[0]["ts"] == 1_799_000_000.0 and got[0]["seconds"] == 120.0 and got[0]["views"] == 55 and got[0]["status"] == "was_live"
    assert got[1]["ts"] and time.strftime("%Y%m%d", time.localtime(got[1]["ts"])) == "20271215" and got[1]["seconds"] is None
    FakeYDL.seen.clear()
    found = sl.yt_find_channels("kai cenat", {})
    assert "search_query=kai+cenat" in FakeYDL.seen[1] and "sp=EgIQAg%3D%3D" in FakeYDL.seen[1]                       # YouTube's search, for channels only
    assert found == [{"url": "https://www.youtube.com/channel/UC123", "title": "Kai Cenat"}, {"url": "https://www.youtube.com/@handle", "title": "Handle"}]    # a video is not a channel


def test_details_now_say_when_and_how_long(monkeypatch):
    import yt_dlp

    class D(FakeYDL):
        def extract_info(self, url, download=False):
            return {"is_live": False, "id": "123", "webpage_url": "https://www.twitch.tv/videos/123", "title": "vod", "channel": "xQc", "timestamp": 1_799_000_000, "duration": 7200, "view_count": 9}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", D)
    d = rd.yt_details("https://www.twitch.tv/videos/123", {})
    assert d["live"] is False and d["timestamp"] == 1_799_000_000.0 and d["duration"] == 7200.0 and d["id"] == "123" and d["channel"] == "xQc"


# ----------------------------------------------------------------------------- through the page

def test_the_page_looks_a_streamer_up_and_starts_watching_a_live_one(api):
    app = api.app
    app.streamer.clock = lambda: NOW
    app.streamer.find_channels = lambda name: [{"url": "https://www.youtube.com/@Ibai", "title": "Ibai"}]
    app.streamer.list_youtube = lambda url: [row("L1", "Velada", ago=0, status="is_live", views=5200, channel="Ibai")] if url.endswith("/streams") else [row("V1", "A video", ago=H, channel="Ibai")]
    app.streamer.details = lambda url, strict=False: None
    app.streamer.list_twitch = lambda login: []
    code, r = api("POST", "/api/streamer/look", {"query": "Ibai"})
    assert code == 200 and [(i["kind"], i["title"]) for i in r["items"]] == [("live", "Velada"), ("video", "A video")] and r["channels"][0]["name"] == "Ibai"
    assert api("POST", "/api/streamer/look", {"query": " "})[0] == 400
    code, err = api("POST", "/api/streamer/look", {"query": "https://www.youtube.com/watch?v=abc"})
    assert code == 400 and "one video" in err["error"]
    started = []
    app.streams.start = lambda url, **kw: started.append((url, kw)) or {"id": "w1", "url": url, "status": "waiting"}
    api("POST", "/api/radar", {"lookback": 60, "sensitivity": 80})
    code, w = api("POST", "/api/streamer/watch", {"url": "https://www.youtube.com/watch?v=L1", "name": "Ibai"})
    assert code == 201 and started[0][0].endswith("L1") and started[0][1]["lookback"] == 60 and started[0][1]["sensitivity"] == 80 and started[0][1]["auto_export"] is True and started[0][1]["name"] == "Ibai"
    assert api("POST", "/api/streamer/watch", {"url": "not a link"})[0] == 400


def test_the_website_version_has_no_streamer_look_up(tmp_path):
    from wantedclip.gui import server as srv
    assert srv.App(Store(tmp_path / "home"), password="pw", public=True).streamer is None


# ----------------------------------------------------------------------------- what went wrong on a real computer (a school network, a streamer who is offline)

def test_a_name_is_first_tried_as_the_channels_own_address_so_no_search_is_needed(look):
    look.find_channels = lambda name: (_ for _ in ()).throw(AssertionError("YouTube's search must not be needed"))
    look.list_youtube = lambda url: ([row("s1", "stream", ago=3 * H, seconds=7200, status="was_live", channel="ohnePixel")] if url == "https://www.youtube.com/@ohnepixel/streams"
                                     else [row("v1", "a video", ago=2 * D, channel="ohnePixel")])
    r = look.look("ohnepixel")
    assert [(c["platform"], c["name"], c["url"]) for c in r["channels"] if c["platform"] == "youtube"] == [("youtube", "ohnePixel", "https://www.youtube.com/@ohnepixel")]
    assert [(i["kind"], i["recent"]) for i in r["items"] if i["platform"] == "youtube"] == [("stream", True), ("video", True)]


def test_an_address_that_is_somebody_elses_is_not_taken_and_the_search_is_used(look):
    look.list_youtube = lambda url: [row("x1", "not him", channel="Someone Else")] if "@kaicenat/" in url else [row("k1", "hello", ago=H, channel="Kai Cenat")]
    look.find_channels = lambda name: [{"url": "https://www.youtube.com/channel/UCreal", "title": "Kai Cenat"}]
    r = look.look("kai cenat")
    yt = [c for c in r["channels"] if c["platform"] == "youtube"]
    assert yt and yt[0]["url"] == "https://www.youtube.com/channel/UCreal" and [i["title"] for i in r["items"]] == ["hello"]


def test_a_refusal_from_youtube_is_explained_in_plain_words_not_as_a_missing_channel(look):
    boom = "\x1b[0;31mERROR:\x1b[0m query \"ohnepixel\" page 1: Unable to download API page: HTTP Error 403: Forbidden (caused by <HTTPError 403: Forbidden>)"
    look.list_youtube = lambda url: (_ for _ in ()).throw(ValueError(boom))
    look.find_channels = lambda name: (_ for _ in ()).throw(ValueError(boom))
    look.list_twitch = lambda login: [{"id": "v1", "url": "https://www.twitch.tv/videos/1", "title": "a stream", "ts": NOW - H, "seconds": 3600.0, "views": 10, "status": "", "channel": ""}]
    r = look.look("ohnepixel")
    note = next(n for n in r["notes"] if n.startswith("YouTube"))
    assert "403" in note and "refused" in note and "\x1b" not in note and "[0;31m" not in note and "ERROR" not in note and "No YouTube channel found" not in " ".join(r["notes"])
    assert r["problems"] == 1 and [c["platform"] for c in r["channels"]] == ["twitch"]                                  # the Twitch side is still shown


def test_a_twitch_streamer_who_is_offline_is_found_by_the_list_of_past_streams(look):
    look.details = lambda url, strict=False: (_ for _ in ()).throw(ValueError("\x1b[0;31mERROR:\x1b[0m [twitch:stream] ohnepixel: The channel is not currently live"))
    look.list_twitch = lambda login: [{"id": "v1", "url": "https://www.twitch.tv/videos/1", "title": "yesterday", "ts": NOW - 20 * H, "seconds": 4 * H, "views": 900, "status": "", "channel": "ohnePixel"}]
    r = look.look("https://www.twitch.tv/ohnepixel")
    assert r["channels"][0]["live"] is False and r["channels"][0]["name"] == "ohnePixel" and [(i["kind"], i["recent"]) for i in r["items"]] == [("stream", True)]
    assert r["notes"] == [] and r["problems"] == 0


def test_a_twitch_streamer_with_no_past_streams_at_all_is_still_a_channel_that_exists(look):
    look.details = lambda url, strict=False: (_ for _ in ()).throw(ValueError("The channel is not currently live"))
    r = look.look("https://www.twitch.tv/newstreamer")
    assert r["channels"][0]["name"] == "newstreamer" and r["items"] == [] and r["notes"] == []


def test_a_twitch_name_that_does_not_exist_is_said_so_and_a_network_problem_is_not_confused_with_it(look):
    look.details = lambda url, strict=False: (_ for _ in ()).throw(ValueError("[twitch:stream] zzzz: zzzz does not exist"))
    look.list_twitch = lambda login: (_ for _ in ()).throw(ValueError("zzzz does not exist"))
    r = look.look("https://www.twitch.tv/zzzz")
    assert r["channels"] == [] and r["notes"] == ['No Twitch channel found for "zzzz".'] and r["problems"] == 0
    cert = "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate"
    look.details = lambda url, strict=False: (_ for _ in ()).throw(ValueError(cert))
    look.list_twitch = lambda login: (_ for _ in ()).throw(ValueError(cert))
    r = look.look("https://www.twitch.tv/zzzz")
    assert r["channels"] == [] and r["problems"] == 1 and "Twitch's security certificate" in r["notes"][0] and "No Twitch channel found" not in r["notes"][0]


def test_twitch_is_asked_with_the_computers_own_certificates_and_for_all_videos(monkeypatch, tmp_path):
    import yt_dlp
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    store = Store(tmp_path / "home")
    s = sl.StreamerLook(store)
    FakeYDL.seen.clear()
    s.list_twitch("xqc")
    opts, url = FakeYDL.seen[0], FakeYDL.seen[1]
    assert "/xqc/videos" in url and "filter=all" in url and "archives" not in url                                      # the "past broadcasts" list comes back empty in yt-dlp
    assert opts["compat_opts"] == ["no-certifi"] and "nocheckcertificate" not in opts                                   # Windows' own list, like the YouTube lookups
    store.save_settings({"ignore_certs": True})
    FakeYDL.seen.clear()
    s.list_twitch("xqc")
    assert FakeYDL.seen[0]["nocheckcertificate"] is True                                                                # the setting for a network that cannot be made to work
    FakeYDL.seen.clear()
    s.details("https://www.twitch.tv/xqc")
    assert FakeYDL.seen[0]["compat_opts"] == ["no-certifi"]


def test_details_can_say_why_it_failed(monkeypatch):
    import yt_dlp

    class Boom(FakeYDL):
        def extract_info(self, url, download=False):
            raise ValueError("The channel is not currently live")
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Boom)
    assert rd.yt_details("https://www.twitch.tv/x", {}) is None
    with pytest.raises(ValueError):
        rd.yt_details("https://www.twitch.tv/x", {}, strict=True)


def test_a_list_names_its_channel_even_when_its_rows_do_not(monkeypatch):
    import yt_dlp

    class Page(FakeYDL):
        def extract_info(self, url, download=False):
            return {"title": "ohnePixel - Live", "entries": [{"id": "a", "url": "https://www.youtube.com/watch?v=a", "title": "T"}]}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Page)
    assert sl.yt_list("https://www.youtube.com/@ohnepixel/streams", {})[0]["channel"] == "ohnePixel"


def test_the_radars_twitch_lookup_by_name_uses_the_computers_certificates_too(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(rd, "yt_details", lambda url, extra, strict=False: seen.append(extra) or None)
    r = rd.Radar(Store(tmp_path / "home"), None)
    r.details_twitch("https://www.twitch.tv/xqc")
    assert seen == [{"compat_opts": ["no-certifi"]}]
