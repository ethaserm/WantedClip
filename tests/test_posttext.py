import pytest
from conftest import make_words

from freeopusclip.highlights import Clip
from freeopusclip.llm import LLMError
from freeopusclip.posttext import (PLATFORMS, clean_description, clean_hashtags, keywords, rule_based_post,
                                   write_post_text)

TEXT = ("Here is the secret nobody tells you about money. Most people think saving every penny is the answer. "
        "But money only grows when it compounds, and compounding takes years. Start investing early.")


def test_keywords_are_the_repeated_meaningful_words():
    kw = keywords(TEXT, 4)
    assert kw[0] == "money" and "the" not in kw and "here" not in kw and len(kw) == 4
    assert keywords("", 5) == [] and keywords("it is a to of", 5) == []


def test_hashtags_are_cleaned_deduplicated_and_limited():
    assert clean_hashtags(["#Money", "money", "#invest ing", "#123", "x", "#ok!", "#Fine_Tag"], 5) == \
        ["#money", "#investing", "#ok", "#finetag"]
    assert clean_hashtags("#One, #two #three", 2) == ["#one", "#two"]
    assert clean_hashtags(None, 5) == [] and clean_hashtags(["#a" * 40], 5) == []


def test_descriptions_lose_emoji_and_hashtags_and_stay_short():
    out = clean_description("Great clip \U0001F525 about money #fyp #money\n\n\n\nwatch  this", 40)
    assert "\U0001F525" not in out and "#" not in out and "\n\n\n" not in out and len(out) <= 40


@pytest.mark.parametrize("platform", list(PLATFORMS))
def test_rule_based_post_works_without_any_ai(platform):
    post = rule_based_post("The money secret nobody tells you", "Nobody tells you this about money", TEXT, platform)
    lead = "The money secret nobody tells you" if platform == "shorts" else "Nobody tells you this about money"
    assert post["description"].startswith(lead)
    assert (PLATFORMS[platform]["cta"] in post["description"]) or (platform == "shorts" and "Subscribe for more" in post["description"])
    assert 1 <= len(post["hashtags"]) <= PLATFORMS[platform]["tags"] and all(t.startswith("#") for t in post["hashtags"])
    assert ("#shorts" in post["hashtags"]) == (platform == "shorts")


def test_rule_based_post_copes_with_nothing_to_work_with():
    post = rule_based_post("", "", "", "tiktok")
    assert isinstance(post["description"], str) and post["hashtags"] == []
    only_title = rule_based_post("A great title", "", "um", "instagram")
    assert only_title["description"].startswith("A great title")


class FakeLLM:
    name = "fake"

    def __init__(self, replies):
        self.replies, self.prompts = list(replies), []

    def complete_json(self, system, user):
        self.prompts.append(user)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def clips():
    return [Clip(0, 20, 80), Clip(30, 50, 70), Clip(60, 80, 60)], make_words(120)


def test_ai_post_text_is_cleaned_and_matched_to_the_right_clip():
    cs, words = clips()
    llm = FakeLLM([{"clips": [
        {"id": 0, "description": "A bold claim about money \U0001F4B0 #fyp", "hashtags": ["#Money", "#investing", "bad tag!", "#Money"]},
        {"id": 2, "description": "Why compounding beats saving pennies.", "hashtags": "#compound, #wealth"},
        {"id": 1, "description": "short", "hashtags": ["#x"]},                    # too short to use
        {"id": 9, "description": "not a clip at all, ignore me", "hashtags": []},
    ]}])
    out = write_post_text(cs, words, llm, "instagram")
    assert set(out) == {0, 2}
    assert out[0]["description"] == "A bold claim about money" and out[0]["hashtags"] == ["#money", "#investing", "#badtag"]
    assert out[2]["hashtags"] == ["#compound", "#wealth"]
    assert "Instagram Reels" in llm.prompts[0] and "exactly 8" in llm.prompts[0] and "[0]" in llm.prompts[0]


def test_ai_post_text_only_asks_for_the_clips_requested_and_reports_total_failure():
    cs, words = clips()
    llm = FakeLLM([{"clips": [{"id": 1, "description": "A fine description here.", "hashtags": ["#a1"]}]}])
    assert set(write_post_text(cs, words, llm, only=[1])) == {1} and "[0]" not in llm.prompts[0]
    with pytest.raises(LLMError, match="rate limited"):
        write_post_text(cs, words, FakeLLM([LLMError("rate limited")]), log=lambda *_: None)
    out = write_post_text(cs, words, FakeLLM([LLMError("x"), {"clips": [{"id": 1, "description": "Second batch fine.", "hashtags": []}]}]),
                          batch=1, only=[0, 1], log=lambda *_: None)
    assert set(out) == {1}


# ---------------------------------------------------------------- the YouTube Shorts pack: title, description, hashtags, tags

def test_youtube_tags_are_clean_unique_and_under_the_500_character_limit():
    from freeopusclip.posttext import clean_tags, clean_title
    assert clean_tags("GTA 6, #gta vi, gta 6, , a, Rockstar  Games") == ["gta 6", "gta vi", "rockstar games"]
    many = clean_tags([f"keyword number {i} here" for i in range(200)], limit=100)
    assert len(many) > 15 and sum(len(t) + 1 for t in many) <= 480
    assert clean_tags(["x" * 41]) == [] and clean_tags(None) == []
    assert clean_title('  "Cops unite \U0001F525 #gta6"  ') == "Cops unite" and len(clean_title("word " * 60)) <= 100


def test_the_shorts_post_has_a_title_hashtags_and_many_tags_even_without_ai():
    post = rule_based_post("Cops unite guns arrive", "Cops unite", TEXT, "shorts", "GTA VI Trailer 2")
    assert post["title"] == "GTA VI Trailer 2: Cops unite guns arrive" and len(post["hashtags"]) <= 5 and "#shorts" in post["hashtags"]
    assert "gta vi trailer 2" in post["tags"] and "gta vi" in post["tags"] and "youtube shorts" in post["tags"] and post["tags"][0] == "shorts" and 8 <= len(post["tags"]) <= 12
    assert "title" not in rule_based_post("t", "h", TEXT, "tiktok") and "tags" not in rule_based_post("t", "h", TEXT, "instagram")


def test_the_ai_is_asked_for_a_title_and_tags_and_given_the_video_name():
    sent = []

    class LLM:
        def complete_json(self, system, user):
            sent.append(user)
            return {"clips": [{"id": 0, "title": "Lucia and Jason on the run", "description": "Lucia and Jason run from the law. It is the start of the story. Subscribe for more.",
                               "hashtags": ["#GTA6", "#trailer"], "tags": ["GTA 6", "gta vi trailer", "#lucia", "rockstar games"]}]}
    clips = [Clip(0.0, 20.0, 50.0, title="t")]
    got = write_post_text(clips, make_words(30), LLM(), platform="shorts", context="GTA VI Trailer 2")
    assert "The whole video is called: GTA VI Trailer 2" in sent[0] and '"title"' in sent[0] and '"tags"' in sent[0]
    assert got[0]["title"] == "Lucia and Jason on the run" and got[0]["tags"][:5] == ["shorts", "gta 6", "gta vi trailer", "lucia", "rockstar games"]
    assert got[0]["hashtags"] == ["#gta6", "#trailer"]
    tik = write_post_text(clips, make_words(30), LLM(), platform="tiktok")
    assert "title" not in tik[0] and "tags" not in tik[0]


def test_a_renamed_clip_beats_an_old_generated_title_but_not_one_you_typed():
    from freeopusclip import notes
    gen = {"title": "Generated title", "for_title": "Old clip name", "description": "d", "hashtags": ["#a"]}
    renamed = {"title": "New clip name", "start": 0, "end": 5, "post": gen}
    assert "TITLE: New clip name" in notes.entry_for(renamed, "x.mp4")[1]                     # the clip was renamed since: its name wins
    same = {"title": "Old clip name", "start": 0, "end": 5, "post": gen}
    assert "TITLE: Generated title" in notes.entry_for(same, "x.mp4")[1]
    typed = {"title": "New clip name", "start": 0, "end": 5, "post": {**gen, "title_locked": True}}
    assert "TITLE: Generated title" in notes.entry_for(typed, "x.mp4")[1]


def test_the_notes_file_carries_the_shorts_title_and_tags(tmp_path):
    from freeopusclip import notes
    clip = {"title": "old clip title", "hook": "h", "start": 5, "end": 40,
            "post": {"title": "Lucia and Jason on the run", "description": "Line one.\nLine two.", "hashtags": ["#gta6", "#shorts"],
                     "tags": ["gta 6", "gta vi trailer", "rockstar games"], "platform": "shorts"}}
    _, text = notes.entry_for(clip, "01_trailer.mp4", "GTA VI Trailer 2")
    assert "TITLE: Lucia and Jason on the run" in text and "TAGS: gta 6, gta vi trailer, rockstar games" in text and "HASHTAGS: #gta6 #shorts" in text
    plain = {"title": "just the clip title", "start": 0, "end": 10, "post": {"description": "d", "hashtags": ["#a", "#b"]}}
    assert "TAGS: a, b" in notes.entry_for(plain, "x.mp4")[1] and "TITLE: just the clip title" in notes.entry_for(plain, "x.mp4")[1]


def test_the_no_ai_shorts_description_is_about_the_video_and_never_quotes_dialogue():
    text = "Do you see her? No Lucia. Get the money. We have to go now."
    post = rule_based_post("Cops unite guns arrive", "Do you see her?", text, "shorts", "Grand Theft Auto VI Trailer 2 | Rockstar Games [4K]", "gta 6, gta vi")
    d = post["description"]
    assert post["title"] == "GTA VI Trailer 2: Cops unite guns arrive" and d.startswith(post["title"])
    assert "This clip is from GTA VI Trailer 2. The full video is on the channel." in d
    assert "GTA 6" in d and "subscribe" in d.lower() or "follow the channel" in d.lower()
    assert "Do you see her" not in d and "Lucia" not in d                       # the spoken lines are not the description
    assert "gta vi trailer 2" in post["tags"] and post["tags"][0] == "shorts"


# ---------------------------------------------------------------- the AI every time

from freeopusclip.posttext import write_post_text_with_fallbacks  # noqa: E402


def test_a_clip_with_no_speech_is_still_sent_to_the_ai_with_its_title_and_the_video_name():
    sent = []

    class LLM:
        def complete_json(self, system, user):
            sent.append(user)
            return {"clips": [{"id": 0, "title": "GTA VI Trailer 1: Team returns united", "description": "A clip from GTA VI Trailer 1 where the team returns. Subscribe for more.",
                               "hashtags": ["#gta6"], "tags": ["gta 6 trailer 1"]}]}
    clips = [Clip(10.0, 30.0, 50.0, title="Team returns united")]
    got = write_post_text_with_fallbacks(clips, [], lambda model: LLM(), platform="shorts", context="Grand Theft Auto VI Trailer 1")
    assert got[0]["description"].startswith("A clip from GTA VI Trailer 1")
    assert "clip title: Team returns united" in sent[0] and "little or no speech" in sent[0] and "Grand Theft Auto VI Trailer 1" in sent[0]


def test_a_failing_model_is_replaced_by_the_next_one_and_only_the_missing_clips_are_retried():
    calls = []

    def make(model):
        class LLM:
            def complete_json(self, system, user):
                calls.append((model, user))
                if model is None:
                    raise LLMError("rate limited")
                if model == "openai/gpt-oss-20b":                   # writes only clip 0
                    return {"clips": [{"id": 0, "title": "t0", "description": "Description for clip zero here.", "hashtags": [], "tags": []}]}
                return {"clips": [{"id": 1, "title": "t1", "description": "Description for clip one here.", "hashtags": [], "tags": []}]}
        return LLM()
    clips = [Clip(0.0, 20.0, 50.0, title="a"), Clip(30.0, 50.0, 50.0, title="b")]
    got = write_post_text_with_fallbacks(clips, [], make, platform="shorts", log=lambda *_: None)
    assert set(got) == {0, 1} and [m for m, _ in calls] == [None, "openai/gpt-oss-20b", "qwen/qwen3-32b"]
    assert "[0]" not in calls[2][1] and "[1]" in calls[2][1]            # the last model was asked only about the clip still missing
    with pytest.raises(LLMError):
        write_post_text_with_fallbacks(clips, [], lambda model: type("L", (), {"complete_json": lambda s, a, b: (_ for _ in ()).throw(LLMError("down"))})(),
                                       platform="shorts", log=lambda *_: None)
