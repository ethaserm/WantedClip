"""Choices shared by the app and the Colab notebook."""

LENGTHS = {"short": (10, 30), "medium": (20, 60), "long": (45, 90), "extra": (75, 180)}
WHISPER = ("tiny", "base", "small", "medium", "large-v3")
CAPTION_STYLES = ("pop", "green", "minimal", "none")
REFRAMES = ("auto", "face", "action", "player", "center", "fit", "letterbox", "squash", "facecam", "facecam_up")
NEEDS_FACES = ("auto", "face", "facecam", "facecam_up")      # the layouts that look for a face first
RESOLUTIONS = {"1080": (1080, 1920), "720": (720, 1280)}
from .tighten import TIGHTEN  # noqa: E402,F401  ("off", "natural", "tight")
from .zoom import ZOOMS  # noqa: E402,F401  ("off", "subtle", "dynamic")

GRADES = ("off", "vivid", "punchy", "cinematic", "warm", "cool", "vintage", "bw")   # a colour look for the whole clip
AUTO_MUSICS = ("auto", "hype", "dark", "chill", "off")     # music the app adds by itself when the original sound is removed and you chose no track
SOUNDS = ("keep", "low", "off")             # the original sound: kept, turned down (30%), or removed (use your own music)
TITLE_MODES = ("hook", "video")            # the on-screen title: the hook line (3 s) or the video's name (whole clip)
ENDINGS = ("off", "card", "loop", "both")   # end card with text, loop back to the start, or both
FADES = ("off", "on")                # fade in from black at the start and out at the end (picture and sound)
BACKDROPS = ("black", "blur")        # what is behind the picture in the whole-screen layout
FORMATS = {"vertical": (9, 16), "square": (1, 1), "portrait": (4, 5), "wide": (16, 9)}


def output_size(res: str = "1080", fmt: str = "vertical") -> tuple[int, int]:
    """Video size for a quality ("1080"/"720" = length of the short side) and a format."""
    short = int(res) if str(res) in RESOLUTIONS else 1080
    a, b = FORMATS.get(fmt, FORMATS["vertical"])
    w, h = (short, short * b / a) if a <= b else (short * a / b, short)
    return int(round(w / 2) * 2), int(round(h / 2) * 2)
