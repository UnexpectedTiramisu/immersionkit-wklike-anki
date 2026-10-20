import inspect
import os
import sys
from pathlib import Path
from typing import Union


def _is_anki_context() -> bool:
    try:
        import anki  # noqa: F401
        import aqt
    except ImportError:
        return False

    return getattr(aqt, "mw", None) is not None


def running_under_anki_addon() -> bool:
    """
    Best-effort detection of whether this package is being used from an
    Anki add-on, without importing `anki` or `aqt`.

    This intentionally avoids relying on Anki internals.
    """
    # 1. Strong signal: loaded modules whose files are inside addons21.
    for module in list(sys.modules.values()):
        filename = getattr(module, "__file__", None)
        if filename and _path_has_anki_addons21(filename):
            return True

    # 2. Strong signal: current import/call stack includes addons21.
    for frame in inspect.stack(context=0):
        if _path_has_anki_addons21(frame.filename):
            return True

    # 3. Weak signal: sys.path contains an add-ons directory.
    for entry in sys.path:
        if entry and _path_has_anki_addons21(entry):
            return True

    return False

def _path_has_anki_addons21(path: Union[str, os.PathLike[str]]) -> bool:
    try:
        parts = Path(path).resolve().parts
    except OSError:
        parts = Path(path).parts

    return "addons21" in parts


if running_under_anki_addon():
    print("[DEBUG] Running in Anki context")
    from .runtime.bootstrap import initialize

    initialize()
