"""Offscreen GUI tests: window construction, timeline rendering, chips,
direct-sim form generation, and run-detail rendering from a metrics fixture.

No FDTD and no LLM is invoked — worker threads are never started here.
"""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pyside = pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from antennaai.core.runner import PARAM_RANGES  # noqa: E402
from antennaai.gui.widgets import EventCard  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def win(qapp):
    from antennaai.gui.app import MainWindow
    w = MainWindow()
    # do not let the deferred model probe hit Ollama from the test process
    yield w
    w.close()


METRICS = {
    "antenna_type": "patch",
    "parameters": {"freq_ghz": 2.4, "patch_W_mm": 38.37, "sub_er": 4.3},
    "min_s11_dB": -12.4,
    "resonance_ghz": 2.31,
    "realized_gain_dBi": 5.9,
    "bandwidth_10db_mhz": 0.0,
    "vswr_at_res": 1.8,
    "runtime_sec": 61.2,
    "plots": {},
}


def _make_png(path):
    from PySide6.QtGui import QPixmap
    pm = QPixmap(120, 80)
    pm.fill()
    assert pm.save(str(path), "PNG")
    return str(path)


# ---------------------------------------------------------------- window ----
def test_main_window_builds_and_lists_history(win):
    assert win.windowTitle() == "AntennaAI Studio"
    assert win.run_list.listw.count() >= 0  # history read does not crash
    pm = win.grab()  # force a full offscreen render pass
    assert not pm.isNull()


def test_fake_agent_session_renders_timeline(win):
    events = [
        {"kind": "design", "antenna_type": "patch", "freq_ghz": 2.4,
         "target_s11_db": -15.0, "target_gain_dBi": None},
        {"kind": "feasibility", "feasible": True, "problems": [], "notes": []},
        {"kind": "iteration", "iteration": 1},
        {"kind": "tool_call", "tool": "run_patch_simulation",
         "arguments": {"freq_ghz": 2.4, "sub_er": 4.3}},
        {"kind": "simulation_result", "is_best": True,
         "result": {"min_s11_dB": -12.4, "resonance_ghz": 2.31,
                    "realized_gain_dBi": 5.9, "run_dir": "x/patch_1"}},
        {"kind": "specs_met", "result": {"min_s11_dB": -12.4}},
        {"kind": "summary", "text": "matched within budget\nnext: verify on VNA"},
        {"kind": "final", "ok": True, "reason": "specs", "best": None},
    ]
    for e in events:
        win.on_agent_event(e)
    cards = win.timeline.host.findChildren(EventCard)
    assert len(cards) >= 6
    all_text = " ".join(c.body.text() for c in cards)
    assert "antenna type: patch" in all_text
    assert "run_patch_simulation(freq_ghz=2.4" in all_text
    assert "★ best so far" in all_text
    assert "targets met" in all_text.lower()


def test_infeasible_and_error_events_render(win):
    win.on_agent_event({"kind": "feasibility", "feasible": False,
                        "problems": ["gain 50 dBi unreachable"], "notes": []})
    win.on_agent_event({"kind": "error", "message": "boom"})
    all_text = " ".join(c.body.text() for c in win.timeline.host.findChildren(EventCard))
    assert "50 dBi unreachable" in all_text
    assert "boom" in all_text


# ---------------------------------------------------------------- chips ----
def test_chips_render_metrics_with_stated_criterion(qapp):
    from antennaai.gui.widgets import MetricChipRow
    row = MetricChipRow()
    row.set_metrics(METRICS, targets={"s11_db": -15.0, "freq_ghz": 2.4,
                                      "gain_dBi": None})
    assert row.chips["s11"].value_lbl.text() == "-12.4 dB"
    assert "session target" in row.chips["s11"].sub_lbl.text()
    assert "Δ" in row.chips["resonance"].sub_lbl.text()
    row.set_metrics(METRICS)  # no targets: campaign rule naming
    assert "campaign rule" in row.chips["s11"].sub_lbl.text()


def test_chips_vivaldi_keys(qapp):
    from antennaai.gui.widgets import MetricChipRow
    row = MetricChipRow()
    row.set_metrics({"best_s11_dB": -18.0, "realized_gain_dBi_midband": 7.2})
    assert row.chips["s11"].value_lbl.text() == "-18.0 dB"
    assert row.chips["gain"].caption_lbl.text() == "Gain (mid-band)"


# ---------------------------------------------------------- direct form ----
def test_direct_form_params_default_to_auto(qapp):
    from antennaai.gui.widgets import DirectForm
    for atype in PARAM_RANGES:
        form = DirectForm()
        form.type_combo.setCurrentText(atype)
        params = form.params()
        freq_keys = [k for k in PARAM_RANGES[atype]
                     if k == "freq_ghz" or k.startswith("freq_")]
        assert set(params) == set(freq_keys), (atype, params)
        for k, v in params.items():
            lo, hi = PARAM_RANGES[atype][k]
            assert lo <= v <= hi


def test_direct_form_override_includes_checked_param(qapp):
    from antennaai.gui.widgets import DirectForm
    form = DirectForm()
    form.type_combo.setCurrentText("dipole")
    for key, (check, spin) in form._rows.items():
        if check is not None:
            check.setChecked(True)
            assert spin.isEnabled()
    params = form.params()
    assert params["length_mm"] == pytest.approx(57.7)
    lo, hi = PARAM_RANGES["dipole"]["length_mm"]
    assert lo <= params["length_mm"] <= hi


def test_direct_form_vivaldi_uses_band(qapp):
    from antennaai.gui.widgets import DirectForm
    form = DirectForm()
    form.type_combo.setCurrentText("vivaldi")
    params = form.params()
    assert "freq_ghz" not in params
    assert params["freq_start_ghz"] < params["freq_stop_ghz"]


# --------------------------------------------------------- run detail ----
def test_show_run_renders_metrics_plots_and_params(win, tmp_path):
    run = tmp_path / "patch_test_1"
    run.mkdir()
    plots = {"s11": _make_png(run / "s11.png"), "pattern": _make_png(run / "pattern.png")}
    metrics = dict(METRICS, plots=plots)
    (run / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    win.show_run(run)
    assert win.chips.chips["s11"].value_lbl.text() == "-12.4 dB"
    assert win.detail_table.rowCount() >= 3
    assert win.s11_view._pix is not None
    assert win.pattern_view._pix is not None
    texts = [win.detail_table.item(i, 0).text() for i in range(win.detail_table.rowCount())]
    assert "patch W (mm)" in texts


def test_detail_table_excludes_paths(win):
    win.detail_table.set_metrics(
        {"parameters": {"freq_ghz": 2.4}, "run_dir": "C:/x", "plots": {"s11": "C:/y.png"}})
    all_cells = " ".join(win.detail_table.item(i, 1).text()
                         for i in range(win.detail_table.rowCount()))
    assert "C:/" not in all_cells


def test_reuse_best_fills_prompt(win):
    win.session_targets = {"s11_db": -15.0, "freq_ghz": 2.4, "gain_dBi": None}
    win.on_agent_event({"kind": "final", "ok": True, "reason": "specs", "best": {
        "antenna_type": "patch", "parameters": {"freq_ghz": 2.4, "sub_er": 4.3},
        "metrics": {"min_s11_dB": -12.4, "resonance_ghz": 2.31,
                    "run_dir": "x/patch_1"}}})
    assert win.reuse_btn.isEnabled()
    win.reuse_best()
    text = win.prompt_edit.toPlainText()
    assert "patch" in text and "sub_er=4.3" in text and "-15 dB" in text
