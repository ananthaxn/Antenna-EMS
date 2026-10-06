# -*- coding: utf-8 -*-
"""A Brain that speaks the OpenAI chat-completions shape.

Everything that is not Ollama serves this API: LM Studio, llama.cpp's
server, vLLM, LocalAI, Jan, OpenRouter, DeepSeek, OpenAI itself. One
client therefore covers every backend the studio can reach except
Ollama, which keeps its own native client.

It is deliberately the same contract as :class:`antennaai.agent.brain.Brain`
— ``available()`` and ``plan(messages) -> BrainReply`` — so the runner
neither knows nor cares which one it is holding.

Secrets: the key is held in memory for the life of the process and sent
only in the Authorization header of requests to its own ``base_url``.
It is never written to a design, a log line, or an error message; the
error text below deliberately reports the status code and the endpoint,
never the header.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from antennaai.agent.brain import SYSTEM_PROMPT, TOOL_SPECS, BrainReply
from antennaai.agent.session import ToolCall

_TIMEOUT_S = 300


class ApiBrain:
    """Chat-completions planner over any OpenAI-compatible endpoint."""

    def __init__(self, model: str, base_url: str, api_key: str = "",
                 label: str = "API", timeout_s: int = _TIMEOUT_S) -> None:
        self.model = model
        self.label = label
        self.base_url = base_url.rstrip("/")
        self._key = api_key or ""
        self.timeout_s = timeout_s

    # ---- transport -------------------------------------------------

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        return headers

    def _post(self, path: str, payload: dict) -> dict:
        url = f"{self.base_url}{path}"
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:  # noqa: BLE001
                pass
            raise RuntimeError(
                f"{self.label} refused the request ({exc.code}) at {url}"
                + (f": {detail}" if detail else "")) from exc
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"{self.label} unreachable at {url}: {exc}") from exc

    # ---- Brain contract --------------------------------------------

    def available(self) -> bool:
        try:
            req = urllib.request.Request(
                f"{self.base_url}/v1/models", headers=self._headers(), method="GET")
            with urllib.request.urlopen(req, timeout=8) as resp:
                resp.read(1)
            return bool(self.model)
        except Exception:  # noqa: BLE001
            return False

    def plan(self, messages: list[dict]) -> BrainReply:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
            "tools": TOOL_SPECS,
            "temperature": 0,
            "stream": False,
        }
        try:
            data = self._post("/v1/chat/completions", payload)
        except RuntimeError:
            # some servers reject an unknown "tools" field: retry plain,
            # and the strict-JSON fallback below then carries the plan
            payload.pop("tools", None)
            data = self._post("/v1/chat/completions", payload)

        choices = data.get("choices") or []
        message = (choices[0].get("message") if choices else {}) or {}
        calls = self._tool_calls(message)
        if calls:
            return BrainReply(calls=calls)
        text = (message.get("content") or "").strip()
        from antennaai.agent.brain import Brain

        fallback = Brain._parse_json_reply(text)
        if fallback is not None:
            return fallback
        return BrainReply(said=text or "(no reply)")

    @staticmethod
    def _tool_calls(message: dict) -> list[ToolCall]:
        from antennaai.agent.brain import _loads_lenient

        out: list[ToolCall] = []
        for entry in message.get("tool_calls") or []:
            fn = (entry or {}).get("function") or {}
            name = fn.get("name") or ""
            if not name:
                continue
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = _loads_lenient(args) or {}
            out.append(ToolCall(name=str(name), args=dict(args)))
        return out
