"""The old name of WantedClip. Kept only so private add-ons written for it still import: it hands everything over to wantedclip."""
import sys

import wantedclip  # noqa: F401  (installs the alias finder)

sys.modules[__name__] = wantedclip
