"""Test isolation: no real data root, no network, Agg matplotlib.

Mirrors the conftest discipline of the project this app was modeled on:
tests need neither the solver's GPU-hours nor a running model server.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path

import pytest

import matplotlib

matplotlib.use("Agg")

# The machine's %TEMP%\pytest-of-anant is ACL-poisoned (WinError 5) — the
# same trap the sibling project documented. Keep pytest scratch repo-local.
_PYTEST_SCRATCH = Path(__file__).resolve().parents[1] / "workspace" / ".pytest-scratch"
_PYTEST_SCRATCH.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("PYTEST_DEBUG_TEMPROOT", str(_PYTEST_SCRATCH))


@pytest.fixture(autouse=True)
def _home_isolation(tmp_path: pytest.Path, monkeypatch):
    """Every test runs against a throwaway ANTENNAAI_HOME."""
    monkeypatch.setenv("ANTENNAAI_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("ANTENNAAI_RUNS_ROOT", str(tmp_path / "raw-runs"))
    yield


@pytest.fixture(autouse=True)
def _network_guard(monkeypatch):
    """Outbound sockets fail, unless the test is marked @pytest.mark.network.

    Loopback stays open: the webapi tests drive the app through starlette's
    in-process TestClient, which opens a real 127.0.0.1 socket pair.
    """
    original_connect = socket.socket.connect

    def _guarded(sock, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else ""
        if isinstance(host, str) and (
            host in {"localhost", "::1"} or host.startswith("127.")
        ):
            return original_connect(sock, address, *args, **kwargs)
        raise OSError("network disabled in tests (mark the test @pytest.mark.network)")

    monkeypatch.setattr(socket.socket, "connect", _guarded)
    monkeypatch.setattr(socket.socket, "create_connection", _guarded, raising=False)
    yield


@pytest.fixture()
def designs_root(tmp_path: pytest.Path):
    from antennaai import paths

    return paths.designs_root()
