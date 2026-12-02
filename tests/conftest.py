import pytest

from wantedclip import watermark as _wm

REAL_WATERMARK_ACTIVE = _wm.active       # the real check, for the tests that are about the watermark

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


@pytest.fixture(autouse=True)
def no_accounts_unless_testing_them(monkeypatch):
    """The real app asks everyone to sign in to the owner's Supabase project. The tests must never talk to it (or be stopped by its sign-in screen):
    they run with no accounts, and the account tests point the app at their own stand-in with WANTEDCLIP_SUPABASE_URL / _KEY."""
    from wantedclip import cloud
    monkeypatch.setattr(cloud, "SUPABASE_URL", "")
    monkeypatch.setattr(cloud, "SUPABASE_ANON_KEY", "")


@pytest.fixture(autouse=True)
def no_watermark_unless_testing_it(monkeypatch):
    """Every export carries the animated name mark in the real app. Most tests are about something else (colours, captions, sound), so
    they run without it; the tests in test_watermark.py put the real check back."""
    monkeypatch.setattr(_wm, "active", lambda: False)
