"""Legacy name shim: ProjectStore's one-time design migration lists designs
through this module (it was `boards` in the project this app was modeled on).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import paths
from ..core.design import DesignManager as _CoreDesignManager


@dataclass
class BoardRef:
    """Minimal listing entry: migration only ever reads ``name``."""

    name: str
    dir: Path


class BoardManager:
    def __init__(self, root: Path | None = None):
        self._mgr = _CoreDesignManager(Path(root) if root is not None else paths.designs_root())

    def list_boards(self) -> list[BoardRef]:
        return [BoardRef(name=n, dir=self._mgr._design_dir(n)) for n in self._mgr.list_designs()]


# Preferred name going forward.
DesignManager = _CoreDesignManager
