"""Real FDTD end to end. Minutes, not seconds: run with `make test-full`."""

from __future__ import annotations

import pytest

from antennaai.core.runner import run_antenna


@pytest.mark.slow
def test_dipole_end_to_end():
    out = run_antenna("dipole", {"freq_ghz": 2.45}, fast_mode=True)
    assert not out.get("error"), out.get("error")
    metrics = out.get("metrics", out)
    assert metrics["min_s11_dB"] < 0
    assert 1.0 < metrics["realized_gain_dBi"] < 3.5
    assert out["run_dir"]


@pytest.mark.slow
def test_patch_end_to_end():
    out = run_antenna("patch", {"freq_ghz": 10.5, "sub_er": 2.2, "sub_h": 1.575}, fast_mode=True)
    assert not out.get("error"), out.get("error")
    metrics = out.get("metrics", out)
    assert metrics["min_s11_dB"] < 0
    assert out["run_dir"]
