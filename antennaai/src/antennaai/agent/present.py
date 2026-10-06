"""Tool result -> plain sentence, fed back to the model as ready-made evidence."""

from __future__ import annotations

from .session import ToolCall, metric, _METRIC_RES, _METRIC_S11, _METRIC_GAIN

_ONE_LINERS = {
    "get_design": "showed the design state",
    "list_runs": "listed the run ledger",
    "get_run": "pulled one run's details",
    "compare_runs": "compared runs",
    "list_presets": "listed curated presets",
    "feasibility_check": "checked physics feasibility",
    "sizing_estimate": "estimated dimensions analytically",
    "suggest_params": "suggested a starting parameter set",
    "search_knowledge": "searched campaign knowledge",
    "list_documents": "listed attached documents",
    "read_document": "read a document",
    "remember": "saved to memory",
    "forget": "retracted memory",
    "list_memory": "listed memory",
    "ask_user": "asked the person a question",
    "render_view": "re-rendered the build view",
    "link_budget": "computed a link budget",
    "export_design": "collected export paths",
    "set_type": "changed the antenna family",
    "set_param": "set a parameter",
    "set_params": "updated parameters",
    "set_target": "updated the target",
    "apply_preset": "applied a curated preset",
    "set_notes": "added a note",
    "run_simulation": "ran a real FDTD simulation",
    "run_sweep": "ran a parameter sweep",
    "delete_run": "deleted a run",
    "delete_all_runs": "deleted all runs",
}


def _shorten(value, cap: int = 300) -> str:
    if isinstance(value, str):
        text = value
    else:
        try:
            text = str(value)
        except Exception:
            text = "<unprintable>"
    return text if len(text) <= cap else text[: cap - 1] + "…"


def describe(call: ToolCall, result) -> str:
    """One ready-made sentence the model may reuse verbatim when reporting."""
    base = _ONE_LINERS.get(call.name, f"ran {call.name}")
    if call.name == "run_simulation" and isinstance(result, dict):
        what = result.get("what_happened") or base
        return f"{what} (view refreshed on the panel)."
    if call.name in {"set_param", "set_params", "set_type", "apply_preset", "set_target"} and isinstance(result, str):
        return result
    if call.name == "ask_user" and isinstance(result, dict):
        return f"asked the person: {result.get('question', '')}"
    if call.name == "run_sweep":
        return _shorten(result, 500)
    return f"{base}: {_shorten(result, 220)}"
