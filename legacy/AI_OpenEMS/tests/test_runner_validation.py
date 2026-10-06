from antennaai.core.runner import validate_params, required_keys_satisfied


def test_valid_patch_params_pass():
    clean, errors, warnings = validate_params("patch", {"freq_ghz": 10.5, "sub_er": 2.2})
    assert errors == [] and warnings == []
    assert clean["freq_ghz"] == 10.5 and clean["sub_er"] == 2.2


def test_unknown_keys_dropped_with_warning():
    clean, errors, warnings = validate_params(
        "patch", {"freq_ghz": 2.4, "evil_key": "<script>", "nonsense": 7})
    assert errors == []
    assert "evil_key" not in clean and "nonsense" not in clean
    assert any("evil_key" in w for w in warnings)
    assert any("nonsense" in w for w in warnings)


def test_out_of_range_rejected():
    clean, errors, _ = validate_params("patch", {"freq_ghz": 999.0})
    assert clean == {} and len(errors) == 1


def test_non_numeric_rejected():
    clean, errors, _ = validate_params("horn", {"aperture_W": "wide"})
    assert clean == {} and len(errors) == 1


def test_unknown_type():
    clean, errors, warnings = validate_params("yagi", {"freq_ghz": 2.4})
    assert clean == {} and errors and warnings == []


def test_vivaldi_needs_band():
    assert not required_keys_satisfied("vivaldi", {"stub_R": 6.0})
    assert not required_keys_satisfied("vivaldi", {"freq_start_ghz": 3.0, "freq_stop_ghz": 1.0})
    assert required_keys_satisfied("vivaldi", {"freq_start_ghz": 1.0, "freq_stop_ghz": 6.0})
    assert required_keys_satisfied("patch", {})
