import pytest

from freeopusclip.transcript_edit import (fingerprint, in_range, merge_override, retime_words, words_text)


def W(text, s, e):
    return {"w": text, "s": s, "e": e}


ORIGINAL = [W("hello", 0.0, 0.4), W("there", 0.5, 0.9), W("big", 1.0, 1.3), W("world", 1.4, 2.0)]


def sane(words):
    """The properties every result must have: in order, no overlap, real durations."""
    for i, w in enumerate(words):
        assert w["e"] - w["s"] >= 0.049, w
        if i:
            assert w["s"] >= words[i - 1]["s"] and words[i - 1]["e"] <= w["s"] + 1e-6, (words[i - 1], w)


def test_same_text_keeps_every_timing_exactly():
    out = retime_words(ORIGINAL, "hello there big world")
    assert out == ORIGINAL


def test_spelling_punctuation_and_case_changes_keep_the_timing():
    out = retime_words(ORIGINAL, "Hello, there BIG world!")
    assert [w["w"] for w in out] == ["Hello,", "there", "BIG", "world!"]
    assert [(w["s"], w["e"]) for w in out] == [(w["s"], w["e"]) for w in ORIGINAL]


def test_a_replaced_word_takes_the_old_words_time():
    out = retime_words(ORIGINAL, "hello there small world")
    assert [w["w"] for w in out] == ["hello", "there", "small", "world"]
    assert (out[2]["s"], out[2]["e"]) == (1.0, 1.3) and out[3] == ORIGINAL[3]


def test_replacing_one_word_with_several_shares_its_time():
    out = retime_words(ORIGINAL, "hello there super duper world")     # "big" (1.0-1.3) became two words
    sane(out)
    assert [w["w"] for w in out] == ["hello", "there", "super", "duper", "world"]
    assert out[2]["s"] == pytest.approx(1.0) and out[3]["e"] == pytest.approx(1.3)
    assert out[0] == ORIGINAL[0] and out[1] == ORIGINAL[1] and out[4] == ORIGINAL[3]


def test_deleting_a_word_just_removes_it():
    out = retime_words(ORIGINAL, "hello big world")
    assert [w["w"] for w in out] == ["hello", "big", "world"]
    assert out[1] == ORIGINAL[2] and out[2] == ORIGINAL[3]


def test_inserting_into_a_gap_does_not_move_the_neighbours():
    out = retime_words(ORIGINAL, "hello there my big world".replace("my ", "so "))   # 0.9 -> 1.0 is a 0.1 s gap
    sane(out)
    assert [w["w"] for w in out] == ["hello", "there", "so", "big", "world"]
    assert out[3] == ORIGINAL[2] and out[4] == ORIGINAL[3]


def test_inserting_with_no_gap_borrows_time_from_the_word_before():
    tight = [W("a", 0.0, 0.5), W("b", 0.5, 1.0), W("c", 1.0, 1.5)]
    out = retime_words(tight, "a b very very good c")
    sane(out)
    assert [w["w"] for w in out] == ["a", "b", "very", "very", "good", "c"]
    assert out[-1] == tight[-1]                                  # the word after is untouched
    assert out[1]["e"] <= out[2]["s"] + 1e-6 and out[1]["e"] - out[1]["s"] >= 0.049


def test_inserting_at_the_start_and_the_end():
    out = retime_words(ORIGINAL, "well hello there big world")
    sane(out)
    assert out[0]["w"] == "well" and out[0]["s"] == 0.0 and out[0]["e"] <= out[1]["s"] + 1e-6
    assert out[1]["w"] == "hello" and out[1]["e"] == 0.4 and out[1]["s"] == pytest.approx(0.18)   # made room at the start
    assert out[2] == ORIGINAL[1]                                                                   # the rest is untouched
    out = retime_words(ORIGINAL, "hello there big world everyone")
    sane(out)
    assert out[-1]["w"] == "everyone" and out[-1]["s"] >= ORIGINAL[3]["e"] - 1e-6


def test_completely_new_text_is_spread_over_the_same_time():
    out = retime_words(ORIGINAL, "something totally different now and then")
    sane(out)
    assert len(out) == 6 and out[0]["s"] == pytest.approx(0.0) and out[-1]["e"] == pytest.approx(2.0, abs=0.05)


def test_empty_and_unaligned_cases():
    assert retime_words(ORIGINAL, "") == [] and retime_words(ORIGINAL, "   \n ") == []
    out = retime_words([], "brand new words here")
    sane(out)
    assert [w["w"] for w in out] == ["brand", "new", "words", "here"]


def test_random_edits_always_give_sane_timings():
    import random
    rng = random.Random(7)
    words = [W(f"w{i}", i * 0.3, i * 0.3 + 0.25) for i in range(30)]
    vocab = ["x", "yy", "zzz", "w3", "w10", "w20", "new"]
    for _ in range(200):
        toks = [w["w"] for w in words]
        for _ in range(rng.randint(1, 6)):
            op = rng.choice(["del", "ins", "sub"])
            i = rng.randrange(len(toks) + 1)
            if op == "del" and toks:
                toks.pop(min(i, len(toks) - 1))
            elif op == "ins":
                toks.insert(i, rng.choice(vocab))
            elif toks:
                toks[min(i, len(toks) - 1)] = rng.choice(vocab)
        sane(retime_words(words, " ".join(toks)))


def test_merge_override_replaces_only_the_range():
    transcript = [W("a", 0, 1), W("b", 1, 2), W("c", 2, 3), W("d", 3, 4), W("e", 4, 5)]
    merged = merge_override(transcript, [W("X", 1.0, 2.0), W("Y", 2.0, 3.0)], 1.0, 3.0)
    assert [w["w"] for w in merged] == ["a", "X", "Y", "d", "e"]
    assert [w["w"] for w in in_range(transcript, 1.5, 3.5)] == ["b", "c", "d"]
    assert words_text(transcript[:2]) == "a b"


def test_fingerprint_changes_with_text_or_timing():
    a = fingerprint([W("a", 0, 1)])
    assert a == fingerprint([W("a", 0, 1)]) and a != fingerprint([W("b", 0, 1)]) and a != fingerprint([W("a", 0.5, 1)])
