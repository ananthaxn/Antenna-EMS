"""Antenna Studio's agent turn, spoken as LibreChat stream events.

The agent (``antennaai.agent.runner.run_turn``) reports its work through
callbacks: reasoning, reply text, a tool starting, a tool finishing, and a
yes/no question before anything destructive. :class:`TurnEmitter` turns
each of those into the run-step events LibreChat's client renders
natively, in the order and shape recorded from LibreChat v0.8.8-rc3
itself:

* reasoning  -> a ``message_creation`` step with ``content_type: think``
                and ``on_reasoning_delta`` events;
* reply text -> a ``message_creation`` step with ``content_type: text``
                and ``on_message_delta`` events;
* tool call  -> a ``tool_calls`` step, one ``on_run_step_delta`` with
                the arguments, then ``on_run_step_completed`` with the
                output;
* question   -> ``on_pending_action`` (LibreChat's tool approval card),
                answered through ``POST /api/agents/chat/resume``.

Every step is closed with ``on_run_step_closed``. The content parts are
collected in the same order, so the saved message and the ``final`` event
hold exactly what was shown.
"""

from __future__ import annotations

import json
from typing import Any

from .jobs import Job, now_ms, short_id


def _dumps(value: Any) -> str:
    try:
        return json.dumps(value, default=str)
    except (TypeError, ValueError):
        return str(value)


#: how a tool call written out as text begins
_CALL_OPENERS = ("{", "[", "`", "tool calls", "tool_calls", "tool call", "<tool_call",
                 "function call", "calls:")


def _may_be_call(text: str) -> bool:
    """Could this reply text (so far) be the start of a tool call the
    model wrote out instead of making? Undecided while it is still short."""
    head = text.lstrip().lower()
    if not head:
        return True
    return any(head.startswith(o) or o.startswith(head) for o in _CALL_OPENERS)


class TurnEmitter:
    def __init__(self, job: Job) -> None:
        self.job = job
        self.step: dict | None = None  # the open step
        self.tool_steps: list[dict] = []  # open tool steps, oldest first
        #: text held back because it may be a tool call written as JSON
        self._held: list[str] = []
        self._holding = False
        self._round_text: list[str] = []
        self.text_after_last_tool = ""

    # ── steps ────────────────────────────────────────────────────────

    def _open(self, kind: str, *, tool_call: dict | None = None) -> dict:
        self._close()
        index = len(self.job.content)
        step_id = short_id("step")
        if kind == "tool":
            details = {"type": "tool_calls", "tool_calls": [dict(tool_call or {})]}
            part = {"type": "tool_call", "tool_call": {
                "id": tool_call["id"], "name": tool_call["name"],
                "args": _dumps(tool_call.get("args") or {}), "progress": 0.1}}
            step_type = "tool_calls"
        else:
            details = {"type": "message_creation",
                       "message_creation": {"message_id": short_id("msg"), "content_type": kind}}
            part = {"type": "think", "think": ""} if kind == "think" else {"type": "text", "text": ""}
            step_type = "message_creation"
        step = {"stepIndex": 0, "id": step_id, "type": step_type, "index": index,
                "stepDetails": details, "usage": None, "status": "in_progress",
                "runId": self.job.response_message_id, "created_at": now_ms()}
        self.job.content.append(part)
        self.job.run_steps.append(step)
        self.job.emit({"event": "on_run_step", "data": json.loads(_dumps(step))})
        if kind == "tool":
            self.tool_steps.append(step)
        else:
            self.step = step
        return step

    def _close(self, step: dict | None = None) -> None:
        step = step or self.step
        if step is None or step.get("status") == "completed":
            if step is self.step:
                self.step = None
            return
        closed = now_ms()
        step["status"] = "completed"
        step["completed_at"] = closed
        self.job.emit({"event": "on_run_step_closed", "data": {
            "id": step["id"], "index": step["index"], "type": step["type"],
            "status": "completed", "closed_at": closed, "created_at": step["created_at"],
            "runId": step["runId"], "stepIndex": step["stepIndex"]}})
        if step is self.step:
            self.step = None

    def _kind(self) -> str | None:
        if self.step is None:
            return None
        return self.step["stepDetails"]["message_creation"]["content_type"]

    # ── text and reasoning ───────────────────────────────────────────

    def thinking(self, text: str) -> None:
        if not text:
            return
        if self._kind() != "think":
            self._open("think")
        assert self.step is not None
        self.job.content[self.step["index"]]["think"] += text
        self.job.emit({"event": "on_reasoning_delta", "data": {
            "id": self.step["id"], "delta": {"content": [{"type": "think", "think": text}]}}})

    def _text(self, text: str) -> None:
        if not text:
            return
        if self._kind() != "text":
            self._open("text")
        assert self.step is not None
        self.job.content[self.step["index"]]["text"] += text
        self.text_after_last_tool += text
        self.job.emit({"event": "on_message_delta", "data": {
            "id": self.step["id"], "delta": {"content": [{"type": "text", "text": text}]}}})

    def token(self, text: str) -> None:
        """Reply text. A round whose text starts like a tool call written
        out by the model (JSON, a code fence, or "tool calls: [...]", as
        qwen3.8 does) is held until the round ends: ``reset`` drops it when
        it was a call; ``finish`` shows the parsed reply instead."""
        if not text:
            return
        if not self._round_text and not self._holding:
            if _may_be_call(text) or (not text.strip() and not self._held):
                self._holding = True
        self._round_text.append(text)
        if self._holding:
            self._held.append(text)
            head = "".join(self._held)
            if head.strip() and not _may_be_call(head):
                self._holding = False
                held, self._held = "".join(self._held), []
                self._text(held)
            return
        self._text(text)

    def reset(self) -> None:
        """The round ended in tool calls: held JSON is not a reply."""
        self._held = []
        self._holding = False
        self._round_text = []

    # ── tools ────────────────────────────────────────────────────────

    def tool_start(self, name: str, args: Any) -> None:
        self.reset()
        call_id = short_id("call")
        call = {"name": name, "args": args if isinstance(args, dict) else {}, "id": call_id,
                "type": "tool_call"}
        step = self._open("tool", tool_call=call)
        self.job.emit({"event": "on_run_step_delta", "data": {"id": step["id"], "delta": {
            "type": "tool_calls", "tool_calls": [
                {"name": name, "args": _dumps(call["args"]), "id": call_id, "index": 0,
                 "type": "tool_call_chunk"}]}}})
        self.text_after_last_tool = ""

    def tool_done(self, entry: dict) -> None:
        name = str(entry.get("tool") or "")
        step = next((s for s in self.tool_steps
                     if s["stepDetails"]["tool_calls"][0]["name"] == name
                     and s.get("status") != "completed"), None)
        if step is None:  # a call refused before it ran: show it anyway
            self.tool_start(name, entry.get("args") or {})
            step = self.tool_steps[-1]
        call = step["stepDetails"]["tool_calls"][0]
        if entry.get("ok"):
            output = entry.get("result")
            output = output if isinstance(output, str) else _dumps(output)
        else:
            output = f"Error: {entry.get('error') or 'failed'}"
        tool_call = {"args": _dumps(entry.get("args") or call.get("args") or {}), "name": name,
                     "id": call["id"], "output": output[:20000], "progress": 1}
        self.job.content[step["index"]] = {"type": "tool_call", "tool_call": dict(tool_call)}
        self.job.emit({"event": "on_run_step_completed", "data": {"result": {
            "id": step["id"], "index": 0, "type": "tool_call", "tool_call": tool_call,
            "completed_at": now_ms()}}})
        self._close(step)
        self.tool_steps.remove(step)
        self.text_after_last_tool = ""

    def progress(self, message: str) -> None:
        """Slow-tool progress ("swept 40 of 201 frequency points") into the
        LIVE tool row: the newest open tool step gets the text and moves
        off its 0.1 placeholder, so the person sees the call working
        instead of a silent row (0.6.9). Dropped when no tool is open —
        the runner's own "thinking" events already cover those."""
        step = self.tool_steps[-1] if self.tool_steps else None
        if step is None or not str(message or "").strip():
            return
        call = step["stepDetails"]["tool_calls"][0]
        part = self.job.content[step["index"]].get("tool_call") or {}
        part["progress"] = 0.5
        part["progress_message"] = str(message)
        self.job.emit({"event": "on_run_step_delta", "data": {"id": step["id"], "delta": {
            "type": "tool_calls", "tool_calls": [
                {"id": call["id"], "name": call["name"], "args": call.get("args") or "",
                 "progress": 0.5, "progress_message": str(message), "index": 0,
                 "type": "tool_call_chunk"}]}}})

    def confirm(self, message: str, impact: dict) -> bool:
        step = self.tool_steps[-1] if self.tool_steps else None
        if step is not None:
            call = step["stepDetails"]["tool_calls"][0]
            name, args, call_id = call["name"], call.get("args") or {}, call["id"]
        else:
            name, args, call_id = "confirm", {}, short_id("call")
        description = str(message).strip()
        if impact:
            details = ", ".join(f"{k}: {v}" for k, v in dict(impact).items())
            description += f" ({details})"
        return self.job.ask(call_id, name, args, description)

    # ── end of turn ──────────────────────────────────────────────────

    def finish(self, said: str | None, *, error: bool = False) -> None:
        """Close what is open; make sure the reply the runner settled on
        is shown (a question, a stop notice, a JSON reply that was held)."""
        for step in list(self.tool_steps):  # a stop can leave a tool row open
            self.tool_done({"tool": step["stepDetails"]["tool_calls"][0]["name"], "ok": False,
                            "error": "stopped"})
        said = (said or "").strip()
        shown = self.text_after_last_tool.strip()
        if said and shown and said.startswith(shown):
            # the runner added a note after the streamed reply: show the rest
            self._text(said[len(shown):] if said[len(shown):].startswith("\n")
                       else said[len(shown):])
        elif said and said not in shown:
            if shown:
                self._text("\n\n")
            self._text(said)
        elif not said and not shown and not error and not self.job.content:
            self._text("(no reply)")
        self._close()
