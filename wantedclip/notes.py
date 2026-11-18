"""'post notes.txt': the title, description and tags of each exported clip, as a plain text note saved next to the clips.

One block per clip, in a simple fixed layout that is easy to read in Notepad, easy to copy into YouTube Studio, and easy for
a program (like the daily posting task) to read. Several exports into the same folder are merged by file name."""
from __future__ import annotations

import re
from pathlib import Path

NOTES_NAME = "post notes.txt"
RULE = "-" * 40
HEADER = ("POST NOTES (made by WantedClip)\n"
          "One block per clip: copy the title, description and tags into YouTube Studio.\n"
          "Each block starts at its FILE line and ends at the dashed line.\n")


def _one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def block(file_name: str, title: str, description: str, hashtags: list[str], hook: str = "",
          source: str = "", start: str = "", end: str = "", tags: list[str] | None = None,
          layout: str = "", source_type: str = "", recipe: str = "") -> str:
    """The text for one clip."""
    hashes = [str(t) for t in hashtags or [] if str(t).strip()]
    plain = [t.lstrip("#") for t in hashes]
    keyword_tags = [str(t) for t in tags or [] if str(t).strip()]
    desc_lines = [ln.strip() for ln in str(description or "").replace("\r", "").split("\n")]
    desc = "\n  ".join(ln for ln in desc_lines if ln) or "-"
    lines = [f"FILE: {_one_line(file_name)}",
             f"TITLE: {_one_line(title)[:100]}",
             f"DESCRIPTION: {desc}",
             f"HASHTAGS: {' '.join('#' + p for p in plain)}",
             f"TAGS: {', '.join(keyword_tags) if keyword_tags else ', '.join(plain)}"]
    if hook:
        lines.append(f"HOOK TEXT: {_one_line(hook)}")
    if source:
        lines.append(f"SOURCE VIDEO: {_one_line(source)}")
    if start or end:
        lines.append(f"CLIP TIMES: {start} to {end}")
    if layout:
        lines.append(f"FORMAT: {layout}")
    if source_type:
        lines.append(f"SOURCE TYPE: {source_type}")
    if recipe:
        lines.append(f"RECIPE: {recipe}")
    return "\n".join(lines)


def parse(text: str) -> dict[str, str]:
    """The blocks of an existing notes file, keyed by file name (anything that isn't a block is ignored)."""
    out: dict[str, str] = {}
    for part in re.split(r"\n-{10,}\s*\n?", text.replace("\r\n", "\n")):
        m = re.search(r"^FILE:[ \t]*(.+)$", part, re.M)
        if m:
            out[m.group(1).strip()] = part[m.start():].strip()
    return out


def merge(existing: str, entries: list[tuple[str, str]]) -> str:
    """Existing notes plus these (file name, block) entries: a clip that is already there is replaced, the rest kept."""
    blocks = parse(existing or "")
    for file_name, text in entries:
        blocks[file_name] = text
    body = f"\n{RULE}\n\n".join(blocks[k] for k in sorted(blocks))
    return HEADER + f"\n{RULE}\n\n" + body + f"\n{RULE}\n" if blocks else HEADER


def write(folder: Path, entries: list[tuple[str, str]]) -> Path:
    """Merge the entries into <folder>/post notes.txt (written in one go, so a reader never sees half a file)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / NOTES_NAME
    try:
        old = path.read_text(encoding="utf-8")
    except OSError:
        old = ""
    mine = {name for name, _ in entries}
    gone = [k for k in parse(old) if k not in mine and not (folder / k).exists()]       # clips renamed, moved or deleted
    if gone:
        old = merge("", [(k, v) for k, v in parse(old).items() if k not in gone])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(merge(old, entries), encoding="utf-8")
    tmp.replace(path)
    return path


LAYOUT_NAMES = {"face": "cropped", "action": "cropped", "player": "cropped", "center": "cropped", "letterbox": "whole screen", "squash": "squeezed", "facecam": "game + facecam", "facecam_up": "facecam + game", "fit": "blurred fit"}
TRAILER_WORDS = re.compile(r"trailer|teaser|extended look|launch|reveal|announcement|official", re.I)


def format_of(layout) -> str:
    """The plain format name for the layout an exported clip used ("cropped", "whole screen" or "blurred fit")."""
    return LAYOUT_NAMES.get(str(layout or ""), "")


def source_type_of(source: str) -> str:
    """"trailer" when the source video's name looks like a trailer or official release, otherwise "gameplay"."""
    return ("trailer" if TRAILER_WORDS.search(source or "") else "gameplay") if source else ""


def recipe_of(clip: dict, export: dict | None) -> str:
    """Everything that was different about how this clip was made, in one line (so results can be compared by recipe)."""
    e = export or {}
    if not e:
        return ""
    secs = max(0, int(round(float(clip.get("end", 0)) - float(clip.get("start", 0)))))
    music = "own music" if e.get("music") else "no music"
    bits = [f"length {secs}s", f"framing {clip.get('reframe') or e.get('reframe', '')}", f"zoom {e.get('zoom', 'off')}",
            f"captions {e.get('caption_style', '')}", f"look {e.get('grade', 'off')}", f"title {e.get('title_mode', 'hook')}",
            f"ending {e.get('ending', 'off')}", f"original sound {e.get('sound', 'keep')}", music]
    return "; ".join(b for b in bits if not b.endswith(" "))


def entry_for(clip: dict, file_name: str, source: str = "", export: dict | None = None) -> tuple[str, str]:
    """(file name, block) for one project clip dict that has been exported."""
    post = clip.get("post") or {}
    fmt = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"  # noqa: E731
    # a title written for the post is used while it still belongs to this clip (or you typed it yourself); renaming the clip wins otherwise
    own = post.get("title") if post.get("title") and (post.get("title_locked") or post.get("for_title") in (None, clip.get("title"))) else ""
    text = block(file_name, own or clip.get("title") or clip.get("hook") or Path(file_name).stem,
                 post.get("description", ""), post.get("hashtags", []), hook=clip.get("hook", ""), source=source,
                 start=fmt(clip.get("start", 0)), end=fmt(clip.get("end", 0)), tags=post.get("tags"),
                 layout=format_of(clip.get("layout")), source_type=source_type_of(source), recipe=clip.get("recipe") or recipe_of(clip, export))
    return file_name, text
