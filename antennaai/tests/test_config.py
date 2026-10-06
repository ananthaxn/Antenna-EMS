"""config + paths behaviour."""

from __future__ import annotations

from pathlib import Path

from antennaai import config, paths


def test_openems_dir_resolves_to_repo_tools():
    assert (config.OPENEMS_DIR / "openEMS.exe").is_file(), config.OPENEMS_DIR


def test_data_root_honors_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("ANTENNAAI_HOME", str(tmp_path / "h"))
    assert paths.data_root() == tmp_path / "h"
    paths.ensure_data_root()
    assert (tmp_path / "h" / "workspace" / "designs").is_dir()


def test_runs_root_env_override(monkeypatch, tmp_path: Path):
    # scratch_runs_root() reads the env dynamically; LOCAL_RUNS_ROOT is
    # import-time by design (documented in AGENTS.md), so patch it here.
    monkeypatch.setenv("ANTENNAAI_RUNS_ROOT", str(tmp_path / "raw"))
    assert paths.scratch_runs_root() == tmp_path / "raw"
    monkeypatch.setattr(config, "LOCAL_RUNS_ROOT", tmp_path / "raw")
    assert config.ensure_runs_root() == tmp_path / "raw"
    assert (tmp_path / "raw").is_dir()


def test_ollama_host_normalization(monkeypatch):
    cases = {
        "": "http://127.0.0.1:11434",
        "0.0.0.0": "http://127.0.0.1:11434",
        "::": "http://127.0.0.1:11434",
        "127.0.0.1:9100": "http://127.0.0.1:9100",
        "http://192.168.1.5:11434": "http://192.168.1.5:11434",
    }
    for raw, want in cases.items():
        monkeypatch.setenv("OLLAMA_HOST", raw)
        assert config.ollama_host() == want, raw
