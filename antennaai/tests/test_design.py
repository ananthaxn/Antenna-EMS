"""The design store: creation, naming, run ledger, snapshots, trash."""

from __future__ import annotations

import pytest

from antennaai.core.design import DesignError, DesignManager, default_score


@pytest.fixture()
def mgr(tmp_path):
    return DesignManager(tmp_path / "designs")


def test_create_open_list_delete(mgr):
    d = mgr.create_blank("My Patch", antenna_type="patch")
    assert mgr.exists("My Patch")
    assert d.type == "patch"
    assert [x.name for x in [d]] == ["My Patch"]
    assert "My Patch" in mgr.list_designs()
    reopened = mgr.open("My Patch")
    assert reopened.params == {}
    assert mgr.delete_design("My Patch").is_dir()
    assert "My Patch" not in mgr.list_designs()


def test_duplicate_name_refused(mgr):
    mgr.create_blank("Dip")
    with pytest.raises(DesignError):
        mgr.create_blank("Dip")


def test_bad_names_refused(mgr):
    for bad in ("", "..", "a/b", "a\\b", "a:b"):
        with pytest.raises(DesignError):
            mgr.create_blank(bad)


def test_prefix_resolution(mgr):
    mgr.create_blank("USV_Patch_2p35")
    assert mgr.open_or_resolve("usv").name == "USV_Patch_2p35"
    with pytest.raises(DesignError):
        mgr.open_or_resolve("nope")


def test_run_ledger_and_delete(mgr):
    d = mgr.create_blank("Ledger")
    d.record_run({"tag": "r1", "metrics": {"min_s11_dB": -12.0, "realized_gain_dBi": 6.0}})
    d.record_run({"tag": "r2", "metrics": {"min_s11_dB": -16.0, "realized_gain_dBi": 5.0}})
    d.save()
    reopened = mgr.open("Ledger")
    assert len(reopened.runs) == 2
    assert reopened.find_run("r2")["tag"] == "r2"
    with pytest.raises(DesignError):
        reopened.delete_run("nope")
    reopened.delete_run("r1")
    assert [r["tag"] for r in reopened.runs] == ["r2"]


def test_best_run_score_prefers_matched_gain(mgr):
    d = mgr.create_blank("Score")
    d.record_run({"tag": "matched", "metrics": {"min_s11_dB": -20.0, "realized_gain_dBi": 8.0}})
    d.record_run({"tag": "high_vswr", "metrics": {"min_s11_dB": -5.0, "realized_gain_dBi": 11.0}})
    assert d.best_run()["tag"] == "matched"


def test_default_score_formula():
    # gain 8, S11 -12 -> 2 dB short of -15 -> 8 - 2*3 = 2.0
    assert default_score({"metrics": {"min_s11_dB": -12.0, "realized_gain_dBi": 8.0}}) == 2.0
    assert default_score({"metrics": {}}) is None


def test_snapshot_and_restore(mgr):
    d = mgr.create_blank("Snap")
    d.params["freq_ghz"] = 10.5
    d.save()
    d.snapshot()
    d.params["freq_ghz"] = 5.8
    d.save()
    assert d.restore_latest_snapshot()
    assert d.params["freq_ghz"] == 10.5


def test_create_from_preset(mgr):
    preset = {"type": "vivaldi", "params": {"stub_R": 6.0},
              "target": {"freq_ghz": 3.0}, "source": "golden"}
    d = mgr.create_from_preset("Viv", preset)
    assert d.type == "vivaldi" and d.params["stub_R"] == 6.0
    assert any("golden" in n for n in d.notes)
