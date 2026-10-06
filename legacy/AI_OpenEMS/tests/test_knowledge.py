import json

from antennaai.core import knowledge


def test_curated_presets_have_required_fields():
    for name, k in knowledge.CURATED.items():
        assert k["antenna_type"] in ("patch", "dipole", "vivaldi", "horn"), name
        assert isinstance(k["params"], dict) and k["params"], name
        assert k["source"], name


def test_curated_values_within_runner_ranges():
    from antennaai.core.runner import PARAM_RANGES
    for name, k in knowledge.CURATED.items():
        ranges = PARAM_RANGES[k["antenna_type"]]
        for pk, pv in k["params"].items():
            if pk in ranges:
                lo, hi = ranges[pk]
                assert lo <= pv <= hi, f"{name}.{pk}={pv} outside {ranges[pk]}"


def test_scan_archive_survives_and_classifies():
    inv = knowledge.scan_archive()
    assert inv["available"]
    fams = set(inv["scripts"]) | set(inv["runs"])
    assert "vivaldi" in fams, "Vivaldi campaign must be detected"
    assert "horn" in fams or "patch" in fams


def test_knowledge_context_renders():
    text = knowledge.knowledge_context()
    assert "Curated starting points" in text
    assert "Conventions" in text
    assert "vivaldi" in text.lower()


def test_load_local_results_tolerant(tmp_path, monkeypatch):
    from antennaai import config
    monkeypatch.setattr(config, "WORKSPACE_RUNS", tmp_path)
    (tmp_path / "runA").mkdir()
    (tmp_path / "runA" / "metrics.json").write_text(json.dumps({"antenna_type": "dipole"}))
    (tmp_path / "runB").mkdir()
    (tmp_path / "runB" / "metrics.json").write_text("{broken json")
    out = knowledge.load_local_results()
    assert len(out) == 1 and out[0]["antenna_type"] == "dipole"
