"""The AI helper of the video editor: what the AI is told, which of its operations get through, and the route."""
import re
from pathlib import Path

import pytest
from test_gui import api, video  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import editchat, editdoc
from wantedclip.llm import LLMError

STATE = {"duration": 20, "playhead": 4.5, "format": "vertical", "res": "1080", "fit": "blur",
         "clips": [{"name": "Intro", "start": 0, "length": 8, "speed": 1, "volume": 1, "filter": "none", "transition": "none"}, {"name": "Chase", "start": 8, "length": 12, "speed": 2, "filter": "bw", "transition": "fade"}],
         "overlays": [{"index": 0, "kind": "text", "text": "HELLO", "start": 1, "end": 4}, {"index": 1, "kind": "image", "start": 2, "end": 5}],
         "sounds": [{"index": 0, "kind": "music", "name": "Chill", "start": 0, "length": 20, "volume": 0.5}],
         "songs": [{"id": "p-chill", "name": "Chill", "seconds": 38.4}, {"id": "s123", "name": "My beat", "seconds": 90}],
         "captions": {"on": True, "style": "pop", "lines": 12, "first": "hello everyone"}}


class FakeLLM:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def complete_json(self, system, user, retries=1):
        self.asked.append((system, user))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def ops_of(raw, **kw):
    return editchat.clean_ops(raw, editchat.clean_state(STATE), **kw)


# ---------------------------------------------------------------- what the AI is told

def test_the_edit_is_described_to_the_ai_in_small_plain_numbers():
    st = editchat.clean_state({**STATE, "clips": STATE["clips"] * 40, "overlays": [{"index": 0, "kind": "text", "text": "x" * 500, "start": -3, "end": "no"}], "evil": "x",
                               "songs": [{"id": "../../etc", "name": "<b>Song</b>"}, "junk"], "format": "round", "captions": {"on": 1, "style": "neon", "lines": 5}})
    assert len(st["clips"]) == editchat.MAX_LIST and st["clips"][0] == {"n": 1, "name": "Intro", "start": 0.0, "length": 8.0, "speed": 1.0, "volume": 1.0, "filter": "none", "transition": "none"}
    assert st["clips"][1]["speed"] == 2.0 and st["clips"][1]["filter"] == "bw" and st["format"] == "vertical" and "evil" not in st
    assert len(st["overlays"][0]["text"]) == 60 and st["overlays"][0]["start"] == 0.0 and st["overlays"][0]["end"] == 0.0
    assert st["songs"] == [{"id": "etc", "name": "bSong/b", "seconds": None}] and st["captions"] == {"on": True, "style": "pop", "lines": 5, "first": ""}
    assert editchat.clean_state(None)["clips"] == [] and editchat.clean_state("x")["captions"] is None


# ---------------------------------------------------------------- which operations get through

def test_every_kind_of_operation_is_checked_and_a_wrong_one_is_dropped():
    good = [{"op": "cut", "from": 0, "to": 3}, {"op": "cut", "from": 12, "to": "end"}, {"op": "split", "at": 5}, {"op": "delete_clip", "at": 9.5}, {"op": "move_clip", "at": 9, "position": 1},
            {"op": "set_clip", "at": 3, "speed": 9, "filter": "bw", "transition": "slide", "transition_length": 5, "bright": 3}, {"op": "set_clip", "all": True, "volume": 0},
            {"op": "set_video", "format": "wide", "res": "720", "fit": "fill"},
            {"op": "add_text", "text": " WOW {\\an1}<b> ", "start": 2, "length": 3, "x": 150, "y": 20, "size": 99, "color": "#ff0000", "outline": "", "bg": "yellow", "font": "Impact", "anim": "pop", "bold": True},
            {"op": "add_sticker", "emoji": "🔥", "start": 1, "size": 500, "x": 30}, {"op": "add_sticker", "badge": "live"},
            {"op": "set_overlay", "index": 0, "text": "NEW WORDS", "color": "#00ff00", "length": 2}, {"op": "set_overlay", "index": 1, "x": 10, "text": "ignored for a sticker"},
            {"op": "remove_overlay", "index": 1}, {"op": "clear_overlays", "what": "stickers"},
            {"op": "add_music", "song": "p-chill", "volume": 0.3, "fade_out": 99, "duck": True}, {"op": "add_sfx", "name": "airhorn", "at": 4, "volume": 5}, {"op": "add_sfx", "name": "mine.wav", "at": 1},
            {"op": "set_sound", "index": 0, "volume": 0.2, "duck": True}, {"op": "remove_sound", "index": 0},
            {"op": "make_captions"}, {"op": "make_captions", "english": False}, {"op": "set_captions", "on": False, "style": "green", "design": {"font": "Impact", "caption_scale": 900, "evil": 1}}, {"op": "clear_captions"}]
    got = ops_of(good, sfx_custom=("mine.wav",))
    assert len(got) == len(good)
    by = lambda name: [o for o in got if o["op"] == name]
    assert [(o["from"], o["to"]) for o in by("cut")] == [(12.0, "end"), (0.0, 3.0)]                    # cuts come first, from the latest time to the earliest
    assert got[0]["op"] == "cut" and got[1]["op"] == "cut"
    sc = by("set_clip")
    assert sc[0] == {"op": "set_clip", "at": 3.0, "speed": 4.0, "bright": 0.5, "transition_length": 2.0, "filter": "bw", "transition": "slide"} and sc[1] == {"op": "set_clip", "all": True, "volume": 0.0}
    assert by("set_video")[0] == {"op": "set_video", "format": "wide", "res": "720", "fit": "fill"}
    t = by("add_text")[0]
    assert t["text"] == "WOW an1b" and t["x"] == 100.0 and t["size"] == 99.0 and t["color"] == "#FF0000" and t["outline"] == "" and "bg" not in t and t["font"] == "Impact" and t["anim"] == "pop"
    assert by("add_sticker")[0]["size"] == 100.0 and by("add_sticker")[1] == {"op": "add_sticker", "badge": "live"}
    assert by("set_overlay")[0] == {"op": "set_overlay", "index": 0, "text": "NEW WORDS", "color": "#00FF00", "length": 2.0} and "text" not in by("set_overlay")[1]
    assert by("add_music")[0] == {"op": "add_music", "song": "p-chill", "volume": 0.3, "fade_out": 10.0, "duck": True} and by("add_sfx")[0]["volume"] == 2.0 and by("add_sfx")[1]["name"] == "mine.wav"
    assert by("make_captions")[0]["english"] is True and by("make_captions")[1]["english"] is False
    assert by("set_captions")[0] == {"op": "set_captions", "on": False, "style": "green", "design": {"font": "Impact", "caption_scale": 200}}
    bad = [{"op": "rm -rf"}, {"op": "cut", "from": 5, "to": 5}, {"op": "cut", "from": "x", "to": 3}, {"op": "split"}, {"op": "move_clip", "at": 1, "position": 0}, {"op": "set_clip", "at": 3}, {"op": "set_clip", "at": 3, "filter": "neon"},
           {"op": "set_video", "format": "round"}, {"op": "add_text", "text": "  "}, {"op": "add_sticker", "emoji": "🍕"}, {"op": "set_overlay", "index": 9, "x": 1}, {"op": "set_overlay", "index": 0},
           {"op": "remove_overlay", "index": -1}, {"op": "remove_overlay", "index": True}, {"op": "clear_overlays", "what": "everything"}, {"op": "add_music", "song": "nope"}, {"op": "add_sfx", "name": "nope", "at": 1},
           {"op": "add_sfx", "name": "pop"}, {"op": "set_sound", "index": 4, "volume": 1}, {"op": "set_captions", "style": "neon"}, "junk", None, 5, {"x": 1}]
    assert ops_of(bad) == []
    assert len(ops_of([{"op": "split", "at": 1}] * 100)) == editchat.MAX_OPS and ops_of(None) == [] and ops_of("x") == []


# ---------------------------------------------------------------- asking

def test_the_ai_is_told_the_edit_and_the_conversation_and_only_real_operations_come_back():
    llm = FakeLLM({"reply": "Cut the first 3 seconds and added a title.", "ops": [{"op": "cut", "from": 0, "to": 3}, {"op": "add_text", "text": "GTA 6"}, {"op": "format_disk"}]})
    out = editchat.ask(llm, "  cut the first 3 seconds\n and add a title GTA 6 ", STATE, [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}, {"role": "x", "text": "no"}])
    assert out["reply"] == "Cut the first 3 seconds and added a title." and [o["op"] for o in out["ops"]] == ["cut", "add_text"]
    system, user = llm.asked[0]
    assert "p-chill" in system and "My beat" in system and "airhorn" in system and "🔥" in system and "data" in system and "ONE JSON object" in system
    assert '"duration":20.0' in user and '"name":"Chase"' in user and "user: hi" in user and user.endswith("cut the first 3 seconds and add a title GTA 6")
    assert editchat.ask(FakeLLM({"ops": [{"op": "split", "at": 1}]}), "split", STATE)["reply"] == "Done."
    assert editchat.ask(FakeLLM({"reply": "I can't upload for you.", "ops": []}), "upload it", STATE) == {"reply": "I can't upload for you.", "ops": []}
    assert editchat.ask(FakeLLM(["not", "an", "object"]), "hmm", STATE) == {"reply": "I did not understand that. Try saying it another way.", "ops": []}
    with pytest.raises(LLMError):
        editchat.ask(FakeLLM(LLMError("down")), "x", STATE)


def test_the_route(api):
    eid = api.call("POST", "/api/videoeditor", {})[1]["doc"]["id"]
    llm = FakeLLM({"reply": "Black and white now.", "ops": [{"op": "set_clip", "all": True, "filter": "bw"}, {"op": "bogus"}]})
    api.app.writing_llm = lambda: llm
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}/ask", {"message": "make it black and white", "state": STATE, "history": []})
    assert code == 200 and body == {"reply": "Black and white now.", "ops": [{"op": "set_clip", "all": True, "filter": "bw"}]}
    assert api.call("POST", f"/api/videoeditor/{eid}/ask", {"message": "  "})[0] == 400
    assert api.call("POST", "/api/videoeditor/00000000/ask", {"message": "x"})[0] == 404
    assert api.call("POST", f"/api/videoeditor/{eid}/ask", {"message": "x"}, token=False)[0] in (401, 403)

    def no_ai():
        raise LLMError("No AI is set up yet. Add your Groq key in Settings (top right), then try again.")
    api.app.writing_llm = no_ai
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}/ask", {"message": "cut it"})
    assert code == 400 and "Groq key" in body["error"]
    api.app.writing_llm = lambda: FakeLLM(LLMError("HTTP 429 rate limit"))
    code, body, _ = api.call("POST", f"/api/videoeditor/{eid}/ask", {"message": "cut it"})
    assert code == 502 and "429" in body["error"]


# ---------------------------------------------------------------- the screen and the server agree

def test_the_screen_knows_every_operation_and_the_same_stickers():
    js = (Path(__file__).resolve().parent.parent / "wantedclip" / "gui" / "static" / "videoeditor.js").read_text(encoding="utf-8")
    emoji = tuple(re.findall(r"'([^']+)'", re.search(r"const EMOJI = \[(.*?)\];", js).group(1)))
    badges = tuple(re.findall(r"\['(\w+)', '", re.search(r"const BADGES = \[(.*?)\];\n", js, re.S).group(1)))
    assert emoji == editchat.EMOJI and badges == editchat.BADGES
    for op in editchat.OPS:
        assert re.search(rf"\b{op}\s*[:(]|case '{op}'|'{op}'", js), op                          # the screen has code for it
    assert "/ask`" in js and "applyOps" in js
