import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from antennaai import config


def test_project_paths_exist():
    assert config.PROJECT_ROOT.name == "AI_OpenEMS"
    assert config.OPENEMS_DIR.exists(), "openEMS must be installed under tools/openEMS"
    assert (config.OPENEMS_DIR / "openEMS.exe").exists()
    assert config.SIM_ARCHIVE.exists(), "Sim/ archive must be present for knowledge"


def test_threads_positive():
    assert config.THREADS >= 4


def test_ollama_host_normalizes_bind_any(monkeypatch):
    for raw in (None, "", "0.0.0.0", "0.0.0.0:11434", "[::]", "::"):
        monkeypatch.setenv("OLLAMA_HOST", raw or "")
        if raw is None:
            monkeypatch.delenv("OLLAMA_HOST", raising=False)
        assert config.ollama_host() == "http://127.0.0.1:11434", raw


def test_ollama_host_keeps_real_hosts_and_fills_port(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "localhost:11434")
    assert config.ollama_host() == "http://localhost:11434"
    monkeypatch.setenv("OLLAMA_HOST", "192.168.1.5")
    assert config.ollama_host() == "http://192.168.1.5:11434"
    monkeypatch.setenv("OLLAMA_HOST", "http://10.0.0.7:11435")
    assert config.ollama_host() == "http://10.0.0.7:11435"


def test_new_run_dir_unique_under_same_second(tmp_path, monkeypatch):
    from antennaai.core import common
    monkeypatch.setattr(config, "LOCAL_RUNS_ROOT", tmp_path)
    a = common.new_run_dir("t")
    b = common.new_run_dir("t")
    assert a != b and a.exists() and b.exists()


def test_new_run_dir_sanitizes_tag(tmp_path, monkeypatch):
    from antennaai.core import common
    monkeypatch.setattr(config, "LOCAL_RUNS_ROOT", tmp_path)
    for tag in ("a/b", "..\\..\\x", "it with spaces", "patch_agent_it3", "..", ""):
        d = common.new_run_dir(tag)
        assert d.parent == tmp_path, f"tag {tag!r} escaped runs root: {d}"
        assert d.exists()

