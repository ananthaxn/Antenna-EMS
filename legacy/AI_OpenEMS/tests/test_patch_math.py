from antennaai.core.antennas import calc_patch_dimensions, correct_patch_dims, patch_sweep_bounds


def test_patch_sweep_positive_at_low_freq():
    f_start, f_stop, fc = patch_sweep_bounds(0.1)
    assert 0 < f_start < f_stop and 0 < fc < f_start


def test_patch_sweep_unchanged_above_2ghz():
    assert patch_sweep_bounds(2.4) == (1.4e9, 3.4e9, 0.5e9)


def test_patch_dimensions_fr4_2p4ghz():
    W, L = calc_patch_dimensions(2.4, 4.3, 1.524)
    assert 34 < W < 42, f"patch W {W} mm out of expected range"
    assert 26 < L < 34, f"patch L {L} mm out of expected range"


def test_patch_dimensions_rt5880_10p5ghz():
    # prior run Sim/patch_10p5GHz.py used 11.3 x 9.3 mm on RT5880 1.575 mm
    W, L = calc_patch_dimensions(10.5, 2.2, 1.575)
    assert 9 < W < 14
    assert 7 < L < 11


def test_correction_kicks_in_only_when_far():
    W, L, note = correct_patch_dims(2.4, None, None, 4.3, 1.524)
    assert note is None
    W, L, note = correct_patch_dims(2.4, W, L, 4.3, 1.524)
    assert note is None  # at analytical values -> untouched
    W, L, note = correct_patch_dims(2.4, 10.0, 10.0, 4.3, 1.524)
    assert note and "Auto-corrected" in note


def test_auto_length_includes_inset_notch_factor():
    # the notch pulls f0 down ~7% (run patch_20260828_104749); auto sizing
    # compensates so a default patch resonates at the design frequency
    W, L, _ = correct_patch_dims(2.4, None, None, 4.3, 1.524)
    ideal_W, ideal_L = calc_patch_dimensions(2.4, 4.3, 1.524)
    assert L < ideal_L and abs(L - 0.93 * ideal_L) < 0.05
