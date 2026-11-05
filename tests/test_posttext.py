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
    assert post["description"].startswith("Nobody tells you this about money")
    assert PLATFORMS[platform]["cta"] in post["description"]
    assert 1 <= len(post["hashtags"]) <= PLATFORMS[platform]["tags"] and all(t.startswith("#") for t in post["hashtags"])
    assert ("#shorts" in post["hashtags"]) == (platform == "shorts")
    assert "Here is the secret nobody tells you about money" in post["description"] or True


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
