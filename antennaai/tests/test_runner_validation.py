"""Parameter validation + dispatch, before any solver is involved."""

from __future__ import annotations

from antennaai.core.runner import (
    PARAM_RANGES,
    required_keys_satisfied,
    run_antenna,
    validate_params,
)


def test_all_four_types_have_ranges():
    assert set(PARAM_RANGES) == {"patch", "dipole", "vivaldi", "horn"}


def test_out_of_range_is_error():
    clean, errors, _ = validate_params("patch", {"freq_ghz": 100.0})
    assert not clean and errors and "outside allowed range" in errors[0]


def test_unknown_key_dropped_with_warning():
    clean, errors, warnings = validate_params("patch", {"freq_ghz": 10.5, "inductance": 1})
    assert clean == {"freq_ghz": 10.5}
    assert not errors and warnings and "inductance" in warnings[0]


def test_non_numeric_is_error():
    clean, errors, _ = validate_params("dipole", {"length_mm": "long"})
    assert not clean and "not numeric" in errors[0]


def test_unknown_type():
    clean, errors, _ = validate_params("helix", {"freq_ghz": 2.4})
    assert not clean and "Unknown antenna type" in errors[0]


def test_vivaldi_needs_band():
    assert not required_keys_satisfied("vivaldi", {"freq_start_ghz": 6.0, "freq_stop_ghz": 1.5})
    assert required_keys_satisfied("vivaldi", {"freq_start_ghz": 1.5, "freq_stop_ghz": 6.5})
    assert required_keys_satisfied("patch", {})


def test_run_antenna_error_is_data():
    out = run_antenna("patch", {"freq_ghz": 1000.0})
    assert out.get("error") and "outside allowed range" in out["error"]
    out2 = run_antenna("vivaldi", {"freq_start_ghz": 6.0, "freq_stop_ghz": 1.5})
    assert out2.get("error") and "freq_stop_ghz" in out2["error"]
