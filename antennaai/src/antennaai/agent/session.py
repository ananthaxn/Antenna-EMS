"""EditDesignSession: the tool facade the model drives — one design per chat.

Mirrors the Fanout EditSession skeleton: an explicit tool allowlist, a
confirm gate on destructive actions, per-turn undo snapshots, and honest
errors returned as data. The domain is antennas: parameters, targets, and
real openEMS FDTD runs instead of schematic edits.
"""

from __future__ import annotations

import json
import math
import re
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..core.design import Design, DesignError, DesignManager, default_score
from ..core import feasibility as feas
from ..core import knowledge
from ..core import runner as sim_runner
from ..sim import render
from .memory import MemoryStore

C0 = 299_792_458.0


class ConfirmationRequired(Exception):
    """A gated tool was called without the person's confirmation. A question, not a failure."""

    def __init__(self, tool: str, call_args: dict, impact: str):
        super().__init__(f"{tool} needs the user's confirmation")
        self.tool = tool
        self.call_args = call_args
        self.impact = impact


class ToolError(Exception):
    """A tool failed. Turned into data the model can read and act on."""


@dataclass
class ToolCall:
    name: str
    args: dict = field(default_factory=dict)


@dataclass
class TurnResult:
    said: str = ""
    calls: list = field(default_factory=list)
    changed: bool = False
    stopped: bool = False
    awaiting_user: bool = False
    skipped_calls: int = 0


READ_ONLY_TOOLS = [
    "get_design", "list_runs", "get_run", "compare_runs", "list_presets",
    "feasibility_check", "sizing_estimate", "suggest_params", "search_knowledge",
    "list_documents", "read_document", "list_memory", "render_view",
    "link_budget", "export_design",
]
DESIGN_CHANGING = [
    "set_type", "set_param", "set_params", "set_target", "apply_preset",
    "set_notes", "run_simulation", "run_sweep",
]
MEMORY_TOOLS = ["remember", "forget", "list_memory"]
USER_TOOLS = ["ask_user"]
GATED_TOOLS = ["delete_run", "delete_all_runs"]

TOOL_NAMES = sorted(set(READ_ONLY_TOOLS + DESIGN_CHANGING + MEMORY_TOOLS + USER_TOOLS + GATED_TOOLS))

CONFIRM_GATED = set(GATED_TOOLS)

# First-cut defaults when a design switches family. Sizing (patch W/L, dipole
# length) is computed inside the builders when left out.
DEFAULT_PARAMS = {
    "patch": {"freq_ghz": 10.5, "sub_er": 2.2, "sub_h": 1.575},
    "dipole": {"freq_ghz": 2.35},
    "vivaldi": {"stub_R": 6.0, "cross_offset": 6.0, "cavity_y": -40.0,
                "freq_start_ghz": 1.5, "freq_stop_ghz": 6.5},
    "horn": {"freq_ghz": 24.0, "aperture_W": 60.0, "aperture_H": 45.0, "flare_length": 50.0},
}

_METRIC_S11 = ("min_s11_dB", "best_s11_dB", "s11_min_db")
_METRIC_GAIN = ("realized_gain_dBi", "realized_gain_dBi_midband", "gain_dbih")
_METRIC_RES = ("resonance_ghz", "best_s11_freq_ghz")
_METRIC_VSWR = ("vswr", "vswr_at_res", "vswr_min")
_METRIC_BW = ("bandwidth_10db_mhz", "bandwidth_mhz")


def metric(metrics: dict, names: tuple):
    """Read a metric under any of its historical key names."""
    if not metrics:
        return None
    for n in names:
        v = metrics.get(n)
        if v is not None:
            return v
    return None


def _fmt(v, nd=2, suffix=""):
    if v is None:
        return "?"
    try:
        return f"{float(v):.{nd}f}{suffix}"
    except (TypeError, ValueError):
        return str(v)


def design_brief(session: "EditDesignSession") -> str:
    """The state text injected at the start of every turn."""
    d = session.design
    lines = [f"DESIGN: {d.name}  (type: {d.type})"]
    lines.append("params: " + (json.dumps(d.params) if d.params else "{} (builder defaults apply)"))
    t = d.target or {}
    if t:
        lines.append("target: " + json.dumps(t))
    else:
        lines.append("target: not set")
    if d.runs:
        lines.append(f"runs recorded: {len(d.runs)}; most recent:")
        for run in d.runs[-3:]:
            m = run.get("metrics", {})
            lines.append(
                "  - {tag} [{profile}] res={res} GHz S11={s11} dB gain={gain} dBi VSWR={vswr}".format(
                    tag=run.get("tag"), profile=run.get("profile", "fast"),
                    res=_fmt(metric(m, _METRIC_RES), 3),
                    s11=_fmt(metric(m, _METRIC_S11), 1),
                    gain=_fmt(metric(m, _METRIC_GAIN), 1),
                    vswr=_fmt(metric(m, _METRIC_VSWR)),
                )
            )
        best = d.best_run()
        if best:
            lines.append(f"  best by score: {best.get('tag')}")
    else:
        lines.append("runs recorded: none yet")
    if d.notes:
        lines.append("notes: " + " | ".join(d.notes[-5:]))
    if session.recent_documents:
        lines.append("documents attached this conversation: " + ", ".join(session.recent_documents[-8:]))
    rules = session.list_memory_rules()
    if rules:
        lines.append("standing rules from memory: " + " | ".join(rules[:5]))
    lines.append(
        "Workflow: set_target/set_params (or apply_preset) -> feasibility_check -> "
        "run_simulation(profile='fast') -> read metrics -> adjust one or two params -> "
        "run again. Full profile is the final confirmation run only."
    )
    return "\n".join(lines)


class EditDesignSession:
    """One design, one chat. All model-facing antenna work goes through call()."""

    def __init__(self, design: Design, manager: DesignManager | None = None):
        self.design = design
        self.manager = manager
        self.project_id = None
        self.recent_documents: list[str] = []
        self._progress_cb = None
        self._turn_snapshot: Path | None = None
        self._turn_open = False
        self.turn_start = 0.0

    # -- turn lifecycle ---------------------------------------------------------

    def begin_turn(self) -> None:
        self._turn_open = True
        self._turn_snapshot = None
        self.turn_start = time.time()

    def end_turn(self) -> None:
        self._turn_open = False

    def set_progress_cb(self, fn) -> None:
        self._progress_cb = fn

    def _progress(self, msg: str) -> None:
        if self._progress_cb:
            try:
                self._progress_cb(msg)
            except Exception:
                pass

    def note_documents(self, names: list[str]) -> None:
        for n in names:
            if n not in self.recent_documents:
                self.recent_documents.append(n)

    # -- mutation plumbing ------------------------------------------------------

    def _mutated(self) -> None:
        """Persist after a mutation. The PRE-mutation snapshot (undo) is
        taken in call() before the tool runs, once per turn."""
        self.design.save()

    def render(self) -> Path:
        self.design.bump_render_version()
        self.design.save()
        return render.render_design(self.design)

    def undo_turn(self) -> str:
        """Restore the state as it was before this turn's first mutation."""
        hdir = self.design.dir / "history"
        snaps = sorted(hdir.glob("*.json")) if hdir.is_dir() else []
        if not snaps:
            return "nothing to undo: no earlier snapshot in this design's history"
        latest = snaps[-1]
        try:
            self.design.meta = json.loads(latest.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            raise ToolError(f"undo failed: snapshot {latest.name} unreadable ({exc})") from exc
        self.design.save()
        self.render()
        return f"undid the last turn: restored {latest.name}"

    # -- dispatch ----------------------------------------------------------------

    def call(self, call: ToolCall):
        """Execute one tool call. Tool errors are data (ToolError), never turn-fatal."""
        name = call.name
        if name not in TOOL_NAMES:
            raise ToolError(f"unknown tool '{name}'. Available: {', '.join(TOOL_NAMES)}")
        args = dict(call.args or {})
        confirmed = bool(args.pop("confirmed", False))
        if name in CONFIRM_GATED and not confirmed:
            raise ConfirmationRequired(name, args, self._impact_of(name, args))
        if name in DESIGN_CHANGING and self._turn_open and self._turn_snapshot is None:
            # capture the PRE-mutation state: undo_turn restores this
            self._turn_snapshot = self.design.snapshot()
        fn = getattr(self, name, None)
        if fn is None:
            raise ToolError(f"tool '{name}' is listed but not implemented")
        try:
            result = fn(**args)
        except (DesignError, ToolError):
            raise
        except ConfirmationRequired:
            raise
        except TypeError as exc:
            hint = f" check the argument names for {name}."
            raise ToolError(f"{name} rejected its arguments: {exc}.{hint}") from exc
        except Exception as exc:
            traceback.print_exc()
            raise ToolError(f"{name} failed: {type(exc).__name__}: {exc}") from exc
        if name in DESIGN_CHANGING:
            self._mutated()
        return result

    def _impact_of(self, name: str, args: dict) -> str:
        if name == "delete_run":
            tag = args.get("tag", "?")
            n = len(self.design.runs)
            return f"permanently removes run '{tag}' from {self.design.name}'s ledger (1 of {n} records; files move to trash)."
        if name == "delete_all_runs":
            return f"removes ALL {len(self.design.runs)} run records from {self.design.name} (files move to trash)."
        return f"{name} is destructive."

    # ================================================================ read tools

    def get_design(self) -> dict:
        d = self.design
        runs = [
            {
                "tag": r.get("tag"),
                "time": r.get("time"),
                "profile": r.get("profile"),
                "resonance_ghz": metric(r.get("metrics", {}), _METRIC_RES),
                "s11_min_db": metric(r.get("metrics", {}), _METRIC_S11),
                "gain_dbih": metric(r.get("metrics", {}), _METRIC_GAIN),
                "vswr": metric(r.get("metrics", {}), _METRIC_VSWR),
            }
            for r in d.runs[-10:]
        ]
        best = d.best_run()
        return {
            "name": d.name, "type": d.type, "params": dict(d.params),
            "target": dict(d.target), "runs_recorded": len(d.runs),
            "recent_runs": runs, "best_run": best.get("tag") if best else None,
            "notes": list(d.notes)[-5:], "brief": design_brief(self),
        }

    def list_runs(self, limit: int = 10) -> str:
        if not self.design.runs:
            return "no runs recorded yet — set parameters and call run_simulation"
        rows = ["tag                       profile  res GHz   S11 dB   gain dBi  VSWR   score"]
        for r in list(reversed(self.design.runs))[: max(1, limit)]:
            m = r.get("metrics", {})
            s = default_score(r)
            rows.append(
                "{tag:<25} {p:<8} {res:>8} {s11:>8} {gain:>9} {vswr:>6} {sc:>6}".format(
                    tag=str(r.get("tag"))[:25], p=r.get("profile", "fast"),
                    res=_fmt(metric(m, _METRIC_RES), 3), s11=_fmt(metric(m, _METRIC_S11), 1),
                    gain=_fmt(metric(m, _METRIC_GAIN), 1), vswr=_fmt(metric(m, _METRIC_VSWR)),
                    sc=_fmt(s, 1),
                )
            )
        return "\n".join(rows)

    def get_run(self, tag: str) -> dict:
        run = self.design.find_run(str(tag))
        if run is None:
            known = ", ".join(r.get("tag", "?") for r in self.design.runs[-8:]) or "none"
            raise ToolError(f"no run tagged '{tag}' in this design. Known tags: {known}")
        out = dict(run)
        rdir = self.design.dir / "runs" / str(tag)
        out["artifacts"] = sorted(p.name for p in rdir.iterdir()) if rdir.is_dir() else []
        return out

    def compare_runs(self, tags: list | None = None, last_n: int = 5) -> str:
        runs = self.design.runs
        if tags:
            wanted = [str(t) for t in tags]
            runs = [r for r in runs if r.get("tag") in wanted]
            missing = set(wanted) - {r.get("tag") for r in runs}
            if missing:
                raise ToolError(f"unknown run tag(s): {', '.join(sorted(missing))}")
        else:
            runs = runs[-max(1, last_n):]
        if not runs:
            return "no runs to compare yet"
        header = "tag                       res GHz   S11 dB   gain dBi  VSWR   BW MHz   score"
        rows = [header]
        for r in runs:
            m = r.get("metrics", {})
            rows.append(
                "{tag:<25} {res:>8} {s11:>8} {gain:>9} {vswr:>6} {bw:>8} {sc:>6}".format(
                    tag=str(r.get("tag"))[:25],
                    res=_fmt(metric(m, _METRIC_RES), 3), s11=_fmt(metric(m, _METRIC_S11), 1),
                    gain=_fmt(metric(m, _METRIC_GAIN), 1), vswr=_fmt(metric(m, _METRIC_VSWR)),
                    bw=_fmt(metric(m, _METRIC_BW), 0), sc=_fmt(default_score(r), 1),
                )
            )
        best = self.design.best_run()
        if best:
            rows.append(f"best by score: {best.get('tag')}")
        rows.append("score = gain_dBi - 2 dB per dB the S11 minimum sits above -15 dB")
        return "\n".join(rows)

    def list_presets(self) -> dict:
        return {
            name: {"type": k["antenna_type"], "params": k["params"],
                   "band_ghz": k.get("band_ghz"), "notes": k["notes"], "source": k["source"]}
            for name, k in knowledge.CURATED.items()
        }

    def feasibility_check(self) -> dict:
        d = self.design
        t = d.target or {}
        freq = t.get("freq_ghz") or d.params.get("freq_ghz")
        if freq is None and d.type == "vivaldi":
            freq = (d.params.get("freq_start_ghz", 1.5) + d.params.get("freq_stop_ghz", 6.5)) / 2
        if freq is None:
            raise ToolError("no frequency known: set_target(freq_ghz=...) or set freq in params first")
        return feas.check_feasibility(
            d.type, float(freq),
            gain_dBi=t.get("gain_dbih"), s11_db=t.get("s11_db"),
            aperture_W_mm=d.params.get("aperture_W"), aperture_H_mm=d.params.get("aperture_H"),
        )

    def sizing_estimate(self) -> dict:
        """Analytic first-cut dimensions (no solver). Good for sanity, not truth."""
        d = self.design
        t = d.target or {}
        freq = t.get("freq_ghz") or d.params.get("freq_ghz")
        if freq is None:
            raise ToolError("no frequency known: set_target(freq_ghz=...) or set freq in params first")
        f = float(freq)
        lam_mm = C0 / (f * 1e9) * 1e3
        out: dict = {"freq_ghz": f, "lambda_mm": round(lam_mm, 2)}
        if d.type == "patch":
            er = float(d.params.get("sub_er", 2.2) or 2.2)
            h = float(d.params.get("sub_h", 1.575) or 1.575)
            # Bahl & Trivedi
            w = C0 / (2 * f * 1e9) * math.sqrt(2 / (er + 1)) * 1e3
            e_eff = (er + 1) / 2 + ((er - 1) / 2) * (1 + 12 * h / w) ** -0.5
            dL = 0.412 * h * (e_eff + 0.3) * (w / h + 0.264) / ((e_eff - 0.258) * (w / h + 0.8))
            l_eff = C0 / (2 * f * 1e9 * math.sqrt(e_eff)) * 1e3
            out.update(patch_W_mm=round(w, 2), patch_L_mm=round(l_eff - 2 * dL, 2),
                       er_eff=round(e_eff, 3), note="builder applies the same sizing when patch_W/L are omitted")
        elif d.type == "dipole":
            out.update(dipole_length_mm=round(0.47 * lam_mm, 2),
                       note="0.47*lambda; thin rods resonate slightly shorter")
        elif d.type == "vivaldi":
            out.update(board_class="90x150 mm FR-4 golden or 180x200 mm RT5880",
                       lowest_band_mm=round(300.0 / float(d.params.get("freq_stop_ghz", 6.5) or 6.5), 1),
                       note="aperture should be ~1.5-2 wavelengths at the lowest frequency")
        elif d.type == "horn":
            aw = float(d.params.get("aperture_W", 60) or 60)
            ah = float(d.params.get("aperture_H", 45) or 45)
            g = 10 * math.log10(4 * math.pi * (0.5 * aw * ah * 1e-6) / (lam_mm * 1e-3) ** 2)
            out.update(aperture_gain_dbih=round(g, 1), wr42_band="18-26 GHz")
        return out

    def suggest_params(self) -> dict:
        """Best curated starting point for this design's type and target frequency."""
        d = self.design
        t = d.target or {}
        freq = t.get("freq_ghz") or d.params.get("freq_ghz")
        cands = [(name, k) for name, k in knowledge.CURATED.items()
                 if k["antenna_type"] == d.type]
        if freq:
            def _closeness(item):
                k = item[1]
                pf = k["params"].get("freq_ghz")
                band = k.get("band_ghz")
                if pf is not None:
                    return abs(math.log10(pf / freq))
                if band and band[0] <= freq <= band[1]:
                    return 0.0
                return 3.0
            cands.sort(key=_closeness)
        if not cands:
            return {"suggestion": DEFAULT_PARAMS.get(d.type, {}), "basis": "no curated preset for this type; builder defaults"}
        name, k = cands[0]
        return {
            "preset": name, "suggestion": dict(k["params"]), "basis": k["notes"],
            "source": k["source"],
            "apply_with": f'apply_preset(name="{name}") then run_simulation(profile="fast")',
        }

    def search_knowledge(self, query: str = "") -> str:
        text = knowledge.knowledge_context()
        if query:
            words = [w for w in re.split(r"\W+", query.lower()) if len(w) > 2]
            hits = [
                line for line in text.splitlines()
                if any(w in line.lower() for w in words)
            ]
            if hits:
                return "\n".join(hits)[:4000]
            return f"no knowledge lines match {query!r}; full context is available via search_knowledge()"
        return text[:4000]

    # -- documents ----------------------------------------------------------------

    def list_documents(self) -> list:
        docs_dir = self._documents_dir()
        out = list(self.recent_documents)
        if docs_dir.is_dir():
            out.extend(sorted(p.name for p in docs_dir.iterdir() if p.is_file()))
        seen, uniq = set(), []
        for n in out:
            if n not in seen:
                seen.add(n)
                uniq.append(n)
        return uniq

    def _documents_dir(self) -> Path:
        from .. import paths
        if not self.project_id:
            return paths.data_root() / "quick" / "documents"
        return paths.projects_root() / self.project_id / "documents"

    def read_document(self, name: str, query: str | None = None) -> str:
        safe = Path(name).name
        path = self._documents_dir() / safe
        if not path.is_file():
            raise ToolError(f"no document named '{safe}'. Attached: {', '.join(self.list_documents()) or 'none'}")
        suffix = path.suffix.lower()
        if suffix in {".pdf", ".png", ".jpg", ".jpeg", ".zip", ".step", ".stp", ".stl"}:
            raise ToolError(f"'{safe}' is binary ({suffix}); text extraction is not available for it yet")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise ToolError(f"could not read '{safe}': {exc}") from exc
        if query:
            words = [w for w in re.split(r"\W+", query.lower()) if len(w) > 2]
            lines = [ln for ln in text.splitlines() if any(w in ln.lower() for w in words)]
            if lines:
                text = "\n".join(lines)
        return text[:6000]

    # -- memory ---------------------------------------------------------------------

    def _memory_stores(self) -> list[MemoryStore]:
        from .. import paths
        stores = [MemoryStore(paths.data_root() / "memory")]
        if self.project_id:
            stores.append(MemoryStore(paths.projects_root() / self.project_id / "memory"))
        else:
            stores.append(MemoryStore(self.design.dir / "memory"))
        return stores

    def remember(self, kind: str, subject: str, statement: str) -> str:
        if kind not in ("preference", "rule", "fact"):
            raise ToolError("kind must be one of: preference, rule, fact")
        self._memory_stores()[-1].remember(kind, subject, statement)
        return f"remembered [{kind}] {subject}: {statement}"

    def forget(self, subject: str) -> str:
        n = 0
        for store in self._memory_stores():
            n += store.forget(subject)
        return f"retracted {n} memory record(s) for '{subject}'" if n else f"nothing remembered about '{subject}'"

    def list_memory(self) -> list:
        out = []
        for store in self._memory_stores():
            out.extend(store.active())
        return out

    def list_memory_rules(self) -> list:
        return [r.get("statement", "") for r in self.list_memory() if r.get("kind") == "rule"]

    # -- user interaction ----------------------------------------------------------

    def ask_user(self, question: str, choices: list | None = None) -> dict:
        payload = {"awaiting_user": True, "question": question}
        if choices:
            payload["choices"] = [str(c) for c in choices][:6]
        return payload

    # -- rendering ------------------------------------------------------------------

    def render_view(self) -> str:
        path = self.render()
        return f"rendered current build to {path}"

    # -- physics extras ---------------------------------------------------------------

    def link_budget(self, freq_ghz: float, distance_km: float, tx_power_dbm: float = 20.0,
                    tx_gain_dbih: float = 2.0, rx_gain_dbih: float = 2.0,
                    rx_sensitivity_dbm: float = -99.0, extra_losses_db: float = 0.0) -> dict:
        f = float(freq_ghz); dist = float(distance_km)
        if f <= 0 or dist <= 0:
            raise ToolError("freq_ghz and distance_km must be positive")
        # FSPL(dB) = 20log10(d_km) + 20log10(f_GHz) + 92.45
        fspl = 20 * math.log10(dist) + 20 * math.log10(f) + 92.45
        prx = tx_power_dbm + float(tx_gain_dbih) + float(rx_gain_dbih) - fspl - float(extra_losses_db)
        margin = prx - float(rx_sensitivity_dbm)
        return {
            "fspl_db": round(fspl, 1), "received_dbm": round(prx, 1),
            "sensitivity_dbm": float(rx_sensitivity_dbm), "margin_db": round(margin, 1),
            "verdict": "link closes" if margin >= 0 else "link does NOT close",
            "note": "free-space; real links need fade margin (USV campaign used +6.2 dB @ 1 km as passable)",
        }

    def export_design(self) -> dict:
        d = self.design
        best = d.best_run()
        out = {"design_json": str(d.meta_path), "preview_svg": str(d.preview_dir / "design.svg")}
        if best:
            tag = best.get("tag")
            rdir = d.dir / "runs" / str(tag)
            out["best_run"] = {
                "tag": tag, "dir": str(rdir),
                "antenna_xml": str(rdir / "antenna.xml"),
                "s11_png": str(rdir / "s11.png"), "pattern_png": str(rdir / "pattern.png"),
            }
        return out

    # ================================================================ changing tools

    def set_type(self, antenna_type: str) -> str:
        at = str(antenna_type).lower().strip()
        if at not in sim_runner.PARAM_RANGES:
            raise ToolError(f"unknown antenna type '{antenna_type}'. Supported: {sorted(sim_runner.PARAM_RANGES)}")
        old = self.design.type
        self.design.type = at
        self.design.params.clear()
        self.design.params.update(DEFAULT_PARAMS[at])
        self.design.notes.append(f"switched type {old} -> {at} (params reset to family defaults)")
        return (f"design '{self.design.name}' is now a {at}. Params reset to: "
                f"{json.dumps(self.design.params)}. Adjust with set_param/set_params, then run_simulation.")

    def set_param(self, name: str, value) -> str:
        return self.set_params({str(name): value})

    def set_params(self, params: dict) -> str:
        if not isinstance(params, dict) or not params:
            raise ToolError("params must be a non-empty object of {name: value}")
        clean, errors, warnings = sim_runner.validate_params(self.design.type, params)
        if errors:
            raise ToolError("; ".join(errors))
        self.design.params.update(clean)
        msg = f"params now: {json.dumps(self.design.params)}"
        if warnings:
            msg += " | " + "; ".join(warnings)
        return msg

    def set_target(self, freq_ghz: float | None = None, gain_dbih: float | None = None,
                   s11_db: float | None = None) -> str:
        target = self.design.target
        if freq_ghz is not None:
            target["freq_ghz"] = float(freq_ghz)
        if gain_dbih is not None:
            target["gain_dbih"] = float(gain_dbih)
        if s11_db is not None:
            target["s11_db"] = float(s11_db)
        if not target:
            raise ToolError("nothing given: pass freq_ghz and optionally gain_dbih / s11_db")
        note = self.feasibility_check()
        bits = [f"target now: {json.dumps(target)}"]
        if note.get("problems"):
            bits.append("FEASIBILITY PROBLEMS: " + "; ".join(note["problems"]))
        elif note.get("notes"):
            bits.append("feasibility: " + "; ".join(note["notes"][:2]))
        return " | ".join(bits)

    def apply_preset(self, name: str) -> str:
        wanted = str(name).strip()
        hit = None
        for pname in knowledge.CURATED:
            if pname == wanted or pname.startswith(wanted):
                hit = pname
                break
        if hit is None:
            raise ToolError(f"no preset named '{name}'. Available: {', '.join(knowledge.CURATED)}")
        k = knowledge.CURATED[hit]
        self.design.type = k["antenna_type"]
        self.design.params.update(k["params"])
        self.design.notes.append(f"applied preset {hit} (source: {k['source']})")
        return (f"applied preset '{hit}': {k['notes']}. params now "
                f"{json.dumps(self.design.params)}. Ready for run_simulation(profile='fast').")

    def set_notes(self, text: str) -> str:
        text = str(text).strip()
        if not text:
            raise ToolError("note text is empty")
        self.design.notes.append(text[:500])
        if len(self.design.notes) > 50:
            self.design.notes[:] = self.design.notes[-50:]
        return f"noted: {text[:120]}"

    # -- the real work ------------------------------------------------------------------

    def run_simulation(self, profile: str = "fast", run_tag: str | None = None,
                       note: str | None = None) -> dict:
        d = self.design
        profile = str(profile).lower().strip()
        if profile not in ("fast", "full"):
            raise ToolError("profile must be 'fast' (coarse mesh, seconds-minutes) or 'full' (production mesh)")
        params = dict(d.params)
        if params.get("freq_ghz") is None and d.type != "vivaldi":
            raise ToolError("no freq_ghz in params: set_target(freq_ghz=...) or set_param('freq_ghz', ...) first")
        if not sim_runner.required_keys_satisfied(d.type, params):
            raise ToolError("vivaldi needs freq_stop_ghz > freq_start_ghz in params")
        # feasibility gate: hard physics problems need the person's explicit OK
        t = d.target or {}
        freq = t.get("freq_ghz") or params.get("freq_ghz")
        if freq is not None and not bool((note or "").lower().startswith("override")):
            check = feas.check_feasibility(
                d.type, float(freq), gain_dBi=t.get("gain_dbih"), s11_db=t.get("s11_db"),
                aperture_W_mm=params.get("aperture_W"), aperture_H_mm=params.get("aperture_H"),
            )
            if not check["feasible"]:
                raise ToolError("infeasible target — " + "; ".join(check["problems"]) +
                                " (call again with note='override ...' to run anyway)")
        seq = len(d.runs) + 1
        tag = str(run_tag).strip() if run_tag else f"{d.name}_it{seq}"
        self._progress(f"building geometry + mesh for {d.type} ({profile} profile)...")
        config.PUBLISH_DIR_OVERRIDE = d.dir / "runs"
        try:
            result = sim_runner.run_antenna(d.type, params, fast_mode=(profile == "fast"))
        finally:
            config.PUBLISH_DIR_OVERRIDE = None
        self._progress("solver finished; extracting metrics")
        if result.get("error"):
            raise ToolError(f"simulation failed: {result['error']}")
        metrics_src = result.get("metrics", result)
        record = {
            "tag": Path(result.get("run_dir", tag)).name,
            "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "profile": profile,
            "params": dict(result.get("parameters", params)),
            "metrics": {
                "resonance_ghz": metric(metrics_src, _METRIC_RES),
                "min_s11_dB": metric(metrics_src, _METRIC_S11),
                "realized_gain_dBi": metric(metrics_src, _METRIC_GAIN),
                "vswr": metric(metrics_src, _METRIC_VSWR),
                "bandwidth_10db_mhz": metric(metrics_src, _METRIC_BW),
            },
            "plots": result.get("plots", {}),
            "run_dir": result.get("run_dir"),
            "raw_data_dir": result.get("raw_data_dir"),
            "runtime_sec": result.get("runtime_sec"),
            "warnings": result.get("warnings", []),
        }
        d.record_run(record)
        self._mutated()
        self.render()
        # attainment summary
        bits = [
            f"run {record['tag']} ({profile}): resonance {record['metrics']['resonance_ghz']} GHz, "
            f"S11 min {record['metrics']['min_s11_dB']} dB, "
            f"realized gain {record['metrics']['realized_gain_dBi']} dBi, "
            f"VSWR {record['metrics']['vswr']}"
        ]
        tgt_s11 = t.get("s11_db", -10.0)
        s11v = record["metrics"]["min_s11_dB"]
        if s11v is not None and tgt_s11 is not None:
            try:
                bits.append("meets the S11 target" if float(s11v) <= float(tgt_s11)
                            else f"MISSes the S11 target ({tgt_s11} dB)")
            except (TypeError, ValueError):
                pass
        tgt_gain = t.get("gain_dbih")
        gainv = record["metrics"]["realized_gain_dBi"]
        if gainv is not None and tgt_gain is not None:
            try:
                bits.append("meets the gain target" if float(gainv) >= float(tgt_gain)
                            else f"MISSes the gain target ({tgt_gain} dBi)")
            except (TypeError, ValueError):
                pass
        record["summary"] = "; ".join(bits)
        out = dict(record)
        out["what_happened"] = "; ".join(bits)
        return out

    def run_sweep(self, param: str, values: list, profile: str = "fast") -> str:
        pname = str(param).strip()
        ranges = sim_runner.PARAM_RANGES.get(self.design.type, {})
        if pname not in ranges:
            raise ToolError(f"'{pname}' is not a {self.design.type} parameter. Valid: {sorted(ranges)}")
        vals = list(values)[:5]
        if len(vals) < 2:
            raise ToolError("sweep needs 2-5 values")
        clean, errors, _ = sim_runner.validate_params(self.design.type, {pname: vals[0]})
        if errors:
            raise ToolError(errors[0])
        rows = []
        original = dict(self.design.params)
        try:
            for v in vals:
                self.design.params[pname] = float(v)
                try:
                    rec = self.run_simulation(profile=profile)
                    m = rec.get("metrics", {})
                    rows.append(f"{pname}={v:g}: res={_fmt(metric(m, _METRIC_RES), 3)} GHz, "
                                f"S11={_fmt(metric(m, _METRIC_S11), 1)} dB, "
                                f"gain={_fmt(metric(m, _METRIC_GAIN), 1)} dBi, "
                                f"tag={rec.get('tag')}")
                except ToolError as exc:
                    rows.append(f"{pname}={v:g}: FAILED ({exc})")
        finally:
            self.design.params.update(original)
            self._mutated()
        best = self.design.best_run()
        tail = f"best by score so far: {best.get('tag')}" if best else ""
        return f"sweep of {pname} over {vals} ({profile}):\n" + "\n".join(rows) + ("\n" + tail if tail else "")

    # -- gated destructive tools ------------------------------------------------------------

    def delete_run(self, tag: str) -> str:
        run = self.design.delete_run(str(tag))
        self._mutated()
        self.render()
        return f"deleted run '{run.get('tag')}' (files moved to trash). Runs left: {len(self.design.runs)}"

    def delete_all_runs(self) -> str:
        n = len(self.design.runs)
        for r in list(self.design.runs):
            self.design.delete_run(r.get("tag", ""))
        self._mutated()
        self.render()
        return f"deleted all {n} run records (files moved to trash)"
