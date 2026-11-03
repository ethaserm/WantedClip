import pytest

VOCAB = ["the", "market", "never", "really", "story", "money", "people", "think", "about", "change"]


def make_words(seconds=300.0, wps=2.8, sentence_len=12, start=0.0):
    """Fake Whisper output: a steady stream of words, a full stop every `sentence_len` words."""
    words, t, i = [], start, 0
    while t < start + seconds:
        i += 1
        w = VOCAB[i % len(VOCAB)] + ("." if i % sentence_len == 0 else "")
        words.append({"w": w, "s": round(t, 3), "e": round(t + 0.8 / wps, 3)})
        t += 1 / wps
    return words


@pytest.fixture
def words():
    return make_words()
