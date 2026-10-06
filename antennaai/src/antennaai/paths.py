"""Where Antenna Studio keeps its data.

Everything the app writes at runtime lives under one data root so the repo
stays clean and OneDrive-synced folders never see multi-GB solver output.

    Windows:  %LOCALAPPDATA%/antennaai
    Other:    $XDG_DATA_HOME/antennaai  or  ~/.local/share/antennaai

Override the whole tree with ANTENNAAI_HOME (tests do exactly that).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def data_root() -> Path:
    override = os.environ.get("ANTENNAAI_HOME", "").strip()
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "antennaai"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "antennaai"


def ensure_data_root() -> Path:
    root = data_root()
    for sub in (
        root,
        root / "workspace" / "designs",
        root / "projects",
        root / "runs",
        root / "logs" / "turns",
    ):
        sub.mkdir(parents=True, exist_ok=True)
    return root


def designs_root() -> Path:
    return data_root() / "workspace" / "designs"


def projects_root() -> Path:
    return data_root() / "projects"


def scratch_runs_root() -> Path:
    """Raw FDTD output (multi-GB). Override with ANTENNAAI_RUNS_ROOT."""
    override = os.environ.get("ANTENNAAI_RUNS_ROOT", "").strip()
    if override:
        return Path(override)
    return data_root() / "runs"


def logs_root() -> Path:
    return data_root() / "logs"


def turnlogs_root() -> Path:
    return logs_root() / "turns"


def user_config_dir() -> Path:
    override = os.environ.get("ANTENNAAI_AI_CONFIG_DIR", "").strip()
    if override:
        return Path(override)
    return data_root()


def ai_config_path() -> Path:
    return user_config_dir() / "ai.json"


def bundle_root() -> Path:
    """The product directory (contains src/, web/, tests/).

    Under PyInstaller the package lives inside the bundle; the ANTENNAAI_HOME
    data tree is what matters there, and web assets ship as package data.
    """
    return Path(__file__).resolve().parents[2]
