"""AntennaAI Studio — PySide6 desktop GUI.

Left: AI design brief + deterministic simulation form + run history.
Center: metric chips, S11/pattern plots, parameters of the selected run.
Right: structured AI activity timeline (what the agent understood, tried,
measured, and concluded).

The GUI never touches geometry or solver flags: everything goes through
antennaai.core.runner (Product A facade) and agent.session (Product B loop).
"""
import json
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
    QSplitter, QVBoxLayout, QWidget,
)

from .. import config
from .widgets import (
    AgentTimeline, DetailTable, DirectForm, MetricChipRow, PlotCard, RunList,
    StatusPill, apply_theme,
)
from .workers import AgentWorker, RunWorker


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AntennaAI Studio")
        self.resize(1500, 920)
        self.setMinimumSize(1180, 720)
        self.worker = None
        self.session_targets = None      # {freq_ghz, s11_db, gain_dBi} of the live/last session
        self._session_runs = set()       # run dirs produced by the live/last session
        self._last_best = None
        self._build_ui()
        self.refresh_runs()
        if self._run_dirs():  # show the newest run immediately
            self.run_list.select(self._run_dirs()[0])
        QTimer.singleShot(0, self.load_models)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(8)
        self.setCentralWidget(central)

        # -- header ---------------------------------------------------------
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("AntennaAI Studio")
        title.setStyleSheet("font-size: 14pt; font-weight: 700;")
        subtitle = QLabel("AI antenna & RF design on openEMS — every claim is a metrics.json entry")
        subtitle.setStyleSheet("color: #9aa7b4; font-size: 8.5pt;")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(190)
        self.model_combo.setToolTip("Local Ollama model driving the design agent")
        self.models_btn = QPushButton("⟳")
        self.models_btn.setFixedWidth(34)
        self.models_btn.setToolTip("Refresh model list from Ollama")
        self.models_btn.clicked.connect(self.load_models)
        self.fast_check = QCheckBox("fast mode")
        self.fast_check.setChecked(True)
        self.fast_check.setToolTip("Lower accuracy, quicker FDTD iterations "
                                   "(EndCriteria 1e-4 instead of 1e-6)")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("dangerBtn")
        self.cancel_btn.clicked.connect(self.cancel_agent)
        self.cancel_btn.hide()
        self.status_pill = StatusPill()
        header.addWidget(QLabel("model"))
        header.addWidget(self.model_combo)
        header.addWidget(self.models_btn)
        header.addWidget(self.fast_check)
        header.addWidget(self.status_pill)
        header.addWidget(self.cancel_btn)
        root.addLayout(header)

        # -- three columns ----------------------------------------------------
        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # left: AI brief, direct sim, history
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        brief = QGroupBox("AI design brief")
        bv = QVBoxLayout(brief)
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText(
            "e.g. Design a patch antenna at 10.5 GHz on RT5880, S11 <= -15 dB")
        self.prompt_edit.setFixedHeight(84)
        row = QHBoxLayout()
        self.iters_spin = QSpinBox()
        self.iters_spin.setRange(1, 20)
        self.iters_spin.setValue(4)
        self.iters_spin.setToolTip("Maximum FDTD iterations the agent may run")
        row.addWidget(QLabel("max iterations"))
        row.addWidget(self.iters_spin)
        row.addStretch(1)
        self.design_btn = QPushButton("Design with AI")
        self.design_btn.setObjectName("accentBtn")
        self.design_btn.clicked.connect(self.start_agent)
        bv.addWidget(self.prompt_edit)
        bv.addLayout(row)
        bv.addWidget(self.design_btn)
        lv.addWidget(brief)

        self.direct_form = DirectForm()
        dv = self.direct_form.layout()
        self.direct_btn = QPushButton("Run FDTD")
        self.direct_btn.clicked.connect(self.start_direct)
        dv.addWidget(self.direct_btn)
        lv.addWidget(self.direct_form)

        self.run_list = RunList()
        self.run_list.selection_changed.connect(self.show_run)
        lv.addWidget(self.run_list, 1)
        split.addWidget(left)

        # center: chips, plots, parameters
        center = QWidget()
        cv = QVBoxLayout(center)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(8)
        self.chips = MetricChipRow()
        cv.addWidget(self.chips)
        plots = QSplitter(Qt.Horizontal)
        self.s11_view = PlotCard("S11")
        self.pattern_view = PlotCard("radiation pattern")
        plots.addWidget(self.s11_view)
        plots.addWidget(self.pattern_view)
        plots.setSizes([1, 1])
        cv.addWidget(plots, 1)
        params_box = QGroupBox("Parameters & details")
        pv = QVBoxLayout(params_box)
        self.detail_table = DetailTable()
        self.detail_table.setMaximumHeight(190)
        pv.addWidget(self.detail_table)
        cv.addWidget(params_box)
        split.addWidget(center)

        # right: agent activity
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        head.addWidget(QLabel("AI design log"))
        head.addStretch(1)
        self.reuse_btn = QPushButton("Reuse best parameters")
        self.reuse_btn.setToolTip("Prefill the brief with the best design of the last session")
        self.reuse_btn.setEnabled(False)
        self.reuse_btn.clicked.connect(self.reuse_best)
        head.addWidget(self.reuse_btn)
        rv.addLayout(head)
        self.timeline = AgentTimeline()
        rv.addWidget(self.timeline, 1)
        split.addWidget(right)
        split.setSizes([330, 720, 400])

    # ------------------------------------------------------------- models
    def load_models(self):
        try:
            import ollama
            client = ollama.Client(host=config.ollama_host(), timeout=3.0)
            models = [m.model for m in client.list().models]
        except Exception:
            models = []
        self.model_combo.clear()
        if not models:
            self.model_combo.addItem(config.DEFAULT_MODEL)
            self.model_combo.setEnabled(False)
            self.model_combo.setToolTip(
                f"Ollama unreachable at {config.ollama_host()} — start it and press ⟳")
            return
        from ..agent.brain import pick_model
        preferred, note = pick_model(models)
        self.model_combo.setEnabled(True)
        self.model_combo.addItems(models)
        self.model_combo.setCurrentText(preferred)
        if note:
            self.status_pill.set("model: " + preferred, "busy")
            self.timeline.add_event({"kind": "status", "message": note})

    # ------------------------------------------------------------- actions
    def start_agent(self):
        prompt = self.prompt_edit.toPlainText().strip()
        if not prompt or self.worker is not None:
            return
        model = self.model_combo.currentText()
        self.session_targets = None
        self._session_runs = set()
        self._last_best = None
        self.reuse_btn.setEnabled(False)
        self.timeline.begin_session(prompt, model)
        self.design_btn.setEnabled(False)
        self.cancel_btn.show()
        self.status_pill.set("analyzing brief…", "busy")
        self.worker = AgentWorker(prompt, model, self.iters_spin.value(),
                                  self.fast_check.isChecked(), parent=self)
        self.worker.event.connect(self.on_agent_event)
        self.worker.done.connect(self.on_agent_done)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.start()

    def cancel_agent(self):
        if isinstance(self.worker, AgentWorker):
            self.worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.status_pill.set("cancelling after current run…", "err")

    def start_direct(self):
        if self.worker is not None:
            return
        atype = self.direct_form.antenna_type()
        params = self.direct_form.params()
        params["run_tag"] = f"{atype}_gui"
        self.timeline.add_event(
            {"kind": "status", "message": f"direct {atype} simulation: "
                                          f"{', '.join(f'{k}={v}' for k, v in sorted(params.items()))}"})
        self.direct_btn.setEnabled(False)
        self.status_pill.set("FDTD running…", "busy")
        self.worker = RunWorker(atype, params, self.fast_check.isChecked(), parent=self)
        self.worker.done.connect(self.on_direct_done)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.start()

    # ------------------------------------------------------ agent events
    def on_agent_event(self, e: dict):
        self.timeline.add_event(e)
        kind = e.get("kind")
        if kind == "design":
            self.session_targets = {
                "freq_ghz": e.get("freq_ghz"),
                "s11_db": e.get("target_s11_db"),
                "gain_dBi": e.get("target_gain_dBi"),
            }
            self.status_pill.set("checking feasibility…", "busy")
        elif kind == "iteration":
            self.status_pill.set(f"iteration {e.get('iteration')}/{self.iters_spin.value()}",
                                 "busy")
        elif kind == "tool_call":
            self.status_pill.set("FDTD running…", "busy")
        elif kind == "simulation_result":
            r = e.get("result") or {}
            run_dir = r.get("run_dir")
            self.refresh_runs()
            if run_dir:
                self._session_runs.add(str(run_dir))
                self.run_list.select(Path(str(run_dir)))
            elif self.run_list.listw.count():
                self.run_list.select(self._run_dirs()[0])
        elif kind == "simulation_error":
            self.status_pill.set("simulation error — agent retrying", "err")
        elif kind == "specs_met":
            self.status_pill.set("targets met", "ok")
        elif kind == "final":
            self._last_best = e.get("best")
            self.reuse_btn.setEnabled(self._last_best is not None)
            if e.get("ok"):
                self.status_pill.set("done — best run shown", "ok")
            elif e.get("reason") == "infeasible":
                self.status_pill.set("infeasible request", "err")
            else:
                self.status_pill.set("ended — see log", "err")

    def on_agent_done(self, _result):
        self.design_btn.setEnabled(True)
        self.cancel_btn.hide()
        self.cancel_btn.setEnabled(True)
        self.worker = None
        self.refresh_runs()

    def on_direct_done(self, result):
        self.direct_btn.setEnabled(True)
        self.worker = None
        if "error" in result:
            self.timeline.add_event({"kind": "error", "message": result["error"]})
            self.status_pill.set("simulation failed", "err")
        else:
            self.status_pill.set("run complete", "ok")
        self.refresh_runs()
        run_dir = result.get("run_dir")
        if run_dir:
            self.run_list.select(Path(str(run_dir)))
        elif self._run_dirs():
            self.run_list.select(self._run_dirs()[0])

    # ------------------------------------------------------------- history
    def refresh_runs(self):
        self.run_list.set_runs(self._run_dirs())

    def _run_dirs(self):
        root = config.WORKSPACE_RUNS
        if not root.exists():
            return []
        return sorted((d for d in root.iterdir() if d.is_dir()),
                      key=lambda d: (d.stat().st_mtime, d.name), reverse=True)

    def show_run(self, run_dir: Path):
        metrics = {}
        mj = Path(run_dir) / "metrics.json"
        if mj.exists():
            try:
                metrics = json.loads(mj.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        targets = self.session_targets if str(run_dir) in self._session_runs else None
        self.chips.set_metrics(metrics, targets)
        self.detail_table.set_metrics(metrics)
        plots = metrics.get("plots") or {}
        self.s11_view.set_plot(plots.get("s11"))
        self.pattern_view.set_plot(plots.get("pattern"))

    # ------------------------------------------------------------- extras
    def reuse_best(self):
        best = self._last_best
        if not best:
            return
        m = best.get("metrics") or {}
        s11 = m.get("min_s11_dB", m.get("best_s11_dB"))
        params = ", ".join(f"{k}={v}" for k, v in (best.get("parameters") or {}).items())
        parts = [f"Refine this {best.get('antenna_type')} design: {params}."]
        if s11 is not None:
            goal = (f"{self.session_targets['s11_db']:.0f} dB"
                    if self.session_targets and self.session_targets.get("s11_db")
                    else "-15 dB")
            at = f" at {m['resonance_ghz']:.2f} GHz" if m.get("resonance_ghz") else ""
            parts.append(f"It reached S11 {s11:.1f} dB{at}. Push S11 below {goal}.")
        self.prompt_edit.setPlainText(" ".join(parts))
        self.prompt_edit.setFocus()

    def closeEvent(self, event):
        if self.worker is not None:
            reply = QMessageBox.question(
                self, "Job running",
                "A simulation is still running.\n\n"
                "Quit now: the in-flight FDTD run is aborted and NOT published "
                "(partial raw data may remain in the local scratch dir).\n"
                "Cancel first (agent jobs stop after the current run) or wait.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                event.ignore()
                return
            if isinstance(self.worker, AgentWorker):
                self.worker.cancel()
            self.worker.wait(5000)
        event.accept()


def main() -> int:
    app = QApplication([])
    apply_theme(app)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
