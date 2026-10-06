"""AntennaAI Studio widgets: dark theme, metric chips, plot cards,
agent event timeline, direct-simulation form, run history list.

Display logic only — no solver/LLM calls happen here.
"""
import html
import json
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..agent.tools import ANTENNA_PARAM_SPECS
from ..core.runner import PARAM_RANGES

# ----------------------------------------------------------------- theme ----
THEME = {
    "bg": "#0e1116", "panel": "#151a21", "card": "#1a2029",
    "border": "#2a323d", "text": "#e6edf3", "dim": "#9aa7b4",
    "accent": "#4f8cff", "green": "#3fb950", "amber": "#d29922",
    "red": "#f85149",
}

QSS = f"""
* {{ font-family: "Segoe UI"; font-size: 10pt; }}
QMainWindow, QWidget {{ background: {THEME["bg"]}; color: {THEME["text"]}; }}
QSplitter::handle {{ background: {THEME["bg"]}; }}
QGroupBox {{
    background: {THEME["panel"]}; border: 1px solid {THEME["border"]};
    border-radius: 8px; margin-top: 14px; padding: 10px 10px 6px 10px;
    font-weight: 600; color: {THEME["dim"]};
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px;
                    color: {THEME["accent"]}; }}
QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTableWidget {{
    background: #0d1218; color: {THEME["text"]};
    border: 1px solid {THEME["border"]}; border-radius: 6px; padding: 4px 6px;
    selection-background-color: #2b5cad;
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {THEME["panel"]}; color: {THEME["text"]};
                               selection-background-color: #2b5cad; }}
QPushButton {{
    background: #1f2833; color: {THEME["text"]}; border: 1px solid {THEME["border"]};
    border-radius: 6px; padding: 6px 14px; font-weight: 600;
}}
QPushButton:hover {{ background: #28344a; border-color: {THEME["accent"]}; }}
QPushButton:disabled {{ color: #5b6673; background: #161b22; }}
QPushButton#accentBtn {{ background: #2b5cad; border: none; color: white; }}
QPushButton#accentBtn:hover {{ background: #3a6fd8; }}
QPushButton#accentBtn:disabled {{ background: #24344d; color: #6f7f95; }}
QPushButton#dangerBtn {{ background: #4a1d21; border: 1px solid {THEME["red"]};
                         color: #ff9d97; }}
QPushButton#dangerBtn:hover {{ background: #64272c; }}
QListWidget {{ background: #0d1218; border: 1px solid {THEME["border"]};
               border-radius: 6px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 6px; }}
QListWidget::item:selected {{ background: #223047; color: {THEME["text"]}; }}
QListWidget::item:hover:!selected {{ background: #1a2332; }}
QTableWidget {{ gridline-color: {THEME["border"]}; }}
QHeaderView::section {{ background: #161b22; color: {THEME["dim"]}; border: none;
                         border-bottom: 1px solid {THEME["border"]};
                         padding: 4px 8px; }}
QCheckBox {{ color: {THEME["dim"]}; spacing: 6px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {THEME["border"]};
                         border-radius: 4px; background: #0d1218; }}
QCheckBox::indicator:checked {{ background: #2b5cad; border-color: #2b5cad; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #2a323d; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3a4a5c; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2a323d; border-radius: 5px; min-width: 30px; }}
QFrame#card {{ background: {THEME["card"]}; border: 1px solid {THEME["border"]};
               border-radius: 8px; }}
QFrame#chip {{ background: {THEME["panel"]}; border: 1px solid {THEME["border"]};
               border-radius: 8px; }}
QFrame#plotCard {{ background: #ffffff; border: 1px solid {THEME["border"]};
                   border-radius: 8px; }}
QFrame#plotCard QLabel {{ color: #444c56; }}
QLabel#chipValue {{ font-size: 15pt; font-weight: 700; }}
QLabel#pill {{ border-radius: 10px; padding: 3px 14px; font-weight: 600;
               background: #1c232d; color: {THEME["dim"]}; }}
QLabel#pill[tone="busy"] {{ color: {THEME["accent"]}; background: #14213a;
                            border: 1px solid #2b5cad; }}
QLabel#pill[tone="ok"] {{ color: {THEME["green"]}; background: #12261a;
                          border: 1px solid #1f4a2c; }}
QLabel#pill[tone="err"] {{ color: {THEME["red"]}; background: #2a1518;
                           border: 1px solid #5a2226; }}
"""


def apply_theme(app) -> None:
    from PySide6.QtWidgets import QStyleFactory
    app.setStyle(QStyleFactory.create("Fusion"))
    app.setStyleSheet(QSS)


def refresh_polish(w: QWidget) -> None:
    """Re-apply QSS after a property-based state change (e.g. pill tone)."""
    w.style().unpolish(w)
    w.style().polish(w)


# ------------------------------------------------------------ status pill ----
class StatusPill(QLabel):
    def __init__(self):
        super().__init__("idle")
        self.setObjectName("pill")
        self.setAlignment(Qt.AlignCenter)

    def set(self, text: str, tone: str = "idle"):
        self.setText(text)
        self.setProperty("tone", tone)
        refresh_polish(self)


# ------------------------------------------------------------ metric chips ----
_S11_KEYS = ("min_s11_dB", "best_s11_dB")
_GAIN_KEYS = ("realized_gain_dBi", "realized_gain_dBi_midband")


class MetricChip(QFrame):
    """One big number: value, caption, and an honestly-labelled criterion."""

    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("chip")
        self.setFixedHeight(84)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(0)
        self.value_lbl = QLabel("—")
        self.value_lbl.setObjectName("chipValue")
        self.caption_lbl = QLabel(caption)
        self.caption_lbl.setProperty("dim", True)
        self.sub_lbl = QLabel("")
        self.sub_lbl.setProperty("dim", True)
        font = QFont()
        font.setPointSize(8)
        self.sub_lbl.setFont(font)
        v.addWidget(self.value_lbl)
        v.addWidget(self.caption_lbl)
        v.addWidget(self.sub_lbl)

    def set(self, value: str, color: str | None = None, sub: str = ""):
        self.value_lbl.setText(value)
        self.value_lbl.setStyleSheet(f"color: {color};" if color else "")
        self.sub_lbl.setText(sub)
        self.sub_lbl.setVisible(bool(sub))

    def clear(self):
        self.set("—", None, "")


class MetricChipRow(QWidget):
    """The key RF numbers of a run, coloured only against stated criteria."""

    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.title_lbl = QLabel("No run selected")
        self.title_lbl.setProperty("dim", True)
        self.chips = {
            "s11": MetricChip("S11 (min)"), "resonance": MetricChip("Resonance"),
            "gain": MetricChip("Realized gain"), "bw": MetricChip("−10 dB BW"),
            "vswr": MetricChip("VSWR"), "runtime": MetricChip("Runtime"),
        }
        h.addWidget(self.title_lbl)
        for c in self.chips.values():
            h.addWidget(c, 1)
        self.clear(title="No run selected")

    def clear(self, title: str = "No run selected"):
        self.title_lbl.setText(title)
        self.title_lbl.setVisible(True)
        for c in self.chips.values():
            c.clear()

    def _first(self, metrics: dict, keys):
        for k in keys:
            if metrics.get(k) is not None:
                return metrics[k], k
        return None, None

    def set_metrics(self, metrics: dict, targets: dict | None = None):
        """targets: optional session targets {freq_ghz, s11_db, gain_dBi} that
        colour the chips; the sub-caption always names the criterion used."""
        t = targets or {}
        self.clear(title="")

        s11, _ = self._first(metrics, _S11_KEYS)
        if s11 is not None:
            goal = float(t["s11_db"]) if t.get("s11_db") is not None else -10.0
            src = "session target" if t.get("s11_db") is not None else "campaign rule"
            color = THEME["green"] if s11 <= goal else (
                THEME["amber"] if s11 <= -10.0 else THEME["red"])
            self.chips["s11"].set(f"{s11:.1f} dB", color, f"criterion ≤ {goal:.0f} dB ({src})")

        res = metrics.get("resonance_ghz")
        if res is not None:
            sub, color = "", None
            if t.get("freq_ghz"):
                d = res - float(t["freq_ghz"])
                sub = f"Δ {d:+.2f} GHz vs target"
                color = THEME["green"] if abs(d) <= 0.05 * float(t["freq_ghz"]) else THEME["amber"]
            self.chips["resonance"].set(f"{res:.2f} GHz", color, sub)

        gain, gain_key = self._first(metrics, _GAIN_KEYS)
        if gain is not None:
            self.chips["gain"].caption_lbl.setText(
                "Gain (mid-band)" if gain_key.endswith("_midband") else "Realized gain")
            sub, color = "", None
            if t.get("gain_dBi") is not None:
                met = gain >= float(t["gain_dBi"])
                sub = f"target ≥ {float(t['gain_dBi']):.1f} dBi"
                color = THEME["green"] if met else THEME["amber"]
            self.chips["gain"].set(f"{gain:.1f} dBi", color, sub)

        bw = metrics.get("bandwidth_10db_mhz")
        if bw is not None:
            self.chips["bw"].set(f"{bw:.0f} MHz")
        vswr = metrics.get("vswr_at_res")
        if vswr is not None:
            color = THEME["green"] if vswr < 2.0 else THEME["amber"]
            self.chips["vswr"].set(f"{vswr:.2f}", color, "criterion < 2.0")
        rt = metrics.get("runtime_sec")
        if rt is not None:
            self.chips["runtime"].set(f"{rt:.0f} s")


# -------------------------------------------------------------- plot card ----
class PlotCard(QFrame):
    """Plot image that rescales with the window; white like a paper figure."""

    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("plotCard")
        self._title = title
        self._pix = None
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        self.lbl = QLabel(f"{title}\n(no data)")
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setWordWrap(True)
        v.addWidget(self.lbl)
        self.setMinimumHeight(220)

    def set_plot(self, path) -> None:
        if path and Path(path).exists():
            self._pix = QPixmap(str(path))
            self._rescale()
        else:
            self._pix = None
            self.lbl.setText(f"{self._title}\n(no data)")

    def _rescale(self) -> None:
        if self._pix is not None and self.lbl.width() > 0 and self.lbl.height() > 0:
            self.lbl.setPixmap(self._pix.scaled(
                self.lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rescale()


# ------------------------------------------------------------ timeline ----
class EventCard(QFrame):
    """One card in the AI activity timeline (a session step or iteration)."""

    def __init__(self, title: str, color: str = THEME["accent"]):
        super().__init__()
        self.setObjectName("card")
        self._lines = []
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(4)
        head = QHBoxLayout()
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {color}; font-size: 8pt;")
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("font-weight: 600;")
        head.addWidget(dot)
        head.addWidget(title_lbl)
        head.addStretch(1)
        v.addLayout(head)
        self.body = QLabel("")
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.RichText)
        v.addWidget(self.body)

    def add_html(self, line: str) -> None:
        self._lines.append(line)
        self.body.setText("<br>".join(self._lines))

    def add_line(self, text: str, color: str | None = None,
                 bold: bool = False) -> None:
        esc = html.escape(text)
        if color:
            esc = f"<span style='color:{color};{'font-weight:600;' if bold else ''}'>{esc}</span>"
        elif bold:
            esc = f"<b>{esc}</b>"
        self.add_html(esc)

    def add_note(self, text: str) -> None:
        self.add_html(f"<span style='color:{THEME['dim']}; font-size:8.5pt'>"
                      f"{html.escape(text)}</span>")


def fmt_params(args: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in sorted(args.items()))


def _result_line(r: dict) -> str:
    s11 = r.get("min_s11_dB", r.get("best_s11_dB"))
    gain = r.get("realized_gain_dBi", r.get("realized_gain_dBi_midband"))
    parts = []
    if s11 is not None:
        parts.append(f"S11 {s11:.1f} dB")
    if r.get("resonance_ghz") is not None:
        parts.append(f"resonance {r['resonance_ghz']:.2f} GHz")
    if gain is not None:
        parts.append(f"gain {gain:.1f} dBi")
    return " · ".join(parts) or "(no metrics)"


class AgentTimeline(QWidget):
    """Structured view of everything the AI does: parsed brief, feasibility,
    each iteration's tool call and measured result, verdict."""

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.host = QWidget()
        self.vbox = QVBoxLayout(self.host)
        self.vbox.setContentsMargins(4, 4, 4, 4)
        self.vbox.setSpacing(8)
        self.placeholder = QLabel(
            "No design session yet.\n\nDescribe what you need in the AI design "
            "brief (left) — the agent's parsed targets, feasibility check, every "
            "FDTD iteration it runs, and its verdict will appear here.")
        self.placeholder.setProperty("dim", True)
        self.placeholder.setWordWrap(True)
        self.placeholder.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.vbox.addWidget(self.placeholder)
        self.vbox.addStretch(1)
        outer.addWidget(self.scroll)
        self.scroll.setWidget(self.host)
        self._iter_card = None

    def clear(self) -> None:
        # layout order is [placeholder, card..., stretch]; keep the ends
        while self.vbox.count() > 2:
            item = self.vbox.takeAt(1)
            if item.widget():
                item.widget().deleteLater()
        self._iter_card = None
        self.placeholder.show()

    def _add(self, card: EventCard) -> EventCard:
        self.placeholder.hide()
        self.vbox.insertWidget(self.vbox.count() - 1, card)
        self._scroll_bottom()
        return card

    def _scroll_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def begin_session(self, prompt: str, model: str) -> None:
        self.clear()
        card = self._add(EventCard("Design session", THEME["accent"]))
        card.add_line(f'"{prompt}"')
        card.add_note(f"model: {model}")

    # -- event dispatcher (shapes emitted by agent.session.DesignSession) ----
    def add_event(self, e: dict) -> None:
        kind = e.get("kind")
        if kind == "design":
            card = self._add(EventCard("Brief parsed by AI"))
            card.add_line(f"antenna type: {e.get('antenna_type')}")
            card.add_line(f"center frequency: {e.get('freq_ghz')} GHz")
            card.add_line(f"S11 target: {e.get('target_s11_db')} dB")
            if e.get("target_gain_dBi") is not None:
                card.add_line(f"gain target: {e.get('target_gain_dBi')} dBi")
            if e.get("notes"):
                card.add_note(str(e.get("notes")))
        elif kind == "feasibility":
            ok = bool(e.get("feasible"))
            card = self._add(EventCard(
                "Feasibility check", THEME["green"] if ok else THEME["red"]))
            if ok:
                card.add_line("feasible", THEME["green"], bold=True)
            else:
                for p in e.get("problems") or ["infeasible"]:
                    card.add_line(f"✗ {p}", THEME["red"])
            for n in e.get("notes") or []:
                card.add_note(n)
        elif kind == "iteration":
            self._iter_card = self._add(EventCard(f"Iteration {e.get('iteration')}"))
        elif kind == "tool_call":
            card = self._iter_card or self._add(EventCard("Tool call"))
            card.add_line(f"▶ {e.get('tool')}({fmt_params(e.get('arguments') or {})})")
        elif kind == "simulation_result":
            card = self._iter_card or self._add(EventCard("Result"))
            r = e.get("result") or {}
            line = f"✓ {_result_line(r)}"
            if e.get("is_best"):
                line += "   ★ best so far"
            card.add_line(line, THEME["green"] if e.get("is_best") else None,
                          bold=bool(e.get("is_best")))
            run_dir = r.get("run_dir")
            if run_dir:
                card.add_note(f"run: {Path(str(run_dir)).name}")
        elif kind == "simulation_error":
            card = self._iter_card or self._add(EventCard("Simulation error"))
            card.add_line(f"✗ {e.get('error')}", THEME["red"])
        elif kind == "specs_met":
            r = e.get("result") or {}
            card = self._add(EventCard("Targets met", THEME["green"]))
            card.add_line(f"✓ {_result_line(r)}", THEME["green"], bold=True)
        elif kind == "summary":
            card = self._add(EventCard("Agent summary", THEME["accent"]))
            card.add_html(html.escape(str(e.get("text", ""))).replace("\n", "<br>"))
        elif kind == "final":
            ok, reason = e.get("ok"), e.get("reason")
            card = self._add(EventCard(
                "Session result", THEME["green"] if ok else THEME["amber"]))
            if reason == "specs":
                card.add_line("stopped: targets met", THEME["green"])
            elif reason == "max_iterations":
                card.add_line("stopped: iteration budget used — best run below "
                              "(not claimed as spec-compliant)", THEME["amber"])
            elif reason == "cancelled":
                card.add_line("stopped: cancelled by user — best run so far below",
                              THEME["amber"])
            else:
                card.add_line(f"stopped: {reason}", THEME["amber"])
            best = e.get("best")
            if best:
                card.add_line(f"best: {best.get('antenna_type')} "
                              f"{json.dumps(best.get('parameters') or {})}")
                m = best.get("metrics") or {}
                card.add_line(f"metrics: {_result_line(m)}")
                run_dir = m.get("run_dir")
                if run_dir:
                    card.add_note(f"run: {Path(str(run_dir)).name}")
        elif kind in ("status", "reasoning"):
            msg = e.get("message") or e.get("note") or ""
            if self._iter_card:
                self._iter_card.add_note(f"{kind}: {msg}")
            elif msg:
                self._add(EventCard(kind.capitalize())).add_note(msg)
        elif kind == "error":
            card = self._add(EventCard("Error", THEME["red"]))
            card.add_line(str(e.get("message", "")), THEME["red"])


# ------------------------------------------------- direct simulation form ----
# Starting values for the "override" spinboxes (documented defaults from
# core/knowledge.CURATED + tools.ANTENNA_PARAM_SPECS). Unchecked = auto-size.
DIRECT_DEFAULTS = {
    "patch": {"patch_W": 38.4, "patch_L": 27.7, "sub_er": 4.3, "sub_h": 1.524,
              "sub_W": 60.0, "sub_L": 60.0},
    "dipole": {"length_mm": 57.7, "wire_radius_mm": 0.5},
    "vivaldi": {"stub_R": 6.0, "cross_offset": 6.0, "cavity_y": -60.0},
    "horn": {"aperture_W": 60.0, "aperture_H": 45.0, "flare_length": 50.0},
}


class DirectForm(QGroupBox):
    """Deterministic Product-A form generated from core.runner.PARAM_RANGES.

    Required numeric inputs (frequency / band) are always editable; every other
    parameter is opt-in via its checkbox — unchecked means the facade's
    auto-sizing applies.
    """

    type_changed = Signal(str)

    def __init__(self):
        super().__init__("Direct simulation (no AI)")
        self._rows = {}
        self.type_combo = QComboBox()
        self.type_combo.addItems(sorted(PARAM_RANGES))
        self.type_combo.currentTextChanged.connect(self._rebuild)
        layout = QVBoxLayout(self)
        layout.addWidget(self.type_combo)
        self.form_host = None
        self._rebuild(self.type_combo.currentText())

    def _spin(self, lo: float, hi: float, value: float) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(3)
        s.setSingleStep(max((hi - lo) / 200.0, 10 ** -3))
        s.setValue(value)
        return s

    def _rebuild(self, atype: str) -> None:
        self._rows = {}
        layout = self.layout()
        if self.form_host is not None:
            layout.removeWidget(self.form_host)
            self.form_host.deleteLater()
        self.form_host = QWidget()
        form = QFormLayout(self.form_host)
        ranges = PARAM_RANGES[atype]
        specs = ANTENNA_PARAM_SPECS.get(atype, {})
        defaults = DIRECT_DEFAULTS.get(atype, {})

        freq_keys = [k for k in ranges if k == "freq_ghz" or k.startswith("freq_")]
        for key in freq_keys:
            lo, hi = ranges[key]
            start = 2.4 if (key == "freq_ghz" and lo <= 2.4 <= hi) \
                else round((lo + hi) / 2.0, 3)
            spin = self._spin(lo, hi, start)
            spin.setToolTip(specs.get(key, ""))
            self._rows[key] = (None, spin)
            form.addRow(QLabel(prettify_key(key)), spin)

        for key in sorted(k for k in ranges if k not in freq_keys):
            lo, hi = ranges[key]
            default = defaults.get(key, (lo + hi) / 2.0)
            spin = self._spin(lo, hi, min(max(default, lo), hi))
            spin.setToolTip((specs.get(key, "") + " — leave unchecked for auto").strip())
            spin.setEnabled(False)
            check = QCheckBox(prettify_key(key))
            check.toggled.connect(spin.setEnabled)
            self._rows[key] = (check, spin)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(check)
            h.addWidget(spin, 1)
            form.addRow(row)
        layout.insertWidget(1, self.form_host)
        self.type_changed.emit(atype)

    def antenna_type(self) -> str:
        return self.type_combo.currentText()

    def params(self) -> dict:
        out = {}
        for key, (check, spin) in self._rows.items():
            if check is None or check.isChecked():
                out[key] = spin.value()
        return out


# ------------------------------------------------------------- run list ----
class RunList(QGroupBox):
    """Run history from workspace/runs with a one-line metric summary."""

    selection_changed = Signal(object)  # Path of the selected run dir

    def __init__(self):
        super().__init__("Run history")
        v = QVBoxLayout(self)
        self.listw = QListWidget()
        self.listw.setObjectName("runList")
        self.listw.itemClicked.connect(self._clicked)
        self.open_btn = QPushButton("Open run folder")
        self.open_btn.clicked.connect(self._open_current)
        v.addWidget(self.listw, 1)
        v.addWidget(self.open_btn)
        self._cache = {}

    def _metrics(self, run_dir: Path) -> dict:
        mj = run_dir / "metrics.json"
        try:
            mtime = mj.stat().st_mtime
        except OSError:
            return {}
        hit = self._cache.get(str(run_dir))
        if hit and hit[0] == mtime:
            return hit[1]
        try:
            data = json.loads(mj.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        self._cache[str(run_dir)] = (mtime, data)
        return data

    def _summary(self, run_dir: Path) -> str:
        m = self._metrics(run_dir)
        if not m:
            return "no metrics"
        s11 = m.get("min_s11_dB", m.get("best_s11_dB"))
        gain = m.get("realized_gain_dBi", m.get("realized_gain_dBi_midband"))
        parts = [str(m.get("antenna_type", "?"))]
        if s11 is not None:
            parts.append(f"S11 {s11:.1f} dB")
        if m.get("resonance_ghz") is not None:
            parts.append(f"{m['resonance_ghz']:.2f} GHz")
        if gain is not None:
            parts.append(f"{gain:.1f} dBi")
        return " · ".join(parts)

    def set_runs(self, dirs: list) -> None:
        current = self.current()
        self.listw.clear()
        for d in dirs:
            item = QListWidgetItem(f"{d.name}\n{self._summary(d)}")
            item.setData(Qt.UserRole, str(d))
            self.listw.addItem(item)
            if current and str(d) == str(current):
                self.listw.setCurrentItem(item)

    def current(self):
        item = self.listw.currentItem()
        return Path(item.data(Qt.UserRole)) if item else None

    def select(self, run_dir: Path) -> bool:
        for i in range(self.listw.count()):
            if self.listw.item(i).data(Qt.UserRole) == str(run_dir):
                self.listw.setCurrentRow(i)
                self.selection_changed.emit(run_dir)
                return True
        return False

    def _clicked(self, item):
        self.selection_changed.emit(Path(item.data(Qt.UserRole)))

    def _open_current(self):
        run_dir = self.current()
        if run_dir and run_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(run_dir)))


# --------------------------------------------------------- detail table ----
def prettify_key(k: str) -> str:
    for suf, unit in (("_ghz", " (GHz)"), ("_mm", " (mm)"), ("_mhz", " (MHz)")):
        if k.endswith(suf):
            k = k[: -len(suf)] + unit
            break
    return k.replace("_", " ")


class DetailTable(QTableWidget):
    """Parameters + selected fields of one run (paths and noise excluded)."""

    EXTRA_KEYS = ("runtime_sec", "s11_at_f0_dB", "band_start_ghz", "band_stop_ghz",
                  "vswr_at_res")

    def __init__(self):
        super().__init__(0, 2)
        self.setHorizontalHeaderLabels(["field", "value"])
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.setColumnWidth(0, 200)
        self.setEditTriggers(QTableWidget.NoEditTriggers)
        self.setSelectionMode(QTableWidget.NoSelection)

    def set_metrics(self, metrics: dict) -> None:
        rows = [(prettify_key(k), v) for k, v in (metrics.get("parameters") or {}).items()]
        rows += [(prettify_key(k), metrics[k]) for k in self.EXTRA_KEYS
                 if metrics.get(k) is not None]
        if metrics.get("dimension_note"):
            rows.append(("dimension note", metrics["dimension_note"]))
        self.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            self.setItem(i, 0, QTableWidgetItem(k))
            self.setItem(i, 1, QTableWidgetItem(str(v)))
