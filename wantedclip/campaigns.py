"""Campaigns: a banner picture on the clip and the rules the posts have to follow.

Clippers get paid to make clips for a campaign, and a campaign usually asks for two things: its own banner picture on the video
("Hire Clippers ... ClipUp.live") and some rules for the post (a hashtag, a line in the description, a few words in the title, a
length limit). A campaign here is both, saved under a name. You can run several at once, and every clip is a campaign clip or not:

* the project has a default campaign ("" = none), and the Streams tab has one for the clips it makes by itself;
* a clip can override it: "none" = not a campaign clip, or the id of another campaign;
* the banner is drawn instead of the brand logo, in the corner and at the size the campaign says. It can be a moving watermark (a video or gif,
  often on a green background that is cut out) that plays in a loop over the whole clip;
* the required hashtags and the required lines are added to the post text for you, and a checklist says what is met.
"""
from __future__ import annotations

import re

from .brand import LOGO_POSITIONS

MAX_CAMPAIGNS = 40
PCT_MIN, PCT_MAX = 8, 60                      # how wide the banner is, as a share of the video's width
NOTE_LIMIT = 12
TITLE_MAX = 100                               # what YouTube allows in a title
ID_RE = re.compile(r"[0-9a-f]{8}")


def _line(text, n: int) -> str:
    return re.sub(r"[<>]", "", re.sub(r"\s+", " ", str(text or ""))).strip()[:n]


def _seconds(v) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    return int(v) if 3 <= v <= 300 else 0


def _minutes(v) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    return int(v) if 1 <= v <= 1440 else 0


def clean_rules(raw) -> dict:
    """The posting rules of a campaign. Only what is filled in is kept."""
    from .posttext import clean_hashtags
    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}
    tags = clean_hashtags(raw.get("hashtags") or [], 10)
    if tags:
        out["hashtags"] = tags
    text = re.sub(r"[<>]", "", str(raw.get("add_text") or "")).strip()
    text = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines() if ln.strip())[:300]
    if text:
        out["add_text"] = text
    words = raw.get("title_words") or []
    if isinstance(words, str):
        words = re.split(r"[\n,]+", words)
    words = [w for w in (_line(w, 40) for w in words if isinstance(w, str)) if w][:5]
    if words:
        out["title_words"] = list(dict.fromkeys(words))
    lo, hi = _seconds(raw.get("min_seconds")), _seconds(raw.get("max_seconds"))
    if lo:
        out["min_seconds"] = lo
    if hi and hi >= lo:
        out["max_seconds"] = hi
    notes = raw.get("notes") or []
    if isinstance(notes, str):
        notes = notes.splitlines()
    notes = [n for n in (_line(n, 140) for n in notes if isinstance(n, str)) if n][:NOTE_LIMIT]
    if notes:
        out["notes"] = list(dict.fromkeys(notes))
    link = str(raw.get("link") or "").strip()
    if re.fullmatch(r"https?://[^\s<>\"']{3,300}", link):
        out["link"] = link
    mins = _minutes(raw.get("submit_minutes"))                       # the post must be submitted to the campaign within this many minutes of being posted
    if mins:
        out["submit_minutes"] = mins
    return out


def clean_campaign(raw, old: dict | None = None) -> dict:
    """A campaign from what the browser sent, on top of the saved one. The id and the banner file are never taken from the browser."""
    raw = raw if isinstance(raw, dict) else {}
    old = old or {}
    out = {k: old[k] for k in ("id", "created", "banner") if k in old}
    name = _line(raw["name"], 40) if "name" in raw else old.get("name", "")
    out["name"] = name
    pos = raw.get("banner_pos") if raw.get("banner_pos") in LOGO_POSITIONS else old.get("banner_pos", "bottom-right")
    out["banner_pos"] = pos
    xy = [raw.get("banner_x", old.get("banner_x")), raw.get("banner_y", old.get("banner_y"))]       # placed anywhere (percent from the left and from the top of the middle of it); None = in the corner
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in xy):
        out["banner_x"], out["banner_y"] = (round(float(max(0, min(100, v))), 1) for v in xy)
    for key, lo, hi, default in (("banner_pct", PCT_MIN, PCT_MAX, 40), ("banner_opacity", 20, 100, 100)):
        v = raw.get(key, old.get(key, default))
        out[key] = int(max(lo, min(hi, v))) if isinstance(v, (int, float)) and not isinstance(v, bool) else default
    out["rules"] = clean_rules(raw["rules"]) if "rules" in raw else old.get("rules", {})
    return out


# ------------------------------------------------------------------------------------------------ which campaign a clip is in

def find(items: list[dict], cid) -> dict | None:
    return next((c for c in items if c.get("id") == cid), None) if isinstance(cid, str) else None


def effective(clip: dict, export: dict, items: list[dict]) -> dict | None:
    """The campaign this clip is in, or None. The clip's own choice wins; "none" means not a campaign clip; otherwise the project's."""
    raw = clip.get("campaign")
    if raw is None:
        raw = (export or {}).get("campaign") or ""
    return find(items, raw) if raw not in ("", "none") else None


def choice(raw, items: list[dict]) -> str | None:
    """A campaign choice from the browser: "" (= follow the project), "none", or the id of a campaign that exists. None if it is neither."""
    if raw in ("", "none"):
        return raw
    return raw if find(items, raw) else None


def banner_file(c: dict | None) -> str | None:
    return ((c or {}).get("banner") or {}).get("file")


def banner_video(c: dict | None) -> str | None:
    """The moving watermark (a video or gif) when the banner is one; banner_file() is then its still picture, for looking at."""
    return ((c or {}).get("banner") or {}).get("video") or None


def banner_files(c: dict | None) -> list[str]:
    """Every file on disk that belongs to the banner (to delete when it is replaced or removed)."""
    return [f for f in (banner_file(c), banner_video(c)) if f]


def overlay_for(c: dict | None, folder) -> dict | None:
    """What the renderer needs to play the moving watermark of this campaign, or None when the banner is a plain picture."""
    from pathlib import Path
    v = banner_video(c)
    if not v or not (Path(folder) / v).is_file():
        return None
    return {"file": str(Path(folder) / v), "key": (c["banner"].get("key") or "")}


def banner_brand(c: dict) -> dict:
    """The logo settings that put this campaign's banner on a clip (used instead of the brand logo)."""
    look = {"logo": True, "logo_pos": c.get("banner_pos", "bottom-right"), "logo_pct": int(c.get("banner_pct", 40)),
            "logo_opacity": int(c.get("banner_opacity", 100))}
    if c.get("banner_x") is not None and c.get("banner_y") is not None:
        look.update(logo_x=c["banner_x"], logo_y=c["banner_y"])
    return look


def signature(c: dict | None):
    """What a campaign changes in the video: the banner (picture or moving watermark), its corner, size and strength. None when it changes nothing."""
    if not c or not banner_file(c):
        return None
    sig = [c["id"], c["banner"].get("rev"), c.get("banner_pos"), c.get("banner_pct"), c.get("banner_opacity")]
    if c.get("banner_x") is not None and c.get("banner_y") is not None:
        sig += [c["banner_x"], c["banner_y"]]
    if banner_video(c):                                          # a moving watermark: a different clip or a different cut-out is a different video
        sig += ["moving", c["banner"].get("key") or ""]
    return sig


# ------------------------------------------------------------------------------------------------ the posting rules

def apply_required(fields: dict, c: dict | None) -> dict:
    """The post text with the campaign's required hashtags and lines in it (added when missing, never twice)."""
    out = dict(fields)
    rules = (c or {}).get("rules") or {}
    if rules.get("hashtags"):
        have = [t for t in out.get("hashtags") or [] if t not in rules["hashtags"]]
        out["hashtags"] = [*rules["hashtags"], *have]
        out["required_hashtags"] = list(rules["hashtags"])
    words = rules.get("title_words") or []
    if words and "title" in out:                                                             # the title must say these: the ones it does not say yet are added at the end, and the clip's own words are cut short to make room
        title = re.sub(r"\s*#\w+", "", str(out.get("title") or "")).strip()
        missing = [w for w in words if w.lower() not in title.lower()]
        if missing:
            tail = " | " + " | ".join(missing)
            room = TITLE_MAX - len(tail)
            out["title"] = (title[:room].rstrip(" -|:,.") + tail) if title and room >= 12 else " | ".join(missing)[:TITLE_MAX]
    if rules.get("add_text"):
        desc = out.get("description") or ""
        for line in rules["add_text"].splitlines():
            if line.lower() not in desc.lower():
                desc = (desc + "\n\n" if desc else "") + line
        out["description"] = desc
    return out


def checks(fields: dict, clip: dict, c: dict | None, done=(), exported_with_banner: bool = False) -> list[dict]:
    """The checklist of a clip's campaign: [{"id", "text", "ok"}], ok True / False, or None for a rule only you can tick off."""
    rules = (c or {}).get("rules") or {}
    out: list[dict] = []
    title = (fields.get("title") or clip.get("title") or "").lower()
    tags = [t.lower() for t in fields.get("hashtags") or []]
    desc = (fields.get("description") or "").lower()
    seconds = float(clip.get("end", 0)) - float(clip.get("start", 0))
    for t in rules.get("hashtags", []):
        out.append({"id": f"tag:{t}", "text": f"{t} is in the post", "ok": t.lower() in tags})
    for ln in (rules.get("add_text") or "").splitlines():
        out.append({"id": f"text:{ln[:40]}", "text": f"The line \"{ln[:60]}\" is in the description", "ok": ln.lower() in desc})
    for w in rules.get("title_words", []):
        out.append({"id": f"title:{w}", "text": f"The title says \"{w}\"", "ok": w.lower() in title})
    if rules.get("min_seconds"):
        out.append({"id": "min", "text": f"At least {rules['min_seconds']} seconds long (this is {seconds:.0f})", "ok": seconds >= rules["min_seconds"]})
    if rules.get("max_seconds"):
        out.append({"id": "max", "text": f"At most {rules['max_seconds']} seconds long (this is {seconds:.0f})", "ok": seconds <= rules["max_seconds"]})
    if banner_file(c):
        out.append({"id": "banner", "text": "The campaign banner is on the exported video", "ok": bool(exported_with_banner)})
    for n in rules.get("notes", []):
        out.append({"id": f"note:{n[:40]}", "text": n, "ok": True if f"note:{n[:40]}" in set(done) else None})
    return out
