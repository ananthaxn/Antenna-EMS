"""The design loop: natural-language spec -> iterative FDTD-verified design.

Mirrors the proven AntennaAI_GUI agent loop (analyze -> feasibility -> iterate
with tools -> track best -> stop on specs), but every simulation goes through
antennaai.core.runner and knowledge comes from antennaai.core.knowledge.
"""
import json
import re

from .. import config
from ..core import feasibility, knowledge, runner
from . import brain as brain_mod
from . import tools as tool_mod

SYSTEM_TEMPLATE = """You are an RF antenna design agent driving openEMS FDTD simulations.

Your only way to get data is calling one of the run_*_simulation tools with NUMERIC
parameters. Never invent simulation results. Never call a tool twice with identical
arguments.

Strategy:
1. Pick starting parameters from the curated prior-campaign results and conventions below.
2. Run one simulation, read the metrics (S11, resonance, gain), and change ONE OR TWO
   parameters at a time toward the targets.
3. When specs are met (S11 {s11} dB{gain_clause}), report a short summary and stop.
4. If a run errors, fix the parameters (ranges are enforced) and continue.

{knowledge}
"""

DESIGN_PARSE_TEMPLATE = """Convert the user's request into JSON only (no prose):
{{"antenna_type": "patch"|"dipole"|"vivaldi"|"horn",
  "freq_ghz": number,
  "target_gain_dBi": number or null,
  "target_s11_db": negative number,
  "notes": "one line"}}
Request: {prompt}
"""


class DesignSession:
    def __init__(self, model: str = config.DEFAULT_MODEL, max_iterations: int = 5,
                 fast_mode: bool = False, on_event=None, should_cancel=None):
        self.model = model
        self.max_iterations = max_iterations
        self.fast_mode = fast_mode
        self.on_event = on_event or (lambda e: None)
        # Polled between iterations (an in-flight FDTD run is never killed
        # mid-solve); when it returns True the loop stops and reports the best
        # run so far, exactly like a max_iterations stop.
        self.should_cancel = should_cancel or (lambda: False)
        self.brain = brain_mod.Brain(model)

    def emit(self, kind: str, **data):
        self.on_event({"kind": kind, **data})

    # -- design parsing ----------------------------------------------------
    def analyze_prompt(self, prompt: str) -> dict:
        """LLM JSON parse with regex fallback; validated against known types."""
        design = {}
        try:
            msg = self.brain.chat(
                [{"role": "user",
                  "content": DESIGN_PARSE_TEMPLATE.format(prompt=prompt)}])
            text = (msg.get("content") or "") if isinstance(msg, dict) else (msg.content or "")
            m = re.search(r"\{.*\}", text, re.S)
            m = m.group(0) if m else None
            if m:
                design = json.loads(m)
        except Exception as exc:
            self.emit("status", message=f"LLM design parse failed ({exc}); using regex fallback")
        if not design.get("antenna_type") or design["antenna_type"] not in runner.PARAM_RANGES:
            fallback = brain_mod.parse_design(prompt)
            fallback = {k: v for k, v in fallback.items() if v is not None}
            design = {**fallback, **{k: v for k, v in design.items() if v is not None}}
        if design.get("antenna_type") not in runner.PARAM_RANGES:
            design["antenna_type"] = "patch"  # safest, fastest default

        def _num(val, default):
            try:
                return float(val)
            except (TypeError, ValueError):
                return default

        design["freq_ghz"] = _num(design.get("freq_ghz"), 2.4)
        design["target_s11_db"] = -abs(_num(design.get("target_s11_db"), -10.0))
        design["target_gain_dBi"] = _num(design.get("target_gain_dBi"), None)
        return design

    # -- main loop -----------------------------------------------------------
    def run(self, prompt: str) -> dict:
        self.emit("status", message="Analyzing request")
        design = self.analyze_prompt(prompt)
        atype = design["antenna_type"]
        target_s11 = float(design.get("target_s11_db", -10.0))
        target_gain = design.get("target_gain_dBi")
        self.emit("design", **design)

        feas = feasibility.check_feasibility(
            atype, float(design["freq_ghz"]), gain_dBi=target_gain, s11_db=target_s11)
        self.emit("feasibility", **feas)
        if not feas["feasible"]:
            self.emit("final", ok=False,
                      message="; ".join(feas["problems"]),
                      best=None)
            return {"ok": False, "reason": "infeasible", "problems": feas["problems"]}

        system = SYSTEM_TEMPLATE.format(
            s11=target_s11,
            gain_clause=f" and gain >= {target_gain} dBi" if target_gain else "",
            knowledge=knowledge.knowledge_context())
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": (
                f"Design a {atype} antenna at {design['freq_ghz']} GHz with "
                f"S11 <= {target_s11} dB"
                + (f" and gain >= {target_gain} dBi" if target_gain else "")
                + f". Request: {prompt}")},
        ]
        tools = tool_mod.tool_defs()
        best, best_score = None, -1e18
        error_streak, last_error = 0, None

        for it in range(1, self.max_iterations + 1):
            if self.should_cancel():
                self.emit("status", message="cancelled by user after the current run")
                return self._finish(best, ok=best is not None, reason="cancelled",
                                    design=design)
            self.emit("iteration", iteration=it)
            try:
                msg = self.brain.chat(messages, tools=tools)
            except Exception as exc:
                self.emit("error", message=f"LLM transport error: {exc}")
                return self._finish(best, ok=False, reason=f"llm_error: {exc}", design=design)

            tool_calls = []
            raw_content = ""
            if isinstance(msg, dict):
                raw_content = msg.get("content") or ""
                tool_calls = msg.get("tool_calls") or []
            else:
                raw_content = msg.content or ""
                tool_calls = list(getattr(msg, "tool_calls", None) or [])

            if not tool_calls:
                recovered = brain_mod.extract_tool_call(raw_content)
                if recovered:
                    tool_calls = [{"function": recovered}]
                    self.emit("reasoning", note="recovered tool call from prose")

            if not tool_calls:
                # No tool call: nudge once, then take over with curated defaults.
                if it < self.max_iterations:
                    messages.append({"role": "assistant", "content": raw_content or "(no tool call)"})
                    messages.append({"role": "user", "content": (
                        "Call one of the run_*_simulation tools now with numeric parameters. "
                        "Start from the curated prior-campaign values in your instructions.")})
                    continue
                preset = next((v for v in knowledge.CURATED.values()
                               if v["antenna_type"] == atype), None)
                args = dict(preset["params"]) if preset else {"freq_ghz": design["freq_ghz"]}
                args.setdefault("freq_ghz", design["freq_ghz"])
                tool_calls = [{"function": {"name": f"run_{atype}_simulation",
                                            "arguments": args}}]
                self.emit("status", message="LLM did not call a tool; using curated defaults")

            stop = False
            honored = tool_calls[:1]  # one FDTD per iteration; extras dropped
            for call in honored:
                fn = call.get("function") or {}
                name = fn.get("name") or fn.get("tool") or f"run_{atype}_simulation"
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                args.setdefault("freq_ghz", design["freq_ghz"])
                args.setdefault("run_tag", f"{atype}_agent_it{it}")
                self.emit("tool_call", tool=name, arguments={k: v for k, v in args.items()})
                result = tool_mod.dispatch_tool(name, args, fast_mode=self.fast_mode)
                if warnings := result.get("warnings"):
                    self.emit("status", message="; ".join(warnings))
                if "error" in result:
                    error_streak = error_streak + 1 if result["error"] == last_error else 1
                    last_error = result["error"]
                    self.emit("simulation_error", error=result["error"])
                else:
                    error_streak, last_error = 0, None
                    sc = tool_mod.score(result)
                    is_best = sc > best_score
                    if is_best:
                        best, best_score = result, sc
                    self.emit("simulation_result", result=result, is_best=is_best)
                    if tool_mod.specs_met(result, target_s11, target_gain):
                        self.emit("specs_met", result=result)
                        stop = True
                messages.append({"role": "assistant",
                                 "content": raw_content or "(tool call)",
                                 "tool_calls": honored})
                messages.append({"role": "user",
                                 "content": ("Tool result:\n"
                                             + tool_mod.format_result_for_llm(result)
                                             + ("\nSpecs met — summarize and stop."
                                                if stop else
                                                "\nIterate: adjust 1-2 numeric parameters toward the targets."))})
            if stop:
                self._emit_summary(messages)
                break
            if error_streak >= 2:
                self.emit("final", ok=False, message=f"Repeated simulation error: {last_error}",
                          best=best)
                return self._finish(best, ok=False, reason=f"repeated_error: {last_error}",
                                    design=design)

        return self._finish(best, ok=best is not None, reason="max_iterations",
                            design=design)

    def _emit_summary(self, messages: list) -> None:
        """Specs met: give the model the closing turn the system prompt asks for."""
        try:
            msg = self.brain.chat(messages)
            text = (msg.get("content") or "") if isinstance(msg, dict) \
                else (getattr(msg, "content", "") or "")
            if text:
                self.emit("summary", text=text)
        except Exception as exc:
            self.emit("status", message=f"summary skipped: {exc}")

    def _finish(self, best, ok: bool, reason: str, design: dict) -> dict:
        summary = None
        if best:
            summary = {
                "antenna_type": best.get("antenna_type"),
                "parameters": best.get("parameters"),
                "metrics": {k: best.get(k) for k in (
                    "min_s11_dB", "best_s11_dB", "resonance_ghz",
                    "realized_gain_dBi", "realized_gain_dBi_midband",
                    "bandwidth_10db_mhz", "run_dir")},
            }
        self.emit("final", ok=ok, reason=reason, best=summary)
        return {"ok": ok, "reason": reason, "design": design, "best": summary}
