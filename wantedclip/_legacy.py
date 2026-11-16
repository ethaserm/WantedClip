"""The old name still works: `import freeopusclip.x.y` gives the very same module as `import wantedclip.x.y`.

Private add-ons (the Today tab, for one) were written when the app was called FreeOpusClip and import it by that name. A small
placeholder package called freeopusclip (see the folder of that name) loads this file; the alias finder then maps every
freeopusclip.* import onto wantedclip.* WITHOUT making a second copy of any module."""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys

OLD, NEW = "freeopusclip", "wantedclip"


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == OLD or fullname.startswith(OLD + "."):
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        real = importlib.import_module(NEW + module.__spec__.name[len(OLD):])
        sys.modules[module.__spec__.name] = real          # from now on the old name IS the real module


def install() -> None:
    if not any(isinstance(f, _Alias) for f in sys.meta_path):
        sys.meta_path.insert(0, _Alias())                  # before the normal finder, so no second copy is ever loaded
