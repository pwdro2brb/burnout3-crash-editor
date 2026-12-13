"""Where the editor keeps its files: the repository when it runs from the sources, the
program's own folder in the Windows release (built by scripts/build_release.py)."""
from __future__ import annotations

from pathlib import Path
import sys


def frozen() -> bool:
    """True in the Windows release, where PyInstaller bundles Python with the editor."""
    return bool(getattr(sys, 'frozen', False))


def home() -> Path:
    """The folder that holds ``outputs/``: the repository from the sources, the folder of
    ``Burnout3CrashEditor.exe`` in the release. The release's modules sit in its
    ``_internal`` folder, so the other modules ask here instead of using ``__file__``."""
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]
