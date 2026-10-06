from antennaai.core.feasibility import check_feasibility


def test_patch_15dbi_infeasible():
    r = check_feasibility("patch", 2.4, gain_dBi=15.0)
    assert not r["feasible"] and any("array" in p for p in r["problems"])


def test_dipole_10dbi_infeasible():
    r = check_feasibility("dipole", 2.35, gain_dBi=10.0)
    assert not r["feasible"]


def test_reasonable_patch_feasible():
    r = check_feasibility("patch", 2.4, gain_dBi=6.0, s11_db=-15)
    assert r["feasible"], r["problems"]


def test_bad_s11_target_flagged():
    r = check_feasibility("patch", 2.4, s11_db=5)
    assert not r["feasible"]


def test_out_of_band_freq():
    r = check_feasibility("horn", 100.0)
    assert not r["feasible"]


def test_horn_gain_vs_aperture():
    r = check_feasibility("horn", 24.0, gain_dBi=40.0)
    assert not r["feasible"]


def test_horn_gain_honors_actual_aperture():
    # 60x45 mm at 24 GHz caps around ~20 dBi -> 18 dBi must pass
    r = check_feasibility("horn", 24.0, gain_dBi=18.0,
                          aperture_W_mm=60.0, aperture_H_mm=45.0)
    assert r["feasible"], r["problems"]
    # same request on a 20x20 mm horn must fail
    r = check_feasibility("horn", 24.0, gain_dBi=18.0,
                          aperture_W_mm=20.0, aperture_H_mm=20.0)
    assert not r["feasible"]
