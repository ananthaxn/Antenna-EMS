from antennaai.agent.brain import extract_tool_call, parse_design


def test_extract_direct_json():
    text = '{"tool": "run_patch_simulation", "arguments": {"freq_ghz": 2.4}}'
    call = extract_tool_call(text)
    assert call and call["name"] == "run_patch_simulation"
    assert call["arguments"]["freq_ghz"] == 2.4


def test_extract_from_prose():
    text = ('Sure, I will simulate now.\n'
            '{"name": "run_dipole_simulation", "parameters": {"freq_ghz": 2.35, "length_mm": 52.6}}')
    call = extract_tool_call(text)
    assert call and call["name"] == "run_dipole_simulation"
    assert call["arguments"]["length_mm"] == 52.6


def test_extract_none_on_prose_only():
    assert extract_tool_call("Let me think about the patch size.") is None


def test_parse_design_regex():
    d = parse_design("I need a vivaldi antenna for 5.8 GHz with 12 dBi gain and s11 <= -15 dB")
    assert d["antenna_type"] == "vivaldi"
    assert d["freq_ghz"] == 5.8
    assert d["target_gain_dBi"] == 12.0
    assert d["target_s11_db"] == -15.0


def test_parse_design_defaults():
    d = parse_design("make it good")
    assert d["antenna_type"] is None and d["freq_ghz"] is None
