"""The song library: add several songs, pick one per project, a default for the rest, remove, and play a preview."""
import subprocess
from pathlib import Path

from test_gui import api, create, video  # noqa: F401  (the fixtures live in test_gui.py)

from wantedclip.gui import server as srv
from wantedclip.gui.store import Store, pick_song, render_signature, songs

CLIP = {"start": 1.0, "end": 9.0, "hook": ""}
EXPORT = {"caption_style": "clean", "reframe": "center", "res": "720", "hook": False, "music": True, "music_volume": 20}


def tone(tmp_path, name, secs=8, hz=600):
    f = tmp_path / name
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={hz}:duration={secs}", str(f)], check=True)
    return f.read_bytes()


def mine(info):
    """The songs you added (the built-in ones are listed too)."""
    return [x for x in info["songs"] if not x.get("builtin")]


def add(api, tmp_path, name, **kw):
    code, body, _ = api.call("POST", f"/api/music?name={name.replace(' ', '%20')}", tone(tmp_path, name, **kw))
    assert code == 201, body
    return body


def test_songs_are_added_one_after_another_and_the_first_is_the_default(api, tmp_path):
    first = add(api, tmp_path, "QKThr.mp3", hz=500)
    second = add(api, tmp_path, "Nocturne Op9 No2.mp3", hz=700)
    assert [x["name"] for x in mine(second)] == ["QKThr.mp3", "Nocturne Op9 No2.mp3"]
    assert [x["default"] for x in mine(second)] == [True, False] and second["music"]["name"] == "QKThr.mp3"
    assert first["added"] != second["added"] and second["added"] == mine(second)[1]["id"]
    assert all(8 <= x["duration"] <= 9 for x in mine(second))


def test_the_default_can_be_changed_and_a_song_removed(api, tmp_path):
    add(api, tmp_path, "one.mp3")
    two = add(api, tmp_path, "two.mp3")["added"]
    three = add(api, tmp_path, "three.mp3")["added"]
    body = api.call("POST", f"/api/music/default?id={two}")[1]
    assert body["music"]["name"] == "two.mp3" and [x["default"] for x in mine(body)] == [False, True, False]
    assert api.call("POST", "/api/music/default?id=nosuch")[0] == 404
    assert mine(api.call("DELETE", f"/api/music?id={three}")[1])[-1]["name"] == "two.mp3"          # a song that is not the default goes quietly
    assert len(list(api.app.store.brand_dir.glob("music_*"))) == 2
    body = api.call("DELETE", f"/api/music?id={two}")[1]                                           # the default goes: the next one takes over
    assert [x["name"] for x in mine(body)] == ["one.mp3"] and body["music"]["name"] == "one.mp3"
    assert api.call("DELETE", "/api/music?id=nosuch")[0] == 404
    body = api.call("DELETE", f"/api/music?id={body['music']['id']}")[1]
    assert mine(body) == [] and body["music"]["name"] == "Hype" and not list(api.app.store.brand_dir.glob("music_*"))   # none of yours left: the built-in music plays


def test_a_song_plays_from_its_own_address_and_can_be_scrubbed(api, tmp_path):
    sid = add(api, tmp_path, "preview.mp3")["added"]
    code, data, hdr = api.call("GET", f"/media/music/{sid}?t={api.token}", raw=True)
    assert code == 200 and hdr["Accept-Ranges"] == "bytes" and len(data) > 1000
    code, part, hdr = api.call("GET", f"/media/music/{sid}?t={api.token}", headers={"Range": "bytes=0-99"}, raw=True)
    assert code == 206 and len(part) == 100
    assert api.call("GET", f"/media/music/nosuch?t={api.token}")[0] == 404


def test_the_library_holds_a_limited_number_of_songs(api, tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "MAX_SONGS", 2)
    add(api, tmp_path, "a.mp3")
    add(api, tmp_path, "b.mp3")
    code, body, _ = api.call("POST", "/api/music?name=c.mp3", tone(tmp_path, "c.mp3"))
    assert code == 400 and "2 songs" in body["error"]
    assert len(list(api.app.store.brand_dir.glob("music_*"))) == 2


def test_a_track_from_before_the_library_is_part_of_it(api, tmp_path):
    store = api.app.store
    store.brand_dir.mkdir(parents=True, exist_ok=True)
    (store.brand_dir / "music_111.mp3").write_bytes(tone(tmp_path, "old.mp3"))
    store.update_brand(lambda b: b.update(music={"file": "music_111.mp3", "name": "old.mp3", "duration": 8.0, "rev": 111}))      # how an older version saved it
    info = api.call("GET", "/api/brand")[1]
    assert [x["name"] for x in mine(info)] == ["old.mp3"] and mine(info)[0]["default"] and info["music"]["name"] == "old.mp3"
    new = add(api, tmp_path, "new.mp3")
    assert [x["name"] for x in mine(new)] == ["old.mp3", "new.mp3"] and new["music"]["name"] == "old.mp3"
    assert api.call("GET", f"/media/music/{mine(info)[0]['id']}?t={api.token}", raw=True)[0] == 200
    body = api.call("DELETE", f"/api/music?id={mine(info)[0]['id']}")[1]
    assert [x["name"] for x in mine(body)] == ["new.mp3"] and body["music"]["name"] == "new.mp3"
    assert not (store.brand_dir / "music_111.mp3").exists()


def test_a_project_plays_the_song_it_chose_else_the_default(tmp_path):
    brand = {"music": {"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1},
             "songs": [{"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1}, {"id": "s2", "file": "b.mp3", "name": "b", "duration": 9, "rev": 2}]}
    assert pick_song(brand, {})["id"] == "s1"                                          # nothing chosen: the default
    assert pick_song(brand, {"music_track": "s2"})["id"] == "s2"
    assert pick_song(brand, {"music_track": "gone"})["id"] == "s1"                     # the chosen song was removed: back to the default
    assert pick_song({}, {"music_track": "s2"})["id"] == "p-hype" and [x["id"] for x in songs(None)] == ["p-hype", "p-dark", "p-chill"]   # nothing of yours: the built-in music
    brand["music"] = brand["songs"][1]
    assert pick_song(brand, {})["id"] == "s2"


def test_the_song_is_part_of_what_a_clip_was_made_from(tmp_path):
    brand = {"music": {"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1},
             "songs": [{"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1}, {"id": "s2", "file": "b.mp3", "name": "b", "duration": 9, "rev": 2}]}
    old = render_signature(CLIP, EXPORT, {"music": brand["music"]})
    assert old["music"] == [20, 1] and render_signature(CLIP, EXPORT, brand) == old    # one track, as before the library: nothing is flagged
    other = render_signature(CLIP, {**EXPORT, "music_track": "s2"}, brand)
    assert other["music"] == [20, 2] and other != old                                  # another song is another video
    assert render_signature(CLIP, {**EXPORT, "music": False, "music_track": "s2"}, brand).get("music") is None   # music off: the song does not matter
    assert render_signature(CLIP, {**EXPORT, "music_track": "gone"}, brand) == old     # a song that is gone plays the default


def test_a_project_remembers_which_song_it_plays(api, video, tmp_path):
    add(api, tmp_path, "first.mp3")
    second = add(api, tmp_path, "second.mp3")["added"]
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music": True, "music_track": second})
    assert p["export"]["music"] is True and p["export"]["music_track"] == second
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_volume": 30})
    assert p["export"]["music_track"] == second                                        # other changes keep the choice
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_track": "no way!"})
    assert p["export"]["music_track"] == second                                        # junk keeps today's choice
    _, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_track": ""})
    assert "music_track" not in p["export"]                                            # back to "the default song"


def test_the_exported_clip_has_the_chosen_song_in_it(api, video, tmp_path):
    from wantedclip.media import probe
    add(api, tmp_path, "low.mp3", hz=400)
    high = add(api, tmp_path, "high.mp3", hz=4000)["added"]
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    api.call("POST", f"/api/projects/{pid}/export-settings", {"music": True, "music_track": high, "sound": "off"})
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    out = api.app.store.dir(pid) / p["clips"][0]["file"]
    assert probe(str(out)).has_audio
    # the clip carries the 4 kHz song, not the 400 Hz one: a high-pass filter keeps almost all of it, a low-pass almost none
    def level(flt):
        r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(out), "-af", f"{flt},volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True)
        line = [x for x in r.stderr.splitlines() if "mean_volume" in x][-1]
        return float(line.split("mean_volume:")[1].split("dB")[0])
    assert level("highpass=f=2500") > level("lowpass=f=1000") + 15


def test_the_built_in_music_is_listed_plays_and_stays(api):
    info = api.call("GET", "/api/brand")[1]
    built = [x for x in info["songs"] if x.get("builtin")]
    assert [x["name"] for x in built] == ["Hype", "Dark", "Chill"] and all(x["about"] and x["duration"] > 20 for x in built)
    assert info["music"]["name"] == "Hype" and built[0]["default"]                              # with nothing of your own, the first one is the default
    code, data, hdr = api.call("GET", f"/media/music/p-dark?t={api.token}", raw=True)           # made the first time it is asked for
    assert code == 200 and hdr["Content-Type"].startswith("audio/") and len(data) > 1_000_000
    assert api.call("DELETE", "/api/music?id=p-dark")[0] == 400                                  # it cannot be removed
    body = api.call("POST", "/api/music/default?id=p-chill")[1]
    assert body["music"]["name"] == "Chill"                                                      # but it can be the default
    assert api.call("DELETE", "/api/music")[0] == 400


def test_a_built_in_song_is_a_choice_like_any_other(tmp_path):
    from wantedclip.automusic import LENGTH, VERSION
    from wantedclip.gui.store import song_file
    brand = {}
    a = render_signature(CLIP, {**EXPORT, "music_track": "p-hype"}, brand)
    b = render_signature(CLIP, {**EXPORT, "music_track": "p-dark"}, brand)
    assert a["music"] == [20, f"hype{VERSION}"] and b["music"] == [20, f"dark{VERSION}"] and a != b     # each one is its own video
    f = song_file(tmp_path, pick_song(brand, {"music_track": "p-chill"}))                              # made on first use, kept for the next
    assert f.name == f"auto_chill_v{VERSION}.wav" and f.parent.name == "presets" and f.stat().st_size > 1_000_000
    import wave
    with wave.open(str(f)) as w:
        assert abs(w.getnframes() / w.getframerate() - LENGTH["chill"]) < 0.1                             # the length the Music page shows is the real one


def test_a_clip_can_be_exported_with_built_in_music(api, video):
    from wantedclip.media import probe
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    api.call("POST", f"/api/projects/{pid}/export-settings", {"music": True, "music_track": "p-dark", "sound": "off"})   # no song of yours needed
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    assert probe(str(api.app.store.dir(pid) / p["clips"][0]["file"])).has_audio


def video_with_sound(tmp_path, name="QKThr [9wCfNFmpL1s].mp4", secs=9, sound=True):
    f = tmp_path / name
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=blue:size=160x90:rate=10:duration={secs}"]
    cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}", "-c:a", "aac"] if sound else ["-an"]
    subprocess.run(cmd + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(f)], check=True)
    return f


def test_a_video_can_be_added_as_a_song_its_whole_sound_is_taken_out(api, tmp_path):
    f = video_with_sound(tmp_path)
    code, body, _ = api.call("POST", "/api/music?name=" + f.name.replace(" ", "%20"), f.read_bytes())
    assert code == 201, body
    song = mine(body)[0]
    assert song["name"] == "QKThr.mp3" and 8.5 < song["duration"] < 10                                  # the video's [id] is not in the name; all 9 seconds are there
    stored = api.app.store.brand_dir / api.app.store.brand()["songs"][0]["file"]
    assert stored.suffix == ".mp3" and not list(api.app.store.brand_dir.glob("upload_*"))             # only the sound is kept, the video upload is gone
    silent = video_with_sound(tmp_path, "silent.mp4", sound=False)
    code, body, _ = api.call("POST", "/api/music?name=silent.mp4", silent.read_bytes())
    assert code == 400 and "no sound" in body["error"] and len(mine(api.call("GET", "/api/brand")[1])) == 1
    assert not list(api.app.store.brand_dir.glob("music_*.mp3.*")) and len(list(api.app.store.brand_dir.glob("music_*"))) == 1       # nothing is left behind by the failure
    assert api.call("POST", "/api/music?name=notes.docx", b"hello")[0] == 400


def test_a_finished_download_can_become_a_song_and_stays_a_download(api, tmp_path):
    f = video_with_sound(tmp_path, "T [abc123xyz].mp4")
    folder = api.app.fetcher.dir / "aaaaaaaaaa"
    folder.mkdir(parents=True)
    (folder / f.name).write_bytes(f.read_bytes())
    api.app.fetcher._items.append({"id": "aaaaaaaaaa", "url": "https://youtu.be/x", "status": "done", "quality": "best", "file": f.name, "title": "T"})
    code, body, _ = api.call("POST", "/api/downloads/aaaaaaaaaa/music", {})
    assert code == 201 and mine(body)[0]["name"] == "T.mp3"
    assert (folder / f.name).is_file()                                                                  # the download itself is still there
    assert api.call("POST", "/api/downloads/bbbbbbbbbb/music", {})[0] == 404


def test_songs_can_be_added_straight_from_files_on_this_computer(api, tmp_path):
    song = tmp_path / "mine.mp3"
    song.write_bytes(tone(tmp_path, "mine.mp3", secs=8, hz=300))
    video = video_with_sound(tmp_path, "Clip [abc123xyz].mp4")
    (tmp_path / "notes.docx").write_bytes(b"hello")
    code, body, _ = api.call("POST", "/api/music/from-paths", {"paths": [str(song), str(video), str(tmp_path / "gone.mp3"), str(tmp_path / "notes.docx"), "relative.mp3"]})
    assert code == 201 and [x["name"] for x in mine(body)] == ["mine.mp3", "Clip.mp3"]
    assert len(body["added_ids"]) == 2 and len(body["problems"]) == 3 and "was not found" in body["problems"][0] and "use a sound file" in body["problems"][1]
    assert song.is_file() and video.is_file()                                                       # nothing was moved or deleted: the app only reads them
    code, body, _ = api.call("POST", "/api/music/from-paths", {"paths": [str(tmp_path / "gone.mp3")]})
    assert code == 400 and "was not found" in body["error"]
    assert api.call("POST", "/api/music/from-paths", {})[0] == 400


def test_the_song_window_lists_several_files_and_is_not_the_browsers_picker(api, monkeypatch):
    import sys
    from wantedclip.gui import server as srv
    monkeypatch.setattr(srv.os, "name", "nt")
    cmds = srv.browse_commands("music")
    monkeypatch.undo()
    script = cmds[0][-1]
    assert cmds[0][0] == "powershell.exe" and "Multiselect = $true" in script and "Songs and videos" in script and "*.mp3" in script and "*.mp4" in script
    assert "Choose a video" not in script and cmds[-1][0] == sys.executable and "askopenfilenames" in cmds[-1][-1]
    assert "Choose a video" in srv.browse_commands("video")[0][-1] or sys.platform != "win32"
    monkeypatch.setattr(srv, "browse_commands", lambda kind="video": [[sys.executable, "-c", "print('C:/a/one.mp3'); print('C:/a/two.mp4')"]])
    assert api.call("POST", "/api/browse?kind=music", {})[1] == {"paths": ["C:/a/one.mp3", "C:/a/two.mp4"]}


class FakeTube:
    """A stand-in for yt-dlp: a search, a lookup, and a download that writes a real mp3."""
    seen = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True):
        FakeTube.seen.append((url, download, (self.opts.get("extractor_args") or {}).get("youtube", {}).get("player_client")))
        if url.startswith("ytsearch"):
            return {"entries": [{"id": "aaaaaaaaaaa", "title": "Viral Phonk", "channel": "Some Channel", "duration": 150}, None, {"id": "bbbbbbbbbbb", "title": "Second", "uploader": "Other", "duration": None}]}
        if "toolong" in url:
            return {"id": "toolong", "title": "Ten hours", "duration": 36000}
        info = {"id": "9wCfNFmpL1s", "title": "QKThr (official)", "duration": 90}
        if download:
            if FakeTube.fail403 and not (self.opts.get("extractor_args") or {}).get("youtube"):
                raise RuntimeError("unable to download video data: HTTP Error 403: Forbidden")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=500:duration=8", str(Path(self.opts["outtmpl"]).parent / "9wCfNFmpL1s.mp3")], check=True)
        return info
    fail403 = False


def fake_tube(monkeypatch):
    import sys
    import types
    FakeTube.seen, FakeTube.fail403 = [], False
    module = types.ModuleType("yt_dlp")
    module.YoutubeDL = FakeTube
    module.utils = types.SimpleNamespace(DownloadError=RuntimeError)
    monkeypatch.setitem(sys.modules, "yt_dlp", module)


def test_a_song_can_be_found_on_youtube_by_name_or_link_and_added(api, monkeypatch):
    fake_tube(monkeypatch)
    code, body, _ = api.call("POST", "/api/music/search", {"q": "viral phonk"})
    assert code == 200 and [r["title"] for r in body["results"]] == ["Viral Phonk", "Second"]
    assert body["results"][0] == {"id": "aaaaaaaaaaa", "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "title": "Viral Phonk", "channel": "Some Channel", "seconds": 150}
    assert body["results"][1]["channel"] == "Other" and body["results"][1]["seconds"] is None
    assert FakeTube.seen[0][0] == "ytsearch8:viral phonk"
    code, body, _ = api.call("POST", "/api/music/search", {"q": "https://www.youtube.com/watch?v=9wCfNFmpL1s"})
    assert code == 200 and body["results"][0]["id"] == "9wCfNFmpL1s"                                 # a pasted link is looked up, not searched
    assert api.call("POST", "/api/music/search", {"q": "  "})[0] == 400

    code, body, _ = api.call("POST", "/api/music/from-link", {"url": "https://www.youtube.com/watch?v=9wCfNFmpL1s"})
    assert code == 201 and mine(body)[0]["name"] == "QKThr official.mp3" and 7 < mine(body)[0]["duration"] < 9
    assert not list(api.app.store.brand_dir.glob("yt_*"))                                            # the working folder is gone; only the song stays
    assert api.call("POST", "/api/music/from-link", {"url": "https://example.com/song"})[0] == 400  # only YouTube
    code, body, _ = api.call("POST", "/api/music/from-link", {"url": "https://www.youtube.com/watch?v=toolong"})
    assert code == 400 and "too long for a song" in body["error"] and len(mine(api.call("GET", "/api/brand")[1])) == 1


def test_a_403_while_getting_a_song_is_asked_again_another_way(api, monkeypatch):
    fake_tube(monkeypatch)
    FakeTube.fail403 = True
    code, body, _ = api.call("POST", "/api/music/from-link", {"url": "https://www.youtube.com/watch?v=9wCfNFmpL1s"})
    assert code == 201 and mine(body)[0]["name"] == "QKThr official.mp3"
    assert [c for _, d, c in FakeTube.seen if d] == [None, ["web_safari"]]                           # the normal way was refused; the next one worked


# ----------------------------------------------------------------------------- a clip's own song (overrides the project's)

def test_a_clip_can_choose_its_own_song_or_no_music_at_all(tmp_path):
    from wantedclip.gui.store import clip_song
    brand = {"music": {"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1},
             "songs": [{"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1}, {"id": "s2", "file": "b.mp3", "name": "b", "duration": 9, "rev": 2}]}
    on = {"music": True}
    assert clip_song(brand, on, {})["id"] == "s1"                                       # nothing chosen on the clip: the project's song
    assert clip_song(brand, on, {"music_track": "s2"})["id"] == "s2"                    # the clip's own choice wins
    assert clip_song(brand, on, {"music_track": "none"}) is None                        # this clip: no music, even though the project has music on
    assert clip_song(brand, {"music": False}, {"music_track": "s2"})["id"] == "s2"      # the clip's own song plays even with the project's music off
    assert clip_song(brand, {"music": False}, {}) is None                               # neither chose a song
    assert clip_song(brand, on, {"music_track": "gone"})["id"] == "s1"                  # a song that no longer exists: back to the project's


def test_a_clips_own_song_is_part_of_what_it_was_made_from(tmp_path):
    brand = {"music": {"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1},
             "songs": [{"id": "s1", "file": "a.mp3", "name": "a", "duration": 9, "rev": 1}, {"id": "s2", "file": "b.mp3", "name": "b", "duration": 9, "rev": 2}]}
    project_song = render_signature(CLIP, EXPORT, brand)
    own_song = render_signature({**CLIP, "music_track": "s2"}, EXPORT, brand)
    none_at_all = render_signature({**CLIP, "music_track": "none"}, EXPORT, brand)
    assert own_song != project_song and "music" in own_song                            # a different clip-level song is a different video
    assert "music" not in none_at_all                                                   # this clip has no music, even though the project does


def test_a_clip_patch_can_set_and_clear_its_own_song(api, video, tmp_path):
    first = add(api, tmp_path, "first.mp3")["added"]
    second = add(api, tmp_path, "second.mp3")["added"]
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"music_track": second})
    assert code == 200 and c["music_track"] == second
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"music_track": "none"})
    assert code == 200 and c["music_track"] == "none"
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"music_track": "not-a-real-song"})
    assert code == 400
    code, c, _ = api.call("POST", f"/api/projects/{pid}/clips/0", {"music_track": ""})
    assert code == 200 and "music_track" not in c


def test_the_duck_setting_is_saved_and_checked(api, video):
    pid = create(api, video, reframe="center", res="720", n=1)
    code, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_duck": "gentle"})
    assert code == 200 and p["export"]["music_duck"] == "gentle"
    code, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_duck": "not-a-level"})
    assert code == 200 and p["export"]["music_duck"] == "gentle"                        # junk keeps today's choice
    code, p, _ = api.call("POST", f"/api/projects/{pid}/export-settings", {"music_duck": "off"})
    assert p["export"]["music_duck"] == "off"


def test_different_duck_settings_mean_a_different_video(tmp_path):
    brand = {}
    off = render_signature(CLIP, {**EXPORT, "music_duck": "off"}, brand)
    strong = render_signature(CLIP, {**EXPORT, "music_duck": "strong"}, brand)          # the default: not flagged
    gentle = render_signature(CLIP, {**EXPORT, "music_duck": "gentle"}, brand)
    assert off != strong and gentle != strong and "music_duck" not in strong.get("music", []) and off["music"][-1] == "off"


def test_a_clips_own_song_choice_really_changes_the_exported_sound(api, video, tmp_path):
    from wantedclip.media import probe

    def level(path, flt):
        r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", f"{flt},volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True)
        line = [x for x in r.stderr.splitlines() if "mean_volume" in x][-1]
        return float(line.split("mean_volume:")[1].split("dB")[0])
    low = add(api, tmp_path, "low.mp3", hz=400)["added"]
    high = add(api, tmp_path, "high.mp3", hz=4000)["added"]
    pid = create(api, video, reframe="center", res="720", n=1)
    api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" for c in p["clips"]))
    api.call("POST", f"/api/projects/{pid}/export-settings", {"music": True, "music_track": low, "sound": "off"})
    api.call("POST", f"/api/projects/{pid}/clips/0", {"music_track": high})            # this clip plays the high track instead
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    out = api.app.store.dir(pid) / p["clips"][0]["file"]
    assert probe(str(out)).has_audio
    assert level(out, "highpass=f=2500") > level(out, "lowpass=f=1000") + 15           # the 4 kHz clip-level choice is what plays, not the project's 400 Hz
    api.call("POST", f"/api/projects/{pid}/clips/0", {"music_track": "none"})
    api.call("POST", f"/api/projects/{pid}/export", {})
    p = api.wait(pid, lambda p: p["status"] == "ready" and all(c["render"] == "done" and not c["stale"] for c in p["clips"]))
    silent = api.app.store.dir(pid) / p["clips"][0]["file"]
    assert not probe(str(silent)).has_audio                                            # "none": the sound was off, and now no music either
