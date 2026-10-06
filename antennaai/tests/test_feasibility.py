"""Physics feasibility pre-checks."""

from __future__ import annotations

from antennaai.core.feasibility import check_feasibility


def test_patch_cannot_do_15dbi():
    out = check_feasibility("patch", 10.5, gain_dBi=15.0)
    assert not out["feasible"] and "array" in out["problems"][0]


def test_dipole_cannot_do_10dbi():
    out = check_feasibility("dipole", 2.35, gain_dBi=10.0)
    assert not out["feasible"] and "collinear" in out["problems"][0]


def test_reasonable_patch_is_feasible():
    out = check_feasibility("patch", 10.5, gain_dBi=7.0, s11_db=-15)
    assert out["feasible"]
    assert any("lambda/2" in n for n in out["notes"])


def test_bad_frequency_rejected():
    out = check_feasibility("patch", 100.0)
    assert not out["feasible"] and "outside" in out["problems"][0]


def test_positive_s11_target_is_not_a_requirement():
    out = check_feasibility("patch", 10.5, s11_db=5)
    assert not out["feasible"]


def test_horn_aperture_ceiling():
    # 24 GHz, default 60x45 mm: ~22-23 dBi ceiling; asking 40 dBi is impossible
    out = check_feasibility("horn", 24.0, gain_dBi=40.0)
    assert not out["feasible"] and "aperture" in out["problems"][0]
