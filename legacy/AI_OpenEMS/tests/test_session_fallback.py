"""Session fallback behavior without a working LLM (offline-safe)."""
from antennaai.agent.session import DesignSession


def _noop(_e):
    pass


def test_analyze_prompt_regex_fallback_on_bad_model():
    session = DesignSession(model="model-that-does-not-exist", on_event=_noop)
    design = session.analyze_prompt("Design a patch at 10.5 GHz, S11 below -15 dB")
    assert design["antenna_type"] == "patch"
    assert design["freq_ghz"] == 10.5
    assert design["target_s11_db"] == -15.0


def test_analyze_prompt_falls_back_to_patch_when_type_unknown():
    session = DesignSession(model="model-that-does-not-exist", on_event=_noop)
    design = session.analyze_prompt("something at 2.4 GHz please")
    assert design["antenna_type"] == "patch"
    assert design["freq_ghz"] == 2.4


def test_run_infeasible_short_circuits_without_llm_or_fdtd():
    session = DesignSession(model="model-that-does-not-exist", on_event=_noop)
    out = session.run("make a patch with 50 dBi gain at 2.4 GHz")
    assert out["ok"] is False and out["reason"] == "infeasible"


def test_cancel_stops_before_first_llm_call():
    events = []
    session = DesignSession(model="model-that-does-not-exist", on_event=events.append,
                            should_cancel=lambda: True)
    out = session.run("design a patch at 2.4 GHz with S11 below -10 dB")
    assert out["reason"] == "cancelled" and out["ok"] is False
    kinds = [e.get("kind") for e in events]
    assert "iteration" not in kinds  # stopped before any LLM/FDTD work
    assert kinds[-1] == "final"


def test_analyze_prompt_survives_malformed_llm_json(monkeypatch):
    session = DesignSession(model="model-that-does-not-exist", on_event=_noop)

    def bad_chat(messages, tools=None, think=False):
        return {"content": ('{"antenna_type": "patch", "freq_ghz": "2.4x", '
                            '"target_s11_db": "low", "target_gain_dBi": "high"}')}

    monkeypatch.setattr(session.brain, "chat", bad_chat)
    design = session.analyze_prompt("patch antenna")
    assert design["antenna_type"] == "patch"
    assert design["freq_ghz"] == 2.4
    assert design["target_s11_db"] == -10.0
    assert design["target_gain_dBi"] is None
