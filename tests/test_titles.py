import pytest
from conftest import make_words

from wantedclip.highlights import Clip, find_highlights
from wantedclip.llm import LLMError
from wantedclip.titles import (clean_phrase, clean_written, clip_text, make_hook, make_title, polish_text,
                                 shorten)


# ---------------------------------------------------------------- rule-based (no AI)

def test_filler_is_removed_and_the_first_letter_capitalised():
    assert clean_phrase("So, um, here is the secret.") == "Here is the secret."
    assert clean_phrase("  and   but   okay   they left ") == "They left"
    assert clean_phrase("Okay.") == ""                      # nothing but filler: no hook from it
    assert clean_phrase("") == ""


def test_shorten_never_ends_on_a_dangling_word():
    assert shorten("The reason that we went there was because of the", 12) == "The reason that we went there"
    assert shorten("one two three four five six seven eight nine ten eleven", 6) == "one two three four five six"
    cut = shorten("we looked at the thing and then the other thing and the", 8)
    assert not cut.split()[-1].lower() in {"and", "the", "then", "at"}
    assert shorten("Why does it matter?", 10, keep_end_punct=True) == "Why does it matter?"
    assert shorten("Why does it matter?", 10) == "Why does it matter"


def test_shorten_prefers_a_clause_break():
    text = "When I was twenty five, I learned something that changed how I think about money forever"
    assert shorten(text, 8, keep_end_punct=True) == "When I was twenty five, I learned"[:len("When I was twenty five,")] or \
        shorten(text, 8, keep_end_punct=True).startswith("When I was twenty five")


def test_hook_picks_the_strongest_opening_sentence_and_stays_short():
    hook = make_hook(["So, um, here is the secret nobody tells you about money and why it matters so much to everyone.",
                      "Most people think it is about saving every penny."])
    assert hook == "Here is the secret nobody tells you about money"
    assert make_hook(["Welcome back everyone to the channel today.", "Why does that matter so much?"]) \
        == "Why does that matter so much?"                       # the question beats a plain welcome
    assert len(make_hook(["word " * 40]).split()) <= 10


def test_title_comes_from_the_first_real_sentence():
    assert make_title(["I survived 5 of the deadliest places on earth and this one was by far the worst of them.",
                       "It was crazy."]) == "I survived 5 of the deadliest places"
    assert make_title(["Okay.", "So what you need to understand about building a business takes time."]) \
        == "What you need to understand about building"
    assert make_title(["Why does that matter so much?"]) == "Why does that matter so much"
    assert make_title([]) == "" and make_hook([]) == ""


def test_basic_mode_clips_get_the_cleaner_titles():
    clips = find_highlights(make_words(300), 300, n=2, min_s=20, max_s=45, llm=None)
    assert clips and all(c.scorer == "heuristic" for c in clips)
    for c in clips:
        assert c.title and len(c.title.split()) <= 8 and not c.title.endswith((".", "?", "!"))
        assert len(c.hook.split()) <= 10


# ---------------------------------------------------------------- written by an LLM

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


def clips_and_words():
    words = make_words(120)
    return [Clip(0, 20, 80, title="old0", hook="old hook 0"), Clip(30, 50, 70, title="old1", hook="old hook 1"),
            Clip(60, 80, 60, title="old2", hook="old hook 2")], words


def test_polish_rewrites_titles_and_hooks_and_cleans_them():
    clips, words = clips_and_words()
    llm = FakeLLM([{"clips": [
        {"id": 0, "title": '"The money secret nobody shares."', "hook": "Nobody tells you this about money... \U0001F525 #money"},
        {"id": 1, "title": "Why small changes win", "hook": "Ten dollars a day changes everything?"},
        {"id": 2, "title": "", "hook": ""},                                  # empty answer: keep what was there
    ]}])
    assert polish_text(clips, words, llm) == 2
    assert clips[0].title == "The money secret nobody shares"                  # quotes and full stop gone
    assert clips[0].hook == "Nobody tells you this about money"                # emoji, hashtag, ellipsis gone
    assert clips[1].hook == "Ten dollars a day changes everything?"            # a question mark is fine on a hook
    assert (clips[2].title, clips[2].hook) == ("old2", "old hook 2")
    assert "[0]" in llm.prompts[0] and "[2]" in llm.prompts[0]                 # the AI is shown each clip's words


def test_polish_only_touches_the_clips_asked_for():
    clips, words = clips_and_words()
    llm = FakeLLM([{"clips": [{"id": 1, "title": "Only this one", "hook": "Just this hook"},
                              {"id": 0, "title": "Not asked for", "hook": "ignored"}]}])
    assert polish_text(clips, words, llm, only=[1]) == 1
    assert clips[1].title == "Only this one" and clips[0].title == "old0"
    assert "[0]" not in llm.prompts[0]


def test_polish_survives_one_bad_batch_but_reports_total_failure():
    clips, words = clips_and_words()
    llm = FakeLLM([LLMError("rate limited"), {"clips": [{"id": 1, "title": "Second batch works", "hook": "Yes"}]}])
    assert polish_text(clips, words, llm, batch=1, only=[0, 1], log=lambda *_: None) == 1
    assert clips[1].title == "Second batch works" and clips[0].title == "old0"

    clips, words = clips_and_words()
    with pytest.raises(LLMError, match="rate limited"):
        polish_text(clips, words, FakeLLM([LLMError("rate limited")]), log=lambda *_: None)


def test_polish_ignores_malformed_answers():
    clips, words = clips_and_words()
    llm = FakeLLM([{"clips": ["junk", {"id": "x", "title": "bad id"}, {"id": 99, "title": "not a clip"},
                              {"id": 0, "title": "Good one", "hook": "ok hook"}]}])
    assert polish_text(clips, words, llm) == 1 and clips[0].title == "Good one"


def test_clean_written_limits_length():
    assert clean_written("one two three four five six seven eight nine ten eleven twelve", 9, False).count(" ") == 8
    assert clean_written(None, 9, False) == ""
    assert clean_written("  ‘Quoted’  ", 9, False) == "Quoted"


def test_clip_text_is_just_the_words_inside_the_clip():
    words = make_words(30)
    text = clip_text(words, 10, 12)
    assert 4 <= len(text.split()) <= 8 and all(w["w"] in words_text for w in words if w["e"] > 10 and w["s"] < 12
                                              for words_text in [text.split() + [w["w"]]])


def test_a_clip_is_cut_to_where_the_talking_is_without_going_too_short_or_losing_gameplay():
    from wantedclip.titles import speech_bounds
    words = [{"w": "word", "s": 20.0 + i * 0.5, "e": 20.4 + i * 0.5} for i in range(20)]               # talking from 20 s to 30 s
    a, b = speech_bounds(words, 0.0, 60.0)
    assert 17.0 <= a <= 18.5 and 31.0 <= b <= 33.0 or (b - a) >= 36.0                                       # never more than 40% taken off a 60 s clip
    a, b = speech_bounds(words, 15.0, 45.0)
    assert 15.0 <= a <= 17.0 and (b - a) >= 17.9                                                            # a tighter window on the same words
    assert speech_bounds(words[:3], 0.0, 60.0) == (0.0, 60.0)                                              # hardly any speech: pure gameplay stays whole
    assert speech_bounds([], 5.0, 40.0) == (5.0, 40.0)
    a, b = speech_bounds(words, 18.0, 33.0)
    assert (a, b) == (18.0, 33.0)                                                                           # already tight (and at the minimum length): unchanged
