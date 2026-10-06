"""Central paths and environment. No username pinning; derived from this file's location."""
import os
import platform
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OPENEMS_DIR = PROJECT_ROOT / "tools" / "openEMS"
SIM_ARCHIVE = PROJECT_ROOT / "Sim"          # prior-run archive (read-only knowledge)
VENV_PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"

# Raw FDTD output (multi-GB .h5 field dumps, et/ht) MUST NOT be written into the
# OneDrive-synced project folder: sync stalls the solver and multiplies disk use.
# Raw data goes to a local scratch dir; only small artifacts (metrics.json,
# plots, xml) are published to WORKSPACE_RUNS. See AGENTS.md "File boundaries".
if platform.system() == "Windows":
    _default_runs_root = Path(os.environ.get("LOCALAPPDATA", "~/AppData/Local")) / "antennaai" / "runs"
else:
    _default_runs_root = Path.home() / ".local" / "share" / "antennaai" / "runs"
LOCAL_RUNS_ROOT = Path(os.environ.get("ANTENNAAI_RUNS_ROOT", str(_default_runs_root))).expanduser()
WORKSPACE_RUNS = PROJECT_ROOT / "workspace" / "runs"

THREADS = min(32, os.cpu_count() or 8)
DEFAULT_MODEL = "qwen3:8b"

# Bind-any addresses are sometimes set as OLLAMA_HOST (e.g. "0.0.0.0" to listen
# on all interfaces). They are valid to *bind* but not to *connect* to; the
# ollama client would try http://0.0.0.0:11434 and fail. Normalize to loopback.
_BIND_ANY = {"0.0.0.0", "::", "[::]"}


def ollama_host() -> str:
    """Connectable base URL for the local Ollama server (honors OLLAMA_HOST).

    The ollama client does not add the default port to an explicit host, so a
    port is always filled in here.
    """
    raw = (os.environ.get("OLLAMA_HOST") or "").strip()
    if not raw or raw in ("::", "[::]"):
        return "http://127.0.0.1:11434"
    if "://" not in raw:
        raw = "http://" + raw
    try:
        parsed = urlparse(raw)
        hostname = (parsed.hostname or "").strip("[]")
        port = parsed.port
    except ValueError:  # e.g. "0.0.0.0:" — unusable port field
        hostname, port = (raw.split("://", 1)[-1].split(":") + [None])[:2] \
            if ":" in raw.split("://", 1)[-1] else (raw.split("://", 1)[-1], None)
        hostname = (hostname or "").strip("[]")
    if hostname in _BIND_ANY:
        hostname = "127.0.0.1"
        port = port or 11434
    if port is None:
        port = 11434
    return f"http://{hostname}:{port}"


def ensure_openems_dll_path() -> None:
    """Make the bundled openEMS importable/launchable. Call before importing CSXCAD/openEMS.

    Idempotent. Raises a clear error if the install is missing so callers can
    point at `make preflight` instead of leaking a raw ImportError.
    """
    if not OPENEMS_DIR.exists():
        raise RuntimeError(
            f"openEMS not found at {OPENEMS_DIR}. Run `make preflight` after installing "
            "openEMS under tools/openEMS (see docs/ARCHITECTURE.md)."
        )
    os.add_dll_directory(str(OPENEMS_DIR))
    os.environ["PATH"] = str(OPENEMS_DIR) + os.pathsep + os.environ.get("PATH", "")


def ensure_runs_root() -> Path:
    LOCAL_RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    return LOCAL_RUNS_ROOT
