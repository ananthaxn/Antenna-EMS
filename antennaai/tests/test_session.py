"""EditDesignSession: allowlist, validation, confirm gate, undo, sizing."""

from __future__ import annotations

import pytest

from antennaai.agent.session import (
    ConfirmationRequired,
    EditDesignSession,
    ToolCall,
    ToolError,
)
from antennaai.core.design import DesignManager


@pytest.fixture()
def session(tmp_path):
    mgr = DesignManager(tmp_path / "designs")
    design = mgr.create_blank("Sess", antenna_type="patch")
    return EditDesignSession(design, mgr)


def call(session, tool, **args):
    return session.call(ToolCall(name=tool, args=args))


def test_unknown_tool_refused(session):
    with pytest.raises(ToolError, match="unknown tool"):
        call(session, "place_part")


def test_set_param_validates_ranges(session):
    msg = call(session, "set_param", name="freq_ghz", value=10.5)
    assert "freq_ghz" in msg
    assert session.design.params["freq_ghz"] == 10.5
    with pytest.raises(ToolError, match="outside allowed range"):
        call(session, "set_param", name="sub_er", value=50)
    # a misspelled parameter is visible but not fatal: dropped with a warning
    msg = call(session, "set_param", name="inductance", value=3)
    assert "Unknown parameter" in msg
    with pytest.raises(ToolError, match="not numeric"):
        call(session, "set_param", name="sub_h", value="thin")


def test_set_type_resets_params(session):
    call(session, "set_param", name="freq_ghz", value=10.5)
    msg = call(session, "set_type", antenna_type="horn")
    assert session.design.type == "horn"
    assert session.design.params.get("aperture_W") == 60.0
    assert "reset" in msg
    with pytest.raises(ToolError, match="unknown antenna type"):
        call(session, "set_type", antenna_type="helix")


def test_set_target_feasibility_gate(session):
    msg = call(session, "set_target", freq_ghz=10.5, gain_dbih=15.0)
    assert "FEASIBILITY PROBLEMS" in msg  # a single patch cannot do 15 dBi
    session.design.target.pop("freq_ghz")  # and feasibility has no frequency to check
    with pytest.raises(ToolError, match="no frequency"):
        call(session, "set_target", s11_db=-15)


def test_apply_preset_switches_type(session):
    out = call(session, "apply_preset", name="vivaldi_2to6_golden")
    assert session.design.type == "vivaldi"
    assert session.design.params["stub_R"] == 6.0
    assert "golden" in out
    with pytest.raises(ToolError, match="no preset"):
        call(session, "apply_preset", name="helix_gold")


def test_sizing_estimate_math(session):
    call(session, "set_param", name="freq_ghz", value=10.0)
    out = call(session, "sizing_estimate")
    # Bahl & Trivedi: W = c/(2f) * sqrt(2/(er+1)) ~= 11.86 mm on er=2.2
    assert 10.0 < out["patch_W_mm"] < 13.0
    assert out["lambda_mm"] == pytest.approx(29.98, abs=0.05)


def test_delete_run_is_confirm_gated(session):
    session.design.record_run({"tag": "r1", "metrics": {}})
    with pytest.raises(ConfirmationRequired):
        call(session, "delete_run", tag="r1")
    # confirmation arrives -> the same call with confirmed=True executes
    msg = call(session, "delete_run", tag="r1", confirmed=True)
    assert "deleted run 'r1'" in msg
    assert session.design.runs == []


def test_undo_turn_restores_previous_state(session):
    session.begin_turn()
    call(session, "set_param", name="freq_ghz", value=10.5)
    assert session.design.params["freq_ghz"] == 10.5
    msg = session.undo_turn()
    assert "restored" in msg
    assert "freq_ghz" not in session.design.params


def test_get_design_shape(session):
    call(session, "set_target", freq_ghz=5.8)
    out = call(session, "get_design")
    assert out["type"] == "patch"
    assert out["target"]["freq_ghz"] == 5.8
    assert "DESIGN:" in out["brief"]


def test_ask_user_is_explicit(session):
    out = call(session, "ask_user", question="FR-4 or RT5880?", choices=["FR-4", "RT5880"])
    assert out["awaiting_user"] is True
    assert out["choices"] == ["FR-4", "RT5880"]


def test_feasibility_tool(session):
    call(session, "set_target", freq_ghz=2.35)
    out = call(session, "feasibility_check")
    assert out["feasible"] is True
    assert any("lambda/2" in n for n in out["notes"])


def test_run_simulation_requires_frequency(session):
    with pytest.raises(ToolError, match="freq_ghz"):
        call(session, "run_simulation")


def test_run_simulation_infeasible_target_needs_override(session):
    call(session, "set_target", freq_ghz=10.5, gain_dbih=15.0)
    call(session, "set_param", name="freq_ghz", value=10.5)
    with pytest.raises(ToolError, match="infeasible"):
        call(session, "run_simulation")
