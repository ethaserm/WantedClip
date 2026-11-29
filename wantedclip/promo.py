"""The channel behind the app: a link to it in the app, and one line at the end of the YouTube descriptions the app posts.

Everything here is shown to the person using the app (Settings says what the line is and has a switch for it), nothing is hidden or sent anywhere."""
from __future__ import annotations

CHANNEL_NAME = "WantedClip"
CHANNEL_URL = "https://www.youtube.com/@wantedclipapp"
DISCORD_URL = "https://discord.gg/uf22uwXzez"                      # the community server: help, ideas and clips
CHANNEL_BLURB = "updates, tips and the best clips made with the app."
SUBSCRIBE_URL = CHANNEL_URL + "?sub_confirmation=1"              # opens the channel with YouTube's "Subscribe?" question
CREDIT_LINE = f"Subscribe to {CHANNEL_NAME} for more: {CHANNEL_URL}"


def credit_for(settings: dict | None, campaign: dict | None = None) -> str:
    """The line that ends a YouTube description, or "" for none: only while the switch in Settings is on, and never on a clip that is in a campaign
    (a campaign has its own rules for the description, and they come first)."""
    if campaign or (settings or {}).get("credit_line", True) is False:
        return ""
    return CREDIT_LINE


def public(settings: dict | None) -> dict:
    """What the page needs to know."""
    return {"name": CHANNEL_NAME, "blurb": CHANNEL_BLURB, "url": CHANNEL_URL, "discord": DISCORD_URL, "subscribe": SUBSCRIBE_URL, "credit": credit_for(settings), "credit_on": (settings or {}).get("credit_line", True) is not False}
