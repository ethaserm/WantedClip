"""The stream clipper: spikes in chat speed -> ranked moments -> clips that start just before each spike."""
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from wantedclip import streamclip as sc

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def fake_stream_chat(hours=6.0, base_rate=0.6, events=((5000, 8, 20), (12000, 4, 20), (18000, 12, 25)), seed=3):
    """Poisson chat at a normal speed, plus events (time, times-normal, seconds): chat jumps AFTER each event time."""
    rng = np.random.default_rng(seed)
    total = int(hours * 3600)
    rate = np.full(total, base_rate)
    for t, mult, secs in events:
        rate[t + 8:t + 8 + secs] = base_rate * mult              # chat reacts about 8 seconds later
    out = []
    for sec in range(total):
        for _ in range(rng.poisson(rate[sec])):
            out.append((sec + float(rng.random()), "lol that was insane" if rate[sec] > base_rate * 2 else "ok"))
    return out


def test_a_six_hour_stream_gives_the_real_spikes_ranked_by_strength():
    chat = fake_stream_chat()
    spikes = sc.find_spikes(chat, 6 * 3600)
    assert len(spikes) >= 3
    top3 = spikes[:3]
    assert [round(s["time"], -3) for s in sorted(top3, key=lambda s: s["time"])] == [5000, 12000, 18000]
    assert abs(top3[0]["time"] - 18030) < 40                    # the strongest is the 12x event
    for s in top3:
        assert s["ratio"] > 2.5 and s["rise"] <= s["time"] and s["time"] - s["rise"] < 60
    assert all(s["score"] >= spikes[i + 1]["score"] for i, s in enumerate(spikes[:-1]))


def test_spikes_close_together_are_merged_and_a_flat_chat_has_none():
    chat = fake_stream_chat(hours=1, events=((1000, 8, 20), (1030, 8, 20)))
    near = [s for s in sc.find_spikes(chat, 3600) if 900 < s["time"] < 1200]
    assert len(near) == 1
    flat = fake_stream_chat(hours=1, events=())
    assert sc.find_spikes(flat, 3600) == [] and sc.find_spikes([], 3600) == []


def test_a_busy_stream_is_judged_against_itself():
    quiet = sc.find_spikes(fake_stream_chat(hours=1, base_rate=0.3, events=((2000, 6, 20),)), 3600)
    busy = sc.find_spikes(fake_stream_chat(hours=1, base_rate=6.0, events=((2000, 6, 20),)), 3600)
    assert quiet and busy and abs(quiet[0]["time"] - busy[0]["time"]) < 40            # same moment found at very different chat speeds


def test_clips_start_before_the_spike_began_and_keep_sensible_lengths():
    spikes = [{"time": 1000.0, "rise": 990.0, "score": 9, "ratio": 5, "msgs_per_s": 3, "baseline_per_s": 0.5, "hype": 0.2, "n_messages": 50},
              {"time": 5.0, "rise": 0.0, "score": 5, "ratio": 4, "msgs_per_s": 3, "baseline_per_s": 0.5, "hype": 0.0, "n_messages": 20},
              {"time": 3000.0, "rise": 2000.0, "score": 4, "ratio": 3, "msgs_per_s": 3, "baseline_per_s": 0.5, "hype": 0.0, "n_messages": 90}]
    a, b, c = sc.plan_clips(spikes, 3600, lead=15, tail=10)
    assert a["start"] == 975 and a["end"] == 1010 and a["rank"] == 1
    assert b["start"] == 0 and b["end"] - b["start"] >= 15                    # near the start: never negative, never too short
    assert c["end"] - c["start"] == 60                                          # a very long rise is capped
    end = sc.plan_clips([{**spikes[0], "time": 3595.0, "rise": 3590.0}], 3600)[0]
    assert end["end"] == 3600 and end["end"] - end["start"] >= 15              # near the end of the stream


def test_hype_words_in_chat_raise_the_score():
    base = fake_stream_chat(hours=1, events=((2000, 6, 20),))
    plain = [(t, "ok") for t, _ in base]
    hyped = [(t, "CLIP IT LOL omg!!") for t, _ in base]
    assert sc.find_spikes(hyped, 3600)[0]["score"] > sc.find_spikes(plain, 3600)[0]["score"]


def test_every_chat_file_format_is_read(tmp_path):
    p = tmp_path / "a.json"
    p.write_text(json.dumps([{"time_in_seconds": 12.5, "message": "hi"}, {"time_in_seconds": 3, "message": "yo"}]))   # chat-downloader
    assert sc.load_chat(p) == [(3.0, "yo"), (12.5, "hi")]
    p.write_text(json.dumps({"comments": [{"content_offset_seconds": 7.0, "message": {"body": "gg"}}]}))              # TwitchDownloader
    assert sc.load_chat(p) == [(7.0, "gg")]
    line = {"replayChatItemAction": {"videoOffsetTimeMsec": "9000", "actions": [{"addChatItemAction": {"item": {
        "liveChatTextMessageRenderer": {"message": {"runs": [{"text": "wow "}, {"text": "that"}]}}}}}]}}
    p.write_text(json.dumps(line) + "\n" + json.dumps(line).replace("9000", "4000") + "\n")                           # yt-dlp live_chat.json
    assert sc.load_chat(p) == [(4.0, "wow that"), (9.0, "wow that")]
    t = tmp_path / "b.txt"
    t.write_text("# my log\n0:01:30 omg\n83,lol\n1:00:05\nnot a line\n-5 early\n")                                      # plain text
    assert sc.load_chat(t) == [(83.0, "lol"), (90.0, "omg"), (3605.0, "")]


@needs_ffmpeg
def test_one_command_makes_a_clips_folder_of_the_top_moments(tmp_path):
    video = tmp_path / "stream.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=240",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=240", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    chat = fake_stream_chat(hours=240 / 3600, base_rate=0.8, events=((100, 10, 15),), seed=5)
    chat_file = tmp_path / "chat.json"
    chat_file.write_text(json.dumps([{"time_in_seconds": t, "message": m} for t, m in chat]))
    out = tmp_path / "clips"
    assert sc.main([str(video), "--chat", str(chat_file), "-o", str(out), "--top", "3"]) == 0
    clips = sorted(out.glob("clip_*.mp4"))
    assert clips and clips[0].name.startswith("clip_01_at_")
    report = (out / "moments.txt").read_text(encoding="utf-8")
    assert "normal chat speed" in report and "#1" in report and (out / "moments.csv").is_file()
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clips[0])],
                               capture_output=True, text=True).stdout)
    assert 15 <= dur <= 60
    first = sc.load_chat(chat_file)
    moment = [m for m in sc.run(str(video), str(chat_file), tmp_path / "dry", top=1, dry_run=True, log=lambda *_: None)][0]
    assert moment["start"] <= 100 + 8 and moment["end"] >= 100 + 8        # the clip covers the real moment, starting before the chat reacted
    assert not list((tmp_path / "dry").glob("*.mp4")) and first


@needs_ffmpeg
def test_the_shorts_option_makes_vertical_clips(tmp_path):
    video = tmp_path / "stream.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=15:duration=200",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=200", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    chat = fake_stream_chat(hours=200 / 3600, base_rate=0.8, events=((80, 10, 15),), seed=6)
    chat_file = tmp_path / "chat.json"
    chat_file.write_text(json.dumps([{"time_in_seconds": t, "message": m} for t, m in chat]))
    moments = sc.run(str(video), str(chat_file), tmp_path / "shorts", top=1, shorts=True, log=lambda *_: None)
    assert moments and moments[0].get("file")
    f = tmp_path / "shorts" / moments[0]["file"]
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(f)],
                          capture_output=True, text=True).stdout.strip()
    assert size == "1080,1920"


def test_helpful_errors(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_text("nothing useful here\n")
    with pytest.raises(SystemExit):
        sc.run("x.mp4", str(empty), tmp_path / "o", dry_run=True, duration=100)
    with pytest.raises(SystemExit):
        sc.main([str(tmp_path / "nope.mp4")])                                       # no chat given


# ---------------------------------------------------------------- live mode: clips appear while the stream is still going

def _feed(watcher, chat, t0, now, fed):
    """Hand over every chat message that has 'arrived' by now (fed = how many were already given)."""
    while fed < len(chat) and t0 + chat[fed][0] <= now:
        watcher.add(t0 + chat[fed][0], chat[fed][1])
        fed += 1
    return fed


@needs_ffmpeg
def test_live_watcher_clips_a_spike_soon_after_it_happens_and_only_once(tmp_path):
    video = tmp_path / "rec.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=400",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=400", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
    chat = fake_stream_chat(hours=400 / 3600, base_rate=0.8, events=((150, 10, 15), (300, 8, 15)), seed=11)
    t0, latency = 5000.0, 15.0
    state = {"now": t0}
    w = sc.LiveWatcher(tmp_path / "clips", warmup=60, latency=latency, log=lambda *_: None,
                       rec_duration=lambda: min(400.0, max(0.0, state["now"] - t0 - latency)))
    w.video = str(video)
    fed, first_clip_at = 0, {}
    now = t0
    while now < t0 + 400:
        now += 5
        state["now"] = now
        fed = _feed(w, chat, t0, now, fed)
        for m in w.step(now):
            first_clip_at[round(m["time"], -2)] = now - t0
    clips = sorted((tmp_path / "clips").glob("clip_*.mp4"))
    assert len(clips) == 2 and len(w.moments) == 2                                        # one clip per real spike, no repeats
    for m in w.moments:
        assert m["start"] <= m["time"] <= m["end"] and m["rec_start"] < m["rec_end"]
    assert all(14 <= (m["rec_end"] - m["rec_start"]) <= 62 for m in w.moments)
    spike_times = sorted(m["time"] for m in w.moments)
    assert abs(spike_times[0] - 162) < 30 and abs(spike_times[1] - 318) < 30                          # the real spikes, not noise in between
    assert all(at - m["time"] < 60 for m, at in zip(sorted(w.moments, key=lambda m: m["time"]), sorted(first_clip_at.values())))   # ready about a minute after
    text = (tmp_path / "clips" / "moments.txt").read_text(encoding="utf-8")
    assert "#1" in text and "#2" in text and "normal chat speed" in text


def test_live_watcher_waits_for_the_warmup_and_for_the_recording_to_catch_up(tmp_path):
    cuts = []
    t0, latency = 0.0, 15.0
    state = {"now": 0.0}
    w = sc.LiveWatcher(tmp_path, warmup=50, latency=latency, log=lambda *_: None,
                       cut=lambda video, a, b, path: cuts.append((round(a), round(b))),
                       rec_duration=lambda: max(0.0, state["now"] - latency))
    chat = fake_stream_chat(hours=200 / 3600, base_rate=0.8, events=((30, 12, 15),), seed=2)           # a big spike very early (peak near 42 s)
    fed, seen = 0, {}
    for now in range(5, 200, 5):
        state["now"] = float(now)
        fed = _feed(w, chat, t0, float(now), fed)
        w.step(float(now))
        seen[now] = (len(cuts), len(w.pending))
    assert all(c == 0 and p == 0 for n, (c, p) in seen.items() if n <= 50)                              # still learning what normal is
    assert any(c == 0 and p == 1 for n, (c, p) in seen.items() if 55 <= n <= 70)                        # found, but the recording has not caught up yet
    assert seen[195][0] == 1 and seen[195][1] == 0 and cuts[0][0] < 40                                 # then it is cut, starting before the spike


def test_live_watcher_survives_a_failed_cut_and_respects_max_clips(tmp_path):
    calls = []

    def flaky(video, a, b, path):
        calls.append(path.name)
        if len(calls) == 1:
            raise RuntimeError("ffmpeg could not cut")
    chat = fake_stream_chat(hours=500 / 3600, base_rate=0.8, events=((120, 10, 15), (300, 10, 15), (420, 10, 15)), seed=4)
    w = sc.LiveWatcher(tmp_path, warmup=60, latency=0.0, max_clips=1, log=lambda *_: None, cut=flaky, rec_duration=lambda: 10_000.0)
    fed = 0
    for now in range(5, 500, 5):
        fed = _feed(w, chat, 0.0, float(now), fed)
        w.step(float(now))
    assert len(w.moments) == 1 and len(calls) >= 2                                                    # the first cut failed, the next worked, then it stopped


def test_live_needs_a_link():
    with pytest.raises(SystemExit):
        sc.main(["not-a-link.mp4", "--live"])


def test_a_live_baseline_only_uses_the_past():
    chat = fake_stream_chat(hours=600 / 3600, base_rate=0.8, events=((200, 10, 15),), seed=21)
    part = [c for c in chat if c[0] < 230]
    live = sc.find_spikes(part, 230, causal=True)
    assert live and abs(live[0]["time"] - 212) < 30 and live[0]["ratio"] > 4
    assert sc.find_spikes([c for c in chat if c[0] < 150], 150, causal=True) == []              # a quiet start gives no false alarm


# ---------------------------------------------------------------- the app-style features: filters, ratings, flagged moments, clip now

def test_commands_bots_and_promo_lines_are_not_counted_as_chat():
    assert sc.is_noise("!uptime") and sc.is_noise("/me hi") and sc.is_noise("please follow the channel") and sc.is_noise("use code SAVE10")
    assert sc.is_noise("hello", author="Nightbot") and sc.is_noise("see https://example.com") and sc.is_noise("   ")
    assert not sc.is_noise("LOL that was insane") and not sc.is_noise("D3", author="viewer42")
    w = sc.LiveWatcher("x", warmup=0)
    for text, author in (("!uptime", ""), ("gg", "nightbot"), ("PogChamp", "fan")):
        w.add(100.0, text, author)
    assert len(w.chat) == 1 and w.chat[0][1] == "PogChamp"


def test_a_spike_has_a_zero_to_hundred_rating_and_the_words_chat_spammed():
    assert sc.rating_of(0) == 0 and 25 <= sc.rating_of(3) <= 30 and 58 <= sc.rating_of(9) <= 60 and sc.rating_of(10) == 63 and sc.rating_of(30) >= 94
    top = sc.top_tokens(["LOL", "lol that", "D3 D3", "d3 wow", "lol", "other"], 3)
    assert top[0] == ("LOL", 3) and ("D3", 2) in top and all(k != "other" for k, _ in top)
    base = fake_stream_chat(hours=1, events=((2000, 8, 20),))
    spike = sc.find_spikes(base, 3600)[0]
    assert spike["rating"] >= 80 and spike["top"] and spike["top"][0][0].lower() == "lol"


def _run_live(chat, **kw):
    state = {"now": 0.0}
    w = sc.LiveWatcher("unused", warmup=60, latency=0.0, log=lambda *_: None, rec_duration=lambda: max(0.0, state["now"] - 1), **kw)
    fed = 0
    for now in range(5, int(chat[-1][0]) + 30, 5):
        state["now"] = float(now)
        fed = _feed(w, chat, 0.0, float(now), fed)
        w.step(float(now))
    return w, state


def test_moments_below_the_auto_clip_rating_are_flagged_and_can_be_clipped_later():
    chat = fake_stream_chat(hours=700 / 3600, base_rate=0.8, events=((150, 12, 15), (400, 3.2, 15)), seed=8)
    clips, flags = [], []
    w, state = _run_live(chat, auto_rating=70, on_clip=lambda m: clips.append(m["n"]), on_flag=lambda m: flags.append(m["n"]), min_score=3.0)
    assert clips == [1] and flags and w.flagged and w.flagged[0]["state"] == "flagged" and w.flagged[0]["rating"] < 70
    n = w.flagged[0]["n"]
    assert w.clip_flagged(n)["state"] == "clipped" and not [m for m in w.flagged if m["n"] == n] and n in clips
    assert w.clip_flagged(999) is None
    assert [m["n"] for m in w.all_moments()] == sorted(m["n"] for m in w.all_moments())


def test_clip_now_clips_the_latest_stretch_whatever_the_chat_did():
    made = []
    state = {"now": 500.0}
    w = sc.LiveWatcher("x", warmup=10**6, latency=15.0, log=lambda *_: None, rec_duration=lambda: 480.0, on_clip=lambda m: made.append(m))
    assert w.clip_now(500.0) is None                                         # nothing is being watched yet
    w.add(100.0, "hi")
    plan = w.clip_now(500.0, seconds=40)
    assert plan and made and plan["manual"] and plan["state"] == "clipped"
    assert round(plan["rec_end"] - plan["rec_start"]) == 39 and plan["rec_end"] == 479.0
    short = sc.LiveWatcher("x", log=lambda *_: None, rec_duration=lambda: 2.0)
    short.add(1.0, "x")
    assert short.clip_now(5.0) is None                                       # the recording is too short to clip


# ---------------------------------------------------------------- opening a live stream (the part that failed on a real stream)

def test_a_too_strict_format_request_falls_back_to_the_next_one():
    import yt_dlp
    asked = []

    class Fake:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            asked.append(self.opts["format"])
            if self.opts["format"] in ("best[height<=720]/best", "best"):
                raise yt_dlp.utils.DownloadError("ERROR: [youtube] abc: Requested format is not available")
            return {"title": "Big stream", "requested_formats": [{"url": "https://v"}, {"url": "https://a"}]}
    info = sc.resolve_live("https://youtu.be/abc", 720, {"js_runtimes": {"node": {}}}, ydl_class=Fake)
    assert asked == ["best[height<=720]/best", "best", "bv*[height<=720]+ba/b"] and info["title"] == "Big stream"

    class Never(Fake):
        def extract_info(self, url, download=False):
            raise yt_dlp.utils.DownloadError("ERROR: this video is private")
    with pytest.raises(RuntimeError, match="private"):
        sc.resolve_live("https://youtu.be/abc", 720, None, ydl_class=Never)


def test_ffmpeg_gets_one_address_or_separate_picture_and_sound():
    assert sc.ffmpeg_inputs({"url": "https://one", "http_headers": {"User-Agent": "x"}}) == ["-headers", "User-Agent: x\r\n", "-i", "https://one"]
    two = sc.ffmpeg_inputs({"requested_formats": [{"url": "https://v"}, {"url": "https://a"}]})
    assert two == ["-i", "https://v", "-i", "https://a", "-map", "0:v:0?", "-map", "1:a:0?"]


@needs_ffmpeg
def test_start_recording_writes_a_growing_ts_file_and_stops_cleanly(tmp_path, monkeypatch):
    src = tmp_path / "live.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=8",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)], check=True)
    monkeypatch.setattr(sc, "resolve_live", lambda url, quality, extra=None, ydl_class=None: {"title": "My stream", "url": str(src)})
    rec = sc.start_recording("https://youtu.be/x", tmp_path / "work", 720, lambda *_: None, extra={})
    assert rec.title == "My stream"
    for _ in range(100):
        if rec.poll() is not None:
            break
        import time
        time.sleep(0.1)
    assert rec.poll() == 0 and (tmp_path / "work" / "stream.ts").stat().st_size > 1000
    assert sc.find_recording(tmp_path / "work", min_bytes=1000).endswith("stream.ts")
    rec.terminate()                                                          # safe to call after it ended
    broken = sc.Recording(type("P", (), {"poll": lambda s: 1, "stdin": None, "terminate": lambda s: None, "wait": lambda s, timeout=0: 1})(), tmp_path / "none.log")
    assert broken.stderr.read() == ""


def test_check_live_returns_the_stream_title_or_nothing(monkeypatch):
    import yt_dlp

    class Fake:
        live = True

        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            if url.endswith("offline"):
                raise yt_dlp.utils.DownloadError("is offline")
            return {"is_live": self.live, "title": "Late night stream"}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Fake)
    assert sc.check_live("https://twitch.tv/a") == "Late night stream"
    assert sc.check_live("https://twitch.tv/offline") == ""
    Fake.live = False
    assert sc.check_live("https://youtu.be/vod") == ""


# ---------------------------------------------------------------- YouTube live chat through yt-dlp
def _live_action(text, usec, author="viewer", wrapped=True):
    action = {"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {
        "message": {"runs": [{"text": text}]}, "authorName": {"simpleText": author}, "timestampUsec": str(usec)}}}}
    return {"replayChatItemAction": {"actions": [action]}, "videoOffsetTimeMsec": "1234", "isLive": True} if wrapped else action


def test_one_line_of_yt_dlp_live_chat_is_understood():
    line = json.dumps(_live_action("LOL that was insane", 1_700_000_000_500_000, "Sam"))
    assert sc.parse_yt_chat_line(line) == [(1_700_000_000.5, "LOL that was insane", "Sam")]
    assert sc.parse_yt_chat_line(json.dumps(_live_action("plain form", 1_700_000_001_000_000, wrapped=False))) == [(1_700_000_001.0, "plain form", "viewer")]
    emoji = {"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {"message": {"runs": [
        {"text": "wow "}, {"emoji": {"shortcuts": [":fire:"]}}]}, "authorName": {"simpleText": "A"}, "timestampUsec": "1700000002000000"}}}}
    assert sc.parse_yt_chat_line(json.dumps(emoji))[0][1] == "wow :fire:"
    paid = {"addChatItemAction": {"item": {"liveChatPaidMessageRenderer": {"message": {"runs": [{"text": "take my money"}]}, "timestampUsec": "1700000003000000"}}}}
    assert sc.parse_yt_chat_line(json.dumps(paid))[0][1] == "take my money"
    for junk in ("", "not json", "[]", "{}", json.dumps({"addChatItemAction": {"item": {"liveChatTickerPaidMessageItemRenderer": {}}}}),
                 json.dumps({"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {"message": {"runs": [{"text": "x"}]}}}}})):   # no timestamp
        assert sc.parse_yt_chat_line(junk) == []


def test_the_yt_dlp_chat_command_asks_only_for_the_live_chat():
    cmd = sc.ytdlp_chat_command("https://www.youtube.com/watch?v=abc", Path("/tmp/x/chat"), {"js_runtimes": {"deno": {}}, "cookiefile": "/c.txt"})
    opts = json.loads(cmd[3])
    assert cmd[0] == sys.executable and cmd[4] == "https://www.youtube.com/watch?v=abc"
    assert opts["skip_download"] and opts["writesubtitles"] and opts["subtitleslangs"] == ["live_chat"] and opts["nopart"]
    assert opts["outtmpl"].endswith("chat") and opts["js_runtimes"] == {"deno": {}} and opts["cookiefile"] == "/c.txt"


def test_the_helper_script_runs_with_the_installed_yt_dlp_and_fails_cleanly(tmp_path):
    cmd = sc.ytdlp_chat_command("http://127.0.0.1:9/nothing", tmp_path / "chat", {"socket_timeout": 3, "retries": 0, "extractor_retries": 0})
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "ERROR" in r.stderr                       # no traceback, no crash: a plain error line


FAKE_YTDLP = '''
import json, sys, time
stem, mode = sys.argv[1], sys.argv[2]
if mode == "fail":
    print("ERROR: [youtube] abc: Sign in to confirm you're not a bot", file=sys.stderr)
    sys.exit(1)
out = open(stem + ".live_chat.json", "w", encoding="utf-8")
for i in range(4):
    a = {"addChatItemAction": {"item": {"liveChatTextMessageRenderer": {"message": {"runs": [{"text": "msg %d" % i}]},
         "authorName": {"simpleText": "v"}, "timestampUsec": str(int(time.time() * 1e6) + i * 1000000)}}}}
    out.write(json.dumps({"replayChatItemAction": {"actions": [a]}, "videoOffsetTimeMsec": "0"}) + "\\n")
    out.flush()
    time.sleep(0.3)
if mode == "hang":
    out.write('{"partial": ')                    # a half-written line must not break anything
    out.flush()
    time.sleep(60)
'''


@pytest.fixture
def fake_ytdlp(tmp_path, monkeypatch):
    script = tmp_path / "fake_ytdlp.py"
    script.write_text(FAKE_YTDLP)

    def use(mode):
        monkeypatch.setattr(sc, "ytdlp_chat_command", lambda url, stem, extra=None: [sys.executable, str(script), str(stem), mode])
    return use


def test_youtube_chat_is_followed_while_yt_dlp_writes_it(tmp_path, fake_ytdlp):
    fake_ytdlp("run")
    got, opened = [], []
    n = sc.read_chat_ytdlp("https://www.youtube.com/watch?v=abc", lambda w, t, a: got.append((w, t, a)), threading.Event(),
                           on_open=lambda: opened.append(1), work=tmp_path / "chat")
    assert n == 4 and opened == [1] and abs(got[0][0] - time.time()) < 60 and got[0][1:] == ("msg 0", "v") and got[3][1] == "msg 3"
    assert got[3][0] > got[0][0] + 3.0                                  # time stamps come from the file, one second apart or more


def test_stopping_ends_yt_dlp_quickly_even_in_the_middle_of_a_line(tmp_path, fake_ytdlp):
    fake_ytdlp("hang")
    stop, got = threading.Event(), []
    threading.Timer(2.0, stop.set).start()
    t0 = time.time()
    n = sc.read_chat_ytdlp("https://www.youtube.com/watch?v=abc", lambda w, t, a: got.append(t), stop, work=tmp_path / "chat")
    assert time.time() - t0 < 10 and n == 4 and got == ["msg 0", "msg 1", "msg 2", "msg 3"]


def test_a_yt_dlp_failure_gives_a_plain_reason(tmp_path, fake_ytdlp):
    fake_ytdlp("fail")
    with pytest.raises(sc.ChatUnavailable) as e:
        sc.read_chat_ytdlp("https://www.youtube.com/watch?v=abc", lambda *a: None, threading.Event(), work=tmp_path / "chat")
    assert "not a bot" in str(e.value) and "ERROR" not in str(e.value) and not e.value.permanent


def test_youtube_chat_falls_back_to_the_helper_and_twitch_goes_straight_to_it(monkeypatch):
    calls = []

    def ytdlp(*a, **k):
        calls.append("ytdlp")
        raise sc.ChatUnavailable("yt-dlp said no.")
    monkeypatch.setattr(sc, "read_chat_ytdlp", ytdlp)
    monkeypatch.setattr(sc, "read_chat_helper", lambda *a, **k: calls.append("helper") or 7)
    assert sc.read_chat("https://www.youtube.com/watch?v=abc", lambda *a: None, threading.Event()) == 7 and calls == ["ytdlp", "helper"]
    calls.clear()
    assert sc.read_chat("https://www.twitch.tv/x", lambda *a: None, threading.Event()) == 7 and calls == ["helper"]
    # both fail: both reasons are shown; a missing helper only shows the yt-dlp reason
    monkeypatch.setattr(sc, "read_chat_helper", lambda *a, **k: (_ for _ in ()).throw(sc.ChatUnavailable("ParsingError: Unable to parse initial video data")))
    with pytest.raises(sc.ChatUnavailable) as e:
        sc.read_chat("https://www.youtube.com/watch?v=abc", lambda *a: None, threading.Event())
    assert "yt-dlp said no" in str(e.value) and "Unable to parse" in str(e.value)
    monkeypatch.setattr(sc, "read_chat_helper", lambda *a, **k: (_ for _ in ()).throw(sc.ChatUnavailable("install it", permanent=True)))
    with pytest.raises(sc.ChatUnavailable) as e:
        sc.read_chat("https://www.youtube.com/watch?v=abc", lambda *a: None, threading.Event())
    assert str(e.value) == "yt-dlp said no."


def test_a_clock_that_disagrees_with_the_chat_cannot_make_the_watcher_run_out_of_memory(tmp_path):
    told = []
    w = sc.LiveWatcher(tmp_path, warmup=0.0, log=told.append)
    w.add(1_700_000_000.0, "hello", "viewer")                       # chat stamped in 2023 ...
    assert w.step(1_790_000_000.0) == [] and w.step(1_790_000_010.0) == []        # ... on a computer whose clock says 2026
    assert len(told) == 1 and "clock" in told[0]


# ---------------------------------------------------------------- looking back at what was missed
def fake_loudness(seconds=1800, bursts=((300, 6, 16), (900, 5, 12), (1500, 8, 20)), seed=3):
    rng = np.random.default_rng(seed)
    loud = list(-30 + rng.normal(0, 1.5, seconds))                      # a streamer talking at a steady level
    for at, length, db in bursts:                                        # (when, how long, how much louder)
        for i in range(at, min(seconds, at + length)):
            loud[i] += db
    return loud


def test_loud_moments_are_found_ranked_and_spaced_out():
    found = sc.find_loud_moments(fake_loudness(), min_score=4.0)
    times = [m["time"] for m in found]
    assert len(found) == 3 and all(abs(t - a) < 10 for t, a in zip(times, (303, 902, 1504)))
    by_rating = sorted(found, key=lambda m: -m["rating"])
    assert abs(by_rating[0]["time"] - 1504) < 10                           # the biggest jump is rated highest
    assert all(m["source"] == "video" and 0 < m["rating"] <= 100 and m["ratio"] > 8 and "dB louder" in m["top"][0] for m in found)
    plans = sc.plan_clips(found, 1800, lead=20, tail=12)
    assert all(15 <= p["end"] - p["start"] <= 60 and p["start"] < p["time"] < p["end"] for p in plans)
    # a steady loud passage, silence and too-short input are not moments
    assert sc.find_loud_moments([-30.0] * 600) == [] and sc.find_loud_moments([-90.0] * 600) == [] and sc.find_loud_moments([-20.0] * 10) == []
    steady = fake_loudness(bursts=((200, 600, 15),))                       # ten minutes louder: that is the new normal, not a moment
    assert len(sc.find_loud_moments(steady, min_score=4.0)) <= 1
    # lower sensitivity finds fewer
    assert len(sc.find_loud_moments(fake_loudness(), min_score=12.0)) < 3


PLAYLIST = "#EXTM3U\n#EXT-X-TARGETDURATION:5\n" + "".join(f"#EXTINF:5.000,\nhttps://x/seg{i}.ts\n" for i in range(1200))     # 100 minutes


def test_the_rewind_option_is_worked_out_from_the_playlist():
    assert sc.hls_window(PLAYLIST, 3600) == (720, 3600.0, 6000.0)
    assert sc.hls_window(PLAYLIST, 99999)[0] == 1200 and sc.hls_window("", 60) == (0, 0.0, 0.0)
    info = {"url": "https://m/hls.m3u8", "protocol": "m3u8_native", "http_headers": {"User-Agent": "x"}}
    logs = []
    args, got, total = sc.rewind_args(info, 3600, logs.append, fetch=lambda url, headers: PLAYLIST)
    assert args == ["-live_start_index", "-720"] and got == 3600.0 and total == 6000.0
    assert sc.rewind_args(info, 10, logs.append, fetch=lambda u, h: PLAYLIST)[0] == []                  # ffmpeg already starts a few segments back
    assert sc.rewind_args({"url": "https://m/video.mp4"}, 3600, logs.append, fetch=lambda u, h: PLAYLIST) == ([], 0.0, 0.0)
    assert sc.rewind_args(info, 3600, logs.append, fetch=lambda u, h: 1 / 0) == ([], 0.0, 0.0) and any("Could not read" in t for t in logs)


def test_a_recording_with_a_look_back_starts_earlier_in_every_input(tmp_path, monkeypatch):
    two = {"title": "T", "requested_formats": [{"url": "https://m/v.m3u8", "protocol": "m3u8_native"}, {"url": "https://m/a.m3u8", "protocol": "m3u8_native"}]}
    monkeypatch.setattr(sc, "resolve_live", lambda url, q, extra=None: two)
    seen = {}

    class P:
        def __init__(self, cmd, **k):
            seen["cmd"] = cmd
    monkeypatch.setattr(sc.subprocess, "Popen", P)
    rec = sc.start_recording("https://www.youtube.com/watch?v=abc", tmp_path, 720, lambda t: None, lookback=1800, fetch=lambda u, h: PLAYLIST)
    cmd = seen["cmd"]
    assert cmd.count("-live_start_index") == 2 and all(cmd[i - 2] == "-live_start_index" for i, a in enumerate(cmd) if a == "-i")
    assert rec.preroll == 1800.0 and rec.window == 6000.0
    rec = sc.start_recording("https://www.youtube.com/watch?v=abc", tmp_path, 720, lambda t: None, fetch=lambda u, h: PLAYLIST)      # no look back
    assert "-live_start_index" not in seen["cmd"] and rec.preroll == 0.0


def test_missed_moments_are_numbered_and_clipped_or_flagged_by_rating(tmp_path):
    clipped = []
    w = sc.LiveWatcher(tmp_path, auto_rating=50, on_clip=clipped.append, log=lambda t: None)
    plans = [{"time": 100.0, "rating": 70, "ratio": 12.0, "top": ["+12 dB louder than usual"], "rec_start": 80.0, "rec_end": 120.0, "source": "video"},
             {"time": 50.0, "rating": 30, "ratio": 6.0, "top": [], "rec_start": 30.0, "rec_end": 70.0, "source": "video"}]
    done = w.add_backlog(plans)
    assert [p["n"] for p in sorted(plans, key=lambda p: p["time"])] == [1, 2] and len(done) == 1 and done[0]["time"] == 100.0
    assert [m["state"] for m in w.all_moments()] == ["flagged", "clipped"] and len(clipped) == 1
    assert w.clip_flagged(1) is not None and len(clipped) == 2


def test_chat_moments_wait_while_the_recording_is_still_catching_up(tmp_path):
    clipped = []
    state = {"behind": True, "len": 100.0}
    w = sc.LiveWatcher(tmp_path, warmup=0.0, min_score=3.0, lead=5.0, rec_duration=lambda: state["len"], log=lambda t: None, on_clip=clipped.append)
    w.behind = lambda now, rec_len: state["behind"]
    for t in range(0, 400):
        for _ in range(10 if 300 <= t < 306 else 1):
            w.add(1000.0 + t, "LOL", "v")
    assert w.step(1000.0 + 400) == [] and not clipped and w.pending           # found, but held back
    state["behind"], state["len"] = False, 500.0
    assert len(w.step(1000.0 + 401)) >= 1 and clipped                          # the recording caught up: now it is clipped


def test_live_state_says_why_a_stream_is_not_live(monkeypatch):
    import yt_dlp

    class Fake:
        info = {}
        error = None

        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            if Fake.error:
                raise yt_dlp.utils.DownloadError(Fake.error)
            return Fake.info
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Fake)
    Fake.info = {"is_live": True, "live_status": "is_live", "title": "Now"}
    assert sc.live_state("https://x") == ("live", "Now", "")
    Fake.info = {"is_live": False, "live_status": "is_upcoming", "title": "Soon"}
    assert sc.live_state("https://x")[0] == "upcoming"
    Fake.info = {"is_live": False, "live_status": "was_live", "title": "Over"}
    state, title, note = sc.live_state("https://x")
    assert state == "ended" and "ended" in note and sc.check_live("https://x") == ""
    Fake.info = {"is_live": False, "live_status": "not_live"}
    assert sc.live_state("https://x")[0] == "offline"
    Fake.error = "ERROR: [twitch:stream] gamer: The channel is not currently live"
    assert sc.live_state("https://twitch.tv/gamer") == ("offline", "", "The channel is not live right now.")
    Fake.error = "ERROR: [youtube] abc: Sign in to confirm you're not a bot"
    state, _, note = sc.live_state("https://youtube.com/watch?v=abc")
    assert state == "error" and "not a robot" in note and "YouTube login" in note and "ERROR" not in note


# ---------------------------------------------------------------- the whole past of a live stream
def test_the_past_download_asks_yt_dlp_for_live_from_start_and_the_helper_script_fails_cleanly(tmp_path):
    cmd = sc.past_command("https://www.youtube.com/watch?v=abc", tmp_path / "past", 720, {"js_runtimes": {"deno": {}}})
    opts = json.loads(cmd[3])
    assert opts["live_from_start"] and opts["nopart"] and "height<=720" in opts["format"] and opts["js_runtimes"] == {"deno": {}}
    cmd = sc.past_command("http://127.0.0.1:9/nothing", tmp_path / "past", 720, {"socket_timeout": 3, "retries": 0, "fragment_retries": 0, "extractor_retries": 0})
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "ERROR" in r.stderr


FAKE_PAST = '''
import json, sys, time
stem = sys.argv[1]
n = 40                                    # the stream already had 40 pieces when the download began
for i in range(1, 60):
    for name in (".f136.mp4", ".f140.m4a"):
        open(stem + name, "ab").write(b"x" * 1000)
        print(json.dumps({"i": i, "n": n if i < 45 else i, "f": stem + name, "b": i * 1000}), flush=True)
    time.sleep(0.05)
time.sleep(60)
'''


def test_the_past_download_reports_how_far_it_is_and_when_the_past_is_done(tmp_path):
    script = tmp_path / "fake_past.py"
    script.write_text(FAKE_PAST)
    work = tmp_path / "past"
    pd = sc.PastDownload("https://x", work, cmd=[sys.executable, str(script), str(work / "past")])
    try:
        t0 = time.time()
        seen = []
        while not pd.done() and time.time() - t0 < 30:
            seen.append(pd.fraction())
            time.sleep(0.05)
        assert pd.done() and pd.goal == 40 and pd.fraction() >= 0.97
        assert seen == sorted(seen) and any(0 < f < 1 for f in seen)               # it rose from 0 towards 1
        assert len(pd.files()) == 2 and pd.size() > 0 and pd.alive()
    finally:
        pd.discard()
    assert not pd.alive() and pd.files() == []


@needs_ffmpeg
def test_picture_and_sound_files_are_joined_into_one_playable_file(tmp_path):
    v, a = tmp_path / "past.f136.mp4", tmp_path / "past.f140.m4a"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-movflags", "frag_keyframe+empty_moov", str(v)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=4", "-c:a", "aac", "-movflags", "frag_keyframe+empty_moov", str(a)], check=True)
    out = sc.merge_past([a, v], tmp_path)                                         # the order of the two files must not matter
    kinds = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.split()
    assert out.name == "past.mp4" and sorted(kinds) == ["audio", "video"] and abs(sc.probe_duration(str(out)) - 4.0) < 0.6
    with pytest.raises(RuntimeError):
        sc.merge_past([], tmp_path)
    with pytest.raises(RuntimeError):
        sc.merge_past([tmp_path / "missing.mp4"], tmp_path)


def test_stream_checks_are_quiet_and_do_not_fail_just_because_no_format_is_available(monkeypatch):
    import yt_dlp
    seen = []

    class Fake:
        def __init__(self, opts):
            seen.append(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return {"is_live": True, "live_status": "is_live", "title": "T", "url": "https://x/y.m3u8"}
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Fake)
    assert sc.live_state("https://x")[0] == "live"
    sc.resolve_live("https://x", 720, None)
    assert all(o.get("logger") is not None for o in seen) and seen[0]["ignore_no_formats_error"] is True
    sc._QuietLog().error("ERROR: this must not be printed")                                  # accepts and drops every message


def test_a_stopped_download_from_the_start_is_explained_in_plain_words():
    twitch = ("ERROR: [twitch:vod] 2814: This video is only available for subscribers. Use --cookies, --cookies-from-browser, --username and "
              "--password, --netrc-cmd, or --netrc (twitch) to provide account credentials. See https://github.com/yt-dlp/yt-dlp/wiki/FAQ")
    msg = sc.plain_past_error(twitch)
    assert "only lets its subscribers" in msg and "live part is still being recorded" in msg and "--cookies" not in msg and "ERROR" not in msg
    assert "not a bot" in sc.plain_past_error("ERROR: [youtube] abc: Sign in to confirm you're not a bot")
    assert "members only" in sc.plain_past_error("ERROR: Join this channel to get access to members-only content")
    assert "would not give the early part" in sc.plain_past_error("ERROR: [youtube] abc: Requested format is not available")
    assert sc.plain_past_error("noise\nERROR: [youtube] abc: Something odd happened here") == "Something odd happened here"
    assert sc.plain_past_error("") == "No reason was given."


def test_a_youtube_stream_is_tried_with_other_kinds_of_client_when_the_first_is_refused():
    import yt_dlp
    tried = []

    class Y:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            clients = (self.opts.get("extractor_args") or {}).get("youtube", {}).get("player_client")
            tried.append((clients, self.opts["format"]))
            if clients != ["tv"]:
                raise yt_dlp.utils.DownloadError("ERROR: [youtube] abc: Unable to extract nsig function" if clients is None else "other client failed")
            return {"url": "https://example.test/live.m3u8", "title": "x"}
    info = sc.resolve_live("https://www.youtube.com/watch?v=abc", 720, {}, ydl_class=Y)
    assert info["url"].endswith("live.m3u8")
    assert tried[0][0] is None and ["web_safari"] in [c for c, _ in tried]                      # the normal way first, then the other kinds of client
    assert tried[-1][0] == ["tv"]
    tried.clear()

    class Never(Y):
        def extract_info(self, url, download=False):
            clients = (self.opts.get("extractor_args") or {}).get("youtube", {}).get("player_client")
            tried.append(clients)
            raise yt_dlp.utils.DownloadError("ERROR: first problem" if clients is None else "later problem")
    with pytest.raises(RuntimeError) as e:
        sc.resolve_live("https://www.youtube.com/watch?v=abc", 720, {}, ydl_class=Never)
    assert "first problem" in str(e.value) and "later problem" not in str(e.value)               # the most useful error is the first one
    tried.clear()
    with pytest.raises(RuntimeError):
        sc.resolve_live("https://www.twitch.tv/somebody", 720, {}, ydl_class=Never)
    assert set(map(str, tried)) == {"None"}                                                     # Twitch has no such clients to try


CHATTER = ["what is this movie", "who is that", "chat is he serious", "first time watching", "hi from brazil", "kai say hi", "this part is boring",
           "deadpool is goated", "anyone else hungry", "mods", "what time is it there", "i love this movie", "real", "fr", "bro ate"]
REACT = ["KEKW", "💀💀💀", "W", "LMAOOO", "OMEGALUL", "NAHHH 😭", "ICANT", "LUL LUL", "W W W", "HUH", "????", "AINTNOWAY", "LMFAO"]


def huge_chat(seconds=3600, rate=40.0, moments=((900, 1.25, 20), (2000, 1.15, 25), (3000, 1.3, 15)), react_hot=0.6, seed=4):
    """A huge stream's chat (about 40 messages a second, never steady): at a real moment it hardly gets faster, but it fills with reactions."""
    rng = np.random.default_rng(seed)
    r = rate * (1 + 0.25 * np.sin(np.arange(seconds) / 600.0)) * np.exp(rng.normal(0, 0.45, seconds // 5 + 1)).repeat(5)[:seconds]
    share = np.clip(0.12 * np.exp(rng.normal(0, 0.35, seconds // 5 + 1)).repeat(5)[:seconds], 0, 0.9)
    for t, mult, secs in moments:
        r[t + 6:t + 6 + secs] *= mult
        share[t + 6:t + 6 + secs] = react_hot
    out = []
    for s in range(seconds):
        for _ in range(rng.poisson(r[s])):
            out.append((s + float(rng.random()), REACT[rng.integers(len(REACT))] if rng.random() < share[s] else CHATTER[rng.integers(len(CHATTER))]))
    return out


@pytest.mark.parametrize("seed", [4, 5])
def test_a_huge_chat_shows_its_moments_in_what_people_type_not_in_speed(seed):
    from wantedclip.gui.streams import min_score_for
    spikes = [s for s in sc.find_spikes(huge_chat(seed=seed), 3600, min_score=min_score_for(75), causal=True) if s["time"] > 300]
    auto = sorted(round(s["time"], -2) for s in spikes if s["rating"] >= 60)           # 60 is the usual "clip it by itself" rating
    assert auto == [900, 2000, 3000]                                                    # every real moment, and nothing else, is clipped by itself


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_huge_messy_chat_with_nothing_happening_is_not_clipped_by_itself(seed):
    from wantedclip.gui.streams import min_score_for
    spikes = sc.find_spikes(huge_chat(moments=(), seed=seed), 3600, min_score=min_score_for(75), causal=True)
    assert all(s["rating"] < 60 for s in spikes if s["time"] > 300)


def test_what_counts_as_a_reaction():
    for yes in ["KEKW", "W", "w w w", "💀", "????", "LMAOOOO", "NAHHH", "OMEGALUL", "ICANT", "NO WAY", "clip it", "HE DID IT", "😭😭"]:
        assert sc.is_reaction(yes), yes
    for no in ["what is this movie", "hi from brazil", "who is that guy", "", "the next one is better"]:
        assert not sc.is_reaction(no), no
