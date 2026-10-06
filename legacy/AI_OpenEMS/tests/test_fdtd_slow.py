"""Real FDTD through the public runner. Minutes-long; excluded from default `make test`."""
import pytest


@pytest.mark.slow
def test_dipole_end_to_end():
    from antennaai.core.runner import run_antenna
    res = run_antenna("dipole", {"freq_ghz": 2.45}, fast_mode=True)
    assert "error" not in res, res.get("error")
    assert res["min_s11_dB"] < 0
    assert 1.0 < res["realized_gain_dBi"] < 3.5
    import json
    from pathlib import Path
    mj = Path(res["run_dir"]) / "metrics.json"
    assert mj.exists()
    on_disk = json.loads(mj.read_text(encoding="utf-8"))
    assert on_disk["antenna_type"] == "dipole"
