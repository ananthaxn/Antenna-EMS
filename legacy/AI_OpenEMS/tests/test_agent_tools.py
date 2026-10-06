import json

from antennaai.agent import tools as t


def test_tool_defs_shape():
    defs = t.tool_defs()
    names = {d["function"]["name"] for d in defs}
    assert names == {"run_patch_simulation", "run_dipole_simulation",
                     "run_vivaldi_simulation", "run_horn_simulation"}
    for d in defs:
        params = d["function"]["parameters"]
        assert params["type"] == "object"
        assert all(isinstance(v, dict) for v in params["properties"].values())
    vivaldi = next(d for d in defs if "vivaldi" in d["function"]["name"])
    assert set(vivaldi["function"]["parameters"]["required"]) == {
        "freq_start_ghz", "freq_stop_ghz"}


def test_dispatch_validates_ranges():
    r = t.dispatch_tool("run_patch_simulation", {"freq_ghz": 500})
    assert "error" in r


def test_dispatch_unknown_tool():
    r = t.dispatch_tool("fly_to_moon", {})
    assert "error" in r


def test_score_and_specs():
    good = {"antenna_type": "patch", "min_s11_dB": -20.0, "realized_gain_dBi": 6.0}
    bad = {"antenna_type": "patch", "min_s11_dB": -4.0, "realized_gain_dBi": 6.0}
    err = {"error": "boom", "antenna_type": "patch"}
    assert t.score(good) > t.score(bad) > t.score(err)
    assert t.specs_met(good, -10.0, 5.0)
    assert not t.specs_met(bad, -10.0, None)
    assert not t.specs_met(good, -10.0, 8.0)
    assert not t.specs_met(err, -10.0, None)


def test_format_result_is_json_without_plots():
    slim = json.loads(t.format_result_for_llm(
        {"min_s11_dB": -11, "plots": {"s11": "x.png"}}))
    assert "plots" not in slim
