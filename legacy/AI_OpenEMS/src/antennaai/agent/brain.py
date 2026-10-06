"""Ollama-backed LLM brain: chat, tool-call normalization, JSON interception.

Ported patterns from the proven Sim/AntennaAI_GUI/agent.py: models sometimes
wrap tool calls in prose or raw JSON; both are intercepted here so the loop
never stalls. Qwen3 <think> blocks are ignored.
"""
import json
import re

import ollama

from .. import config


class Brain:
    def __init__(self, model: str = config.DEFAULT_MODEL):
        self.model = model
        self._client = ollama.Client(host=config.ollama_host())

    def chat(self, messages: list, tools: list | None = None, think: bool = False):
        """Returns the assistant message dict; raises on transport errors."""
        kwargs = dict(model=self.model, messages=messages)
        if tools:
            kwargs["tools"] = tools
        try:
            kwargs["think"] = think
            resp = self._client.chat(**kwargs)
        except TypeError:  # older ollama client without `think`
            kwargs.pop("think", None)
            resp = self._client.chat(**kwargs)
        return resp.message

    def list_models(self) -> list:
        try:
            return [m.model for m in self._client.list().models]
        except Exception:
            return []


TOOL_NAME_RX = re.compile(r"\"(run_\w+_simulation)\"")
NUM_RX = re.compile(r"[-+]?\d*\.?\d+")

# Preference order when the configured default is not pulled: bigger/qwen3-class
# models first (tool calling matters more than raw speed for the design loop),
# then anything else. Embedding models are excluded.
_MODEL_PREFERS = ("qwen3-coder", "qwen3", "qwen2.5", "coder", "llama", "gemma", "mistral")
_MODEL_AVOID = ("embed", "clip", "bert", "rerank", "nomic")


def pick_model(installed: list, requested: str | None = None) -> tuple:
    """Choose the model to run with. Returns (model, note).

    `requested` (or DEFAULT_MODEL) wins if actually installed; otherwise the
    best available local model is substituted and the note says so — never a
    silent swap. Returns (requested, "") when nothing is installed, letting the
    caller surface the real transport error instead.
    """
    want = requested or config.DEFAULT_MODEL
    names = [m for m in installed or [] if isinstance(m, str)]
    if not names:
        return want, ""
    if want in names:
        return want, ""
    candidates = [m for m in names
                  if not any(a in m.lower() for a in _MODEL_AVOID)]
    for pref in _MODEL_PREFERS:
        for m in candidates:
            if m.lower().startswith(pref):
                return m, f"{want} is not pulled; using local {m}"
    if candidates:
        return candidates[0], f"{want} is not pulled; using local {candidates[0]}"
    return names[0], f"{want} is not pulled; using local {names[0]}"


def _balanced_json(text: str, open_idx: int) -> str | None:
    """Return the brace-balanced JSON object starting at open_idx, or None."""
    depth = 0
    in_str = False
    esc = False
    for i in range(open_idx, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx:i + 1]
    return None


def extract_tool_call(text: str) -> dict | None:
    """Best-effort recovery of a tool call embedded in LLM prose.

    Accepts {"tool": "run_patch_simulation", "arguments": {...}} and
    {"name": ..., "parameters"/"arguments": {...}} shapes, including nested
    argument objects (found by brace-balancing around the tool name).
    """
    if not text:
        return None
    for m in TOOL_NAME_RX.finditer(text):
        open_idx = text.rfind("{", 0, m.start())
        if open_idx < 0:
            continue
        candidate = _balanced_json(text, open_idx)
        if candidate is None:
            continue
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        name = obj.get("tool") or obj.get("name")
        args = obj.get("arguments") or obj.get("parameters") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if isinstance(name, str) and name.startswith("run_") and isinstance(args, dict):
            return {"name": name, "arguments": args}
    return None


def parse_design(prompt: str) -> dict:
    """Regex fallback for design extraction (used when the LLM's JSON parse fails)."""
    design = {"antenna_type": None, "freq_ghz": None,
              "target_gain_dBi": None, "target_s11_db": -10.0}
    low = prompt.lower()
    for atype, keys in {
        "patch": ("patch", "microstrip"),
        "dipole": ("dipole", "monopole", "collinear"),
        "vivaldi": ("vivaldi", "tapered slot", "uwb"),
        "horn": ("horn",),
    }.items():
        if any(k in low for k in keys):
            design["antenna_type"] = atype
            break
    freqs = re.findall(r"(\d+(?:\.\d+)?)\s*(?:ghz|g_hz|g hz)", low)
    if freqs:
        design["freq_ghz"] = float(freqs[0])
    g = re.search(r"(\d+(?:\.\d+)?)\s*dbi", low)
    if g:
        design["target_gain_dBi"] = float(g.group(1))
    s = re.search(r"s11\s*(?:<=|below|better than|of)?\s*(-\d+(?:\.\d+)?)\s*d?b", low)
    if s:
        design["target_s11_db"] = float(s.group(1))
    return design
