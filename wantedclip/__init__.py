"""WantedClip: finds the best moments in long videos and live streams and turns them into Shorts."""
import os as _os

__version__ = "0.19.10"
APP_NAME = "WantedClip"

# Everything was called FreeOpusClip before. Old settings keep working: FREEOPUSCLIP_* variables are read as WANTEDCLIP_*,
# and the old name still imports (private add-ons written for it keep working), see _legacy.py.
for _key, _value in list(_os.environ.items()):
    if _key.startswith("FREEOPUSCLIP_"):
        _os.environ.setdefault("WANTEDCLIP_" + _key[len("FREEOPUSCLIP_"):], _value)

from . import _legacy  # noqa: E402

_legacy.install()
