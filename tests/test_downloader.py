"""The Downloader: links in, files out, no clipping (yt-dlp is replaced by a stand-in)."""
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from test_gui import api  # noqa: F401  (the app fixture lives in test_gui.py)


class FakeDownloadError(Exception):
    pass


@pytest.fixture
def fake_ytdlp(monkeypatch):
    seen = {"opts": []}
    release = threading.Event()
    release.set()

    class YDL:
        def __init__(self, opts):
            self.opts = opts
            seen["opts"].append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            if "age" in url:
                raise FakeDownloadError("\x1b[0;31mERROR:\x1b[0m Sign in to confirm your age")
            for frac in (0.3, 0.6):
                for h in self.opts["progress_hooks"]:
                    h({"status": "downloading", "downloaded_bytes": int(frac * 1000), "total_bytes": 1000})
            release.wait(5)
            for h in self.opts["progress_hooks"]:
                h({"status": "downloading", "downloaded_bytes": 1000, "total_bytes": 1000})
            ext = "mp3" if self.opts.get("postprocessors") else "mp4"
            out = Path(self.opts["outtmpl"].replace("%(title).80s", "Some_Title").replace("%(id)s", "abc123").replace("%(ext)s", ext))
            out.write_bytes(b"x" * 2048)
            return {"title": "Some Title", "id": "abc123"}

    module = types.ModuleType("yt_dlp")
    module.YoutubeDL = YDL
    module.utils = types.SimpleNamespace(DownloadError=FakeDownloadError)
    monkeypatch.setitem(sys.modules, "yt_dlp", module)
    seen["release"] = release
    return seen


def wait_for(api, pred, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        items = api.call("GET", "/api/downloads")[1]["items"]
        if pred(items):
            return items
        time.sleep(0.1)
    raise AssertionError(f"timed out: {items}")


def test_a_link_is_downloaded_and_the_file_can_be_fetched(api, fake_ytdlp):
    code, body, _ = api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/abc123"], "quality": "720"})
    assert code == 201 and body["items"][0]["status"] in ("queued", "downloading")
    items = wait_for(api, lambda it: it and it[0]["status"] == "done")
    item = items[0]
    assert item["title"] == "Some Title" and item["file"].endswith(".mp4") and item["size"] == 2048 and item["progress"] == 1.0
    assert "height<=720" in fake_ytdlp["opts"][-1]["format"]
    code, data, hdr = api.call("GET", f"/media/downloads/{item['id']}/file?t={api.token}", raw=True)
    assert code == 200 and len(data) == 2048 and "attachment" in hdr["Content-Disposition"]


def test_audio_only_asks_for_mp3(api, fake_ytdlp):
    api.call("POST", "/api/downloads", {"url": "https://youtu.be/abc123", "quality": "audio"})
    item = wait_for(api, lambda it: it and it[0]["status"] == "done")[0]
    assert item["file"].endswith(".mp3") and fake_ytdlp["opts"][-1]["postprocessors"][0]["key"] == "FFmpegExtractAudio"


def test_several_links_at_once_and_bad_input(api, fake_ytdlp):
    body = {"urls": ["https://youtu.be/a1", "not a link", "https://youtu.be/a1", "https://youtu.be/b2", 5, "ftp://x/y"]}
    assert len(api.call("POST", "/api/downloads", body)[1]["items"]) == 2           # duplicates, junk and non-http links are dropped
    wait_for(api, lambda it: len(it) == 2 and all(i["status"] == "done" for i in it))
    assert api.call("POST", "/api/downloads", {"urls": ["nope"]})[0] == 400
    assert api.call("POST", "/api/downloads", {})[0] == 400
    lots = api.call("POST", "/api/downloads", {"urls": [f"https://youtu.be/x{i}" for i in range(30)]})[1]["items"]
    assert len(lots) == 12                                                           # 2 from before + at most 10 new ones
    unknown = api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/q"], "quality": "8k"})[1]["items"][0]
    assert unknown["quality"] == "best"                                              # unknown quality falls back


def test_a_blocked_video_shows_the_plain_message(api, fake_ytdlp):
    api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/age-gated"]})
    item = wait_for(api, lambda it: it and it[0]["status"] == "error")[0]
    assert "age-restricted" in item["error"] and "\x1b" not in item["error"]


def test_cancel_and_remove_and_delete_the_file(api, fake_ytdlp):
    fake_ytdlp["release"].clear()                                                    # make the download wait
    did = api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/slow"]})[1]["items"][0]["id"]
    wait_for(api, lambda it: it[0]["status"] == "downloading")
    assert api.call("POST", f"/api/downloads/{did}/cancel", {})[0] == 200
    fake_ytdlp["release"].set()
    wait_for(api, lambda it: it[0]["status"] in ("cancelled", "done"))
    assert api.call("POST", "/api/downloads/0123456789/cancel", {})[0] == 404

    did2 = api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/fast"]})[1]["items"][0]["id"]
    wait_for(api, lambda it: it[0]["id"] == did2 and it[0]["status"] == "done")
    folder = api.app.fetcher.dir / did2
    assert any(folder.iterdir())
    assert len(api.call("DELETE", f"/api/downloads/{did2}")[1]["items"]) == 1 and folder.exists()   # list entry only
    did3 = api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/third"]})[1]["items"][0]["id"]
    wait_for(api, lambda it: it[0]["id"] == did3 and it[0]["status"] == "done")
    api.call("DELETE", f"/api/downloads/{did3}?file=1")
    assert not (api.app.fetcher.dir / did3).exists()


def test_the_youtube_login_is_passed_along(api, fake_ytdlp):
    (api.app.store.root / "cookies.txt").write_text("# Netscape HTTP Cookie File\n")
    api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/abc123"]})
    wait_for(api, lambda it: it and it[0]["status"] == "done")
    assert fake_ytdlp["opts"][-1]["cookiefile"].endswith("cookies.txt")


def test_a_finished_download_can_be_made_into_clips(api, fake_ytdlp, tmp_path):
    api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/abc123"]})
    item = wait_for(api, lambda it: it and it[0]["status"] == "done")[0]
    f = api.app.fetcher.file_path(item["id"])
    assert f is not None and f.name == item["file"]
    assert api.app.fetcher.file_path("0000000000") is None


def test_items_survive_a_restart_and_unfinished_ones_are_marked(api, fake_ytdlp):
    from freeopusclip.gui.fetcher import Fetcher
    api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/abc123"]})
    wait_for(api, lambda it: it and it[0]["status"] == "done")
    api.app.fetcher._items.append({"id": "aaaaaaaaaa", "url": "https://x/y", "quality": "best", "status": "downloading",
                                   "progress": 0.4, "message": "", "error": "", "title": "t", "file": "", "size": 0, "created": 0})
    api.app.fetcher._save()
    again = Fetcher(api.app.store)
    by_id = {i["id"]: i for i in again.items()}
    assert by_id["aaaaaaaaaa"]["status"] == "error" and "interrupted" in by_id["aaaaaaaaaa"]["error"]
    assert any(i["status"] == "done" for i in by_id.values())


def test_a_failed_download_does_not_stop_the_next_one(api, fake_ytdlp):
    api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/age-gated"]})
    wait_for(api, lambda it: it and it[0]["status"] == "error")
    api.call("POST", "/api/downloads", {"urls": ["https://youtu.be/fine"]})
    items = wait_for(api, lambda it: len(it) == 2 and it[0]["status"] == "done")      # the worker is still alive
    assert items[1]["status"] == "error"
