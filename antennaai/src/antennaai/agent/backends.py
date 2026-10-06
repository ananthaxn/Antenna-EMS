# -*- coding: utf-8 -*-
"""Find a model to talk to, wherever it happens to live.

The studio used to look in exactly one place — Ollama on
``localhost:11434`` — and, finding nothing, report "AI is offline" with
no idea what to do about it. That is a poor answer for a machine that
may well be running LM Studio, a llama.cpp server, vLLM, or that has a
paid API subscription sitting unused.

So there are two kinds of backend here:

* **local** — an HTTP server on this machine. Ollama speaks its own
  ``/api/chat``; almost everything else (LM Studio, llama.cpp's server,
  vLLM, text-generation-webui, LocalAI) speaks the OpenAI
  ``/v1/chat/completions`` shape. Both are probed, on their usual
  ports, in parallel, with a short timeout so a dead port costs nothing.
* **remote** — any OpenAI-compatible endpoint with an API key. The key
  is read from the environment or from a file the user owns
  (``ai.json`` in the user's config directory, mode 0600 where the OS
  allows it) and is never logged, never sent anywhere but the endpoint
  it belongs to, and never written into a design or a report.

``discover()`` returns everything it found, so the UI can say what it
looked for rather than shrugging.
"""

from __future__ import annotations

import json
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

PROBE_TIMEOUT_S = 1.5

#: (label, base URL, kind). Ports are each project's documented default.
LOCAL_CANDIDATES: tuple[tuple[str, str, str], ...] = (
    ("Ollama", "http://127.0.0.1:11434", "ollama"),
    ("LM Studio", "http://127.0.0.1:1234", "openai"),
    ("llama.cpp server", "http://127.0.0.1:8080", "openai"),
    ("vLLM / OpenAI-compatible", "http://127.0.0.1:8000", "openai"),
    ("text-generation-webui", "http://127.0.0.1:5000", "openai"),
    ("LocalAI", "http://127.0.0.1:8081", "openai"),
    ("Jan", "http://127.0.0.1:1337", "openai"),
)

#: Model families for driving tools, best first. Family membership is a
#: substring match on the lowercased model name, so a tag like
#: "qwen3-coder:30b" hits the "qwen3-coder" family. The coder and
#: tool-tuned variants are listed BEFORE their base family for that
#: reason.
MODEL_PREFERENCE: tuple[str, ...] = (
    "qwen3-coder", "qwen3", "qwen3.5", "qwen2.5-coder", "qwen2.5",
    "llama-3", "gemma", "mistral",
)

#: Variants that cannot drive a tool loop even when their name matches
#: a preferred family.
_MODEL_EXCLUDE = ("embed", "whisper", "guard", "rerank", "vl", "vision")

#: Nothing ranked is installed? Still ask Ollama for this tag — the
#: error the user sees is then "model not pulled", which names the fix.
FALLBACK_BRAIN_MODEL = "qwen3:8b"


@dataclass
class Backend:
    """One reachable place to send a chat completion."""

    label: str
    base_url: str
    kind: str                      # "ollama" | "openai"
    models: list[str] = field(default_factory=list)
    api_key: str = ""
    note: str = ""

    @property
    def is_remote(self) -> bool:
        host = self.base_url.split("//", 1)[-1].split("/", 1)[0]
        return not host.startswith(("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))

    def describe(self) -> str:
        where = "remote" if self.is_remote else "local"
        return f"{self.label} ({where}, {len(self.models)} model(s))"


# ── configuration the user owns ────────────────────────────────────


def config_path() -> Path:
    """Where ai.json lives: the USER's config directory, never the repo.

    An API key written into a repository was one `git add` away from
    being committed; ``antennaai.paths.ai_config_path()`` puts the file
    in the user's own config directory on every platform.
    """
    from antennaai.paths import ai_config_path

    return ai_config_path()


def load_config() -> dict:
    """Saved endpoint settings. Never raises; a broken file is ignored."""
    try:
        raw = config_path().read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 — absent or malformed is simply "unset"
        return {}


def save_config(base_url: str, model: str, api_key: str = "",
                kind: str = "openai", label: str = "Custom endpoint") -> Path:
    """Write the endpoint settings, readable only by this user.

    The key lives in the user's own config directory, not in the repo
    and not in any design file, so it cannot be committed or shared by
    accident.
    """
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"base_url": base_url.strip().rstrip("/"), "model": model.strip(),
               "kind": kind, "label": label}
    if api_key.strip():
        payload["api_key"] = api_key.strip()
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass       # Windows/ACL: the user's own profile directory already limits it
    return path


def _env_key(base_url: str) -> str:
    """An API key from the environment, matched to the endpoint."""
    host = base_url.lower()
    ordered = ["ANTENNAAI_API_KEY"]
    if "openai" in host:
        ordered.append("OPENAI_API_KEY")
    if "deepseek" in host:
        ordered.append("DEEPSEEK_API_KEY")
    if "anthropic" in host:
        ordered.append("ANTHROPIC_API_KEY")
    if "openrouter" in host:
        ordered.append("OPENROUTER_API_KEY")
    ordered += ["OPENAI_API_KEY"]
    for name in ordered:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


# ── probing ────────────────────────────────────────────────────────


def _get_json(url: str, timeout: float, api_key: str = "") -> dict | None:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 — a closed port is the normal case
        return None


def probe(label: str, base_url: str, kind: str, api_key: str = "",
          timeout: float = PROBE_TIMEOUT_S) -> Backend | None:
    """Ask one endpoint what models it serves. None if it is not there."""
    base = base_url.rstrip("/")
    if kind == "ollama":
        data = _get_json(f"{base}/api/tags", timeout)
        if not data:
            return None
        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        return Backend(label, base, "ollama", models)
    data = _get_json(f"{base}/v1/models", timeout, api_key)
    if data is None:
        data = _get_json(f"{base}/models", timeout, api_key)
    if data is None:
        return None
    entries = data.get("data") if isinstance(data, dict) else None
    models = []
    for entry in entries or []:
        name = entry.get("id") if isinstance(entry, dict) else None
        if name:
            models.append(str(name))
    return Backend(label, base, "openai", models)


def discover(include_remote: bool = True,
             timeout: float = PROBE_TIMEOUT_S) -> list[Backend]:
    """Every backend reachable right now, best first.

    Local servers are probed together, so seven closed ports still cost
    one timeout rather than seven.
    """
    found: list[Backend] = []
    with ThreadPoolExecutor(max_workers=len(LOCAL_CANDIDATES)) as pool:
        futures = [pool.submit(probe, label, url, kind, "", timeout)
                   for label, url, kind in LOCAL_CANDIDATES]
        for future in futures:
            try:
                backend = future.result()
            except Exception:  # noqa: BLE001
                backend = None
            if backend is not None and backend.models:
                found.append(backend)

    if include_remote:
        saved = load_config()
        base = str(saved.get("base_url") or os.environ.get("ANTENNAAI_API_BASE", "")).strip()
        if base:
            key = str(saved.get("api_key") or "") or _env_key(base)
            backend = probe(str(saved.get("label") or "Configured endpoint"),
                            base, str(saved.get("kind") or "openai"), key,
                            timeout=max(timeout, 4.0))
            if backend is not None:
                backend.api_key = key
                wanted = str(saved.get("model") or "").strip()
                if wanted:
                    # a listing endpoint may not enumerate; trust the setting
                    if wanted not in backend.models:
                        backend.models.insert(0, wanted)
                found.insert(0, backend)
            else:
                found.append(Backend(
                    str(saved.get("label") or "Configured endpoint"), base,
                    str(saved.get("kind") or "openai"), [], key,
                    note="configured but did not answer"))
    return found


def preferred_local_model(installed: list[str] | tuple[str, ...] | None = None) -> str:
    """The best installed model for the chat agent.

    ``ANTENNAAI_LOCAL_MODEL`` overrides everything (that is the manual
    switch). Otherwise MODEL_PREFERENCE decides by family; an unknown
    model that is installed beats nothing at all — and the substitution
    is never silent: the UI shows the backend label and the model name
    actually in use.
    """
    forced = os.environ.get("ANTENNAAI_LOCAL_MODEL", "").strip()
    if forced:
        return forced
    have = [m for m in (installed or []) if m]
    if not have:
        return FALLBACK_BRAIN_MODEL
    # an exact tag hit beats every fuzzy family match
    for wanted in MODEL_PREFERENCE:
        if wanted in have:
            return wanted
    lowered = {m: m.lower() for m in have}

    def drivable(name: str) -> bool:
        low = lowered[name]
        return not any(bad in low for bad in _MODEL_EXCLUDE)

    for needle in MODEL_PREFERENCE:
        for name in have:
            if needle in lowered[name] and drivable(name):
                return name
    # nothing ranked is installed: prefer any tools-capable qwen, else
    # the first model the server lists
    for name in have:
        if lowered[name].startswith("qwen") and drivable(name):
            return name
    return have[0]


def preferred_model(backend: Backend) -> str:
    """The best model this backend serves for driving tools."""
    saved = load_config()
    forced = os.environ.get("ANTENNAAI_LOCAL_MODEL", "").strip()
    if forced and forced in backend.models:
        return forced
    if backend.is_remote:
        wanted = str(saved.get("model") or "").strip()
        if wanted:
            return wanted
    if backend.kind == "ollama":
        return preferred_local_model(backend.models)
    # an OpenAI-shaped server: prefer an instruct/tool-capable name
    ranked = MODEL_PREFERENCE + ("deepseek", "gpt-4", "gpt-5")
    for needle in ranked:
        for name in backend.models:
            low = name.lower()
            if needle in low and not any(bad in low for bad in _MODEL_EXCLUDE):
                return name
    return backend.models[0] if backend.models else ""


def make_brain(backend: Backend, model: str = ""):
    """A Brain bound to *backend*, whichever protocol it speaks."""
    from antennaai.agent.brain import Brain

    name = model or preferred_model(backend)
    if backend.kind == "ollama":
        return Brain(name, host=backend.base_url)
    from antennaai.agent.apibrain import ApiBrain

    return ApiBrain(name, base_url=backend.base_url, api_key=backend.api_key,
                    label=backend.label)


def connect_best():
    """(brain, backend) for the best backend available, or (None, None)."""
    for backend in discover():
        if not backend.models:
            continue
        try:
            brain = make_brain(backend)
        except Exception:  # noqa: BLE001 — try the next one
            continue
        if brain is not None and brain.available():
            return brain, backend
    return None, None
