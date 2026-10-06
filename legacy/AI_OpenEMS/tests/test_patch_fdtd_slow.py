"""Real FDTD patch run through the public runner. Minutes; excluded from `make test`."""
import json
from pathlib import Path

import pytest


@pytest.mark.slow
def test_patch_end_to_end():
    from antennaai.core.runner import run_antenna
    res = run_antenna("patch", {"freq_ghz": 2.4}, fast_mode=True)
    assert "error" not in res, res.get("error")
    assert res["min_s11_dB"] < 0
    assert res["min_s11_dB"] <= -10.0, f"poor match: {res['min_s11_dB']} dB"
    assert 3.0 < res["realized_gain_dBi"] < 9.0
    assert 1.8 < res["resonance_ghz"] < 3.0
    mj = Path(res["run_dir"]) / "metrics.json"
    assert mj.exists()
    on_disk = json.loads(mj.read_text(encoding="utf-8"))
    assert on_disk["antenna_type"] == "patch"
