"""The old name of Reelhound. Kept only so private add-ons written for it still import: it hands everything over to reelhound."""
import sys

import reelhound  # noqa: F401  (installs the alias finder)

sys.modules[__name__] = reelhound
