"""Central paths and environment. No username pinning; derived from this file's location."""
import os
import platform
from pathlib import Path
from urllib.parse import urlparse

# Product directory (.../antenna-v01/antennaai); the repo root is its parent.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = PROJECT_ROOT.parent


def _find_openems_dir() -> Path:
    override = os.environ.get("OPENEMS_DIR", "").strip()
    if override:
        return Path(override)
    # repo-root/tools/openEMS is the bundled install; legacy layouts keep it
    # inside the product directory.
    for candidate in (_REPO_ROOT / "tools" / "openEMS", PROJECT_ROOT / "tools" / "openEMS"):
        if (candidate / "openEMS.exe").is_file() or candidate.is_dir():
            return candidate
    return _REPO_ROOT / "tools" / "openEMS"


OPENEMS_DIR = _find_openems_dir()

# Prior-run archive (read-only knowledge). The 215 GB Sim/ archive lives on D:
# (junctioned from the legacy project); scan it when present.
SIM_ARCHIVE = Path(
    os.environ.get("ANTENNAAI_SIM_ARCHIVE", "")
    or (_REPO_ROOT / "Sim" if (_REPO_ROOT / "Sim").exists() else "D:/Sim")
)

# Raw FDTD output (multi-GB .h5 field dumps) MUST NOT be written into any
# synced folder: sync stalls the solver and multiplies disk use. Raw data goes
# to local scratch; only small artifacts (metrics.json, plots, xml) are
# published into the design directory. See AGENTS.md "File boundaries".
if platform.system() == "Windows":
    _default_runs_root = Path(os.environ.get("LOCALAPPDATA", "~/AppData/Local")) / "antennaai" / "runs"
else:
    _default_runs_root = Path.home() / ".local" / "share" / "antennaai" / "runs"
LOCAL_RUNS_ROOT = Path(os.environ.get("ANTENNAAI_RUNS_ROOT", str(_default_runs_root))).expanduser()

THREADS = min(32, os.cpu_count() or 8)
DEFAULT_MODEL = "qwen3:8b"

WEB_PORT = 8738
VITE_PORT = 3091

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
            f"openEMS not found at {OPENEMS_DIR}. Run `make install` (it installs the bundled "
            "wheels) and `make preflight` (see docs/ARCHITECTURE.md)."
        )
    try:
        os.add_dll_directory(str(OPENEMS_DIR))
    except (OSError, AttributeError):
        pass
    os.environ["PATH"] = str(OPENEMS_DIR) + os.pathsep + os.environ.get("PATH", "")


def ensure_runs_root() -> Path:
    LOCAL_RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    return LOCAL_RUNS_ROOT


PUBLISH_DIR_OVERRIDE: Path | None = None  # set by the design session while a run publishes into its design dir
