"""The stream clipper: spikes in chat speed -> ranked moments -> clips that start just before each spike."""
import json
import shutil
import subprocess

import numpy as np
import pytest

from freeopusclip import streamclip as sc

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
