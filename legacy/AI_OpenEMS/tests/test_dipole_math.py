from antennaai.core.antennas import (default_dipole_length, dipole_grid_params,
                                     dipole_sweep_bounds, patch_sweep_bounds)


def test_dipole_grid_default_short_dipole():
    ext, step = dipole_grid_params(57.5)
    assert ext == 75.0 and step == 2.5


def test_dipole_grid_bounded_for_long_dipoles():
    ext, step = dipole_grid_params(5000.0)
    assert ext == 6500.0
    assert 2 * ext / step < 1000


def test_default_dipole_length_is_millimeters_not_meters():
    # 2.45 GHz -> lambda ~ 122.4 mm -> 0.47*lambda ~ 57.5 mm
    L = default_dipole_length(2.45)
    assert 50 < L < 65, f"default length {L} mm is not a half-wave in mm"
    # 315 MHz -> lambda ~ 951 mm -> ~447 mm
    L = default_dipole_length(0.315)
    assert 400 < L < 500


def test_dipole_sweep_bounds_positive_at_range_floor():
    # PARAM_RANGES dipole floor is 0.03 GHz — sweep must stay strictly positive
    f_start, f_stop, fc = dipole_sweep_bounds(0.03)
    assert 0.0 < f_start < f_stop
    assert fc > 0
    f_start, f_stop, fc = dipole_sweep_bounds(2.45)
    assert f_start == 1.95e9 and f_stop == 2.95e9  # classic +/-0.5 GHz unchanged


def test_patch_sweep_bounds_positive_at_range_floor():
    for f in (0.1, 1.0, 2.4, 10.5):
        f_start, f_stop, fc = patch_sweep_bounds(f)
        assert 0.0 < f_start < f_stop
        assert fc > 0
    f_start, f_stop, fc = patch_sweep_bounds(2.4)
    assert f_start == 1.4e9 and f_stop == 3.4e9  # classic +/-1 GHz unchanged

