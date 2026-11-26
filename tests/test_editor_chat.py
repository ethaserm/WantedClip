"""Talk to the Editor: a sentence becomes a short list of checked setting changes."""
import pytest
from test_gui import api  # noqa: F401  (the app fixtures live in test_gui.py)

from wantedclip import editorchat
from wantedclip.llm import LLMError


class FakeLLM:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def complete_json(self, system, user, retries=1):
        self.asked.append((system, user))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_only_real_settings_in_range_get_through():
    got = editorchat.clean_changes({
        "reframe": "facecam_up", "format": "huge", "backdrop": "blur", "caption_style": "green", "title_mode": "none", "evil": "x",
        "watermark_text": "  @Wanted<Level>  ", "watermark_pos": "40,55",
        "design": {"highlight": "#ffd400", "text": "yellow", "font": "Impact", "size": "xlarge", "words": 9, "caption_scale": 500, "upper": False, "bogus": 1, "outline": None},
        "layout": {"game_zoom": 400, "face_x": -20, "top": 14, "nope": 5, "gap": "wide", "game_y": None},
    })
    assert got["reframe"] == "facecam_up" and "format" not in got and got["backdrop"] == "blur" and got["caption_style"] == "green" and got["title_mode"] == "none"
    assert got["watermark_text"] == "@WantedLevel" and got["watermark_pos"] == "40,55" and "evil" not in got
    assert got["design"] == {"highlight": "#FFD400", "font": "Impact", "size": "xlarge", "caption_scale": 200, "upper": False, "outline": None}      # a colour name, 9 words and "bogus" are dropped; null = back to normal
    assert got["layout"] == {"game_zoom": 250, "face_x": -20, "top": None, "game_y": None}                                                          # clamped; the normal value means "back to normal"
    assert editorchat.clean_changes(None) == {} and editorchat.clean_changes("x") == {} and editorchat.clean_changes({"design": "x", "layout": []}) == {}


def test_the_ai_is_told_what_the_editor_looks_like_and_what_was_said():
    llm = FakeLLM({"reply": "Captions are yellow now.", "changes": {"design": {"highlight": "#FFD400"}}})
    state = {"reframe": "player", "caption_style": "minimal", "design": {"words": 2, "bad": 1}, "layout": {"crop_zoom": 150, "x": 1}, "mark_text": "@me", "mark_pos": "12,30", "format": "nope"}
    out = editorchat.ask(llm, "  make the captions\n yellow ", state, [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}, {"role": "x", "text": "no"}, "junk"])
    assert out == {"reply": "Captions are yellow now.", "changes": {"design": {"highlight": "#FFD400"}}}
    system, user = llm.asked[0]
    assert "game_zoom" in system and "facecam_up" in system and "JSON" in system
    assert '"reframe":"player"' in user and '"crop_zoom":150' in user and '"words":2' in user and '"watermark_text":"@me"' in user and '"format":"vertical"' in user
    assert '"bad"' not in user and "user: hi" in user and "assistant: hello" in user and "no" not in user.split("The user now says:")[0].split("The conversation so far:")[1]
    assert user.endswith("make the captions yellow")


def test_a_reply_is_always_there_and_nonsense_from_the_ai_changes_nothing():
    assert editorchat.ask(FakeLLM({"changes": {"caption_style": "none"}}), "no captions", {})["reply"] == "Done."
    assert editorchat.ask(FakeLLM({"reply": "I can't cut the clip yet.", "changes": {}}), "cut the middle", {}) == {"reply": "I can't cut the clip yet.", "changes": {}}
    assert editorchat.ask(FakeLLM(["not", "an", "object"]), "hmm", {}) == {"reply": "I did not understand that. Try saying it another way.", "changes": {}}
    assert editorchat.ask(FakeLLM({"reply": "x" * 1000, "changes": {"reframe": "rm -rf"}}), "x", {})["changes"] == {}
    with pytest.raises(LLMError):
        editorchat.ask(FakeLLM(LLMError("down")), "x", {})
    assert len(editorchat.clean_message("a" * 5000)) == editorchat.MAX_MESSAGE and len(editorchat.clean_history([{"role": "user", "text": "a"}] * 30)) == editorchat.MAX_HISTORY


def test_the_editor_route(api):
    llm = FakeLLM({"reply": "Face on top now.", "changes": {"reframe": "facecam_up", "layout": {"game_share": 55}}})
    api.app.writing_llm = lambda: llm
    code, body, _ = api.call("POST", "/api/editor/ask", {"message": "put the face on top", "state": {"reframe": "facecam"}, "history": []})
    assert code == 200 and body == {"reply": "Face on top now.", "changes": {"reframe": "facecam_up", "layout": {"game_share": 55}}}
    assert api.call("POST", "/api/editor/ask", {"message": "   "})[0] == 400                      # nothing typed
    assert api.call("POST", "/api/editor/ask", {"message": "x"}, token=False)[0] in (401, 403)      # like every other route, it needs the app's own token

    def no_ai():
        raise LLMError("No AI is set up yet. Add your Groq key in Settings (top right), then try again.")
    api.app.writing_llm = no_ai
    code, body, _ = api.call("POST", "/api/editor/ask", {"message": "make it red"})
    assert code == 400 and "Groq key" in body["error"]
    api.app.writing_llm = lambda: FakeLLM(LLMError("HTTP 429 rate limit"))
    code, body, _ = api.call("POST", "/api/editor/ask", {"message": "make it red"})
    assert code == 502 and "429" in body["error"]
