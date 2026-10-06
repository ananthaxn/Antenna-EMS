"""Generation jobs: one per conversation turn, in LibreChat's resumable
stream protocol (generationProtocolVersion 2).

A job owns an append-only list of stream events. The agent writes to it
from a worker thread; any number of SSE readers replay it from the start
and then follow it live, which is what lets the page be reloaded in the
middle of a turn (the same thing LibreChat's GenerationJobManager does).
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import AsyncIterator

PROTOCOL = 2


def now_ms() -> int:
    return int(time.time() * 1000)


def short_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:21]}"


@dataclass
class PendingAction:
    action_id: str
    tool_call_id: str
    payload: dict
    data: dict = field(default_factory=dict)  # the on_pending_action event data
    event: threading.Event = field(default_factory=threading.Event)
    decision: str | None = None


class Job:
    def __init__(self, conversation_id: str, *, user_message: dict, response_message_id: str,
                 sender: str, model: str, endpoint: str) -> None:
        self.stream_id = conversation_id
        self.conversation_id = conversation_id
        self.created_at = now_ms()
        self.user_message = user_message
        self.response_message_id = response_message_id
        self.sender = sender
        self.model = model
        self.endpoint = endpoint
        self.events: list[dict] = []
        self.done = False
        self.stop_event = threading.Event()
        self.pending: PendingAction | None = None
        self.title_event: dict | None = None
        #: LibreChat's run steps and the content they have built so far
        self.run_steps: list[dict] = []
        self.content: list[dict] = []
        self._lock = threading.Lock()
        self._waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    # ── writing (worker thread) ──────────────────────────────────────

    def emit(self, event: dict) -> None:
        with self._lock:
            self.events.append(event)
            waiters = list(self._waiters)
        for loop, flag in waiters:
            try:
                loop.call_soon_threadsafe(flag.set)
            except RuntimeError:
                pass  # that reader's loop is gone

    def finish(self) -> None:
        self.done = True
        self.emit({"__end__": True})

    # ── reading (SSE) ────────────────────────────────────────────────

    async def follow(self) -> AsyncIterator[dict]:
        loop = asyncio.get_running_loop()
        flag = asyncio.Event()
        with self._lock:
            self._waiters.append((loop, flag))
        index = 0
        try:
            while True:
                with self._lock:
                    batch = self.events[index:]
                    index = len(self.events)
                    flag.clear()
                for event in batch:
                    if event.get("__end__"):
                        return
                    yield event
                try:
                    await asyncio.wait_for(flag.wait(), timeout=15)
                except asyncio.TimeoutError:
                    yield {"__ping__": True}
        finally:
            with self._lock:
                self._waiters = [(lp, f) for lp, f in self._waiters if f is not flag]

    # ── approvals ────────────────────────────────────────────────────

    def ask(self, tool_call_id: str, name: str, arguments: dict, description: str) -> bool:
        """Park the turn on a tool approval; True when the person approves.

        2026-09-27: the wait is BOUNDED. A live approve_part once parked
        ~20 minutes because the approval card never reached the person —
        an unbounded wait turned one missing click into a hung turn. The
        park now gives up after ``ANTENNAAI_CONFIRM_TIMEOUT_S`` (default
        300) and returns False, which the runner reports as an honest "no
        approval arrived" — the person can approve in chat and the model
        retries. A 30 s heartbeat keeps the SSE stream visibly alive
        while parked."""
        action = PendingAction(action_id=str(uuid.uuid4()), tool_call_id=tool_call_id, payload={
            "type": "tool_approval",
            "hook_session_id": self.response_message_id,
            "action_requests": [{"tool_call_id": tool_call_id, "name": name,
                                 "arguments": arguments, "description": description}],
            "review_configs": [{"action_name": name, "tool_call_id": tool_call_id,
                                "allowed_decisions": ["approve", "reject"]}],
        })
        created = now_ms()
        action.data = {
            "actionId": action.action_id, "streamId": self.stream_id,
            "conversationId": self.conversation_id, "runId": "",
            "responseMessageId": self.response_message_id, "payload": action.payload,
            "createdAt": created, "expiresAt": created + 24 * 3600 * 1000,
            "interruptId": uuid.uuid4().hex, "threadId": self.conversation_id}
        self.pending = action
        self.emit({"event": "on_pending_action", "data": action.data})
        import os

        try:
            timeout = float(os.environ.get("ANTENNAAI_CONFIRM_TIMEOUT_S", "300"))
        except ValueError:
            timeout = 300.0
        deadline = time.monotonic() + max(timeout, 1.0)
        last_beat = time.monotonic()
        try:
            while not action.event.wait(0.1):
                if self.stop_event.is_set():
                    return False
                now = time.monotonic()
                if now - last_beat >= 30:
                    last_beat = now
                    self.emit({"event": "on_run_step_delta", "data": {"id": "", "delta": {
                        "type": "tool_calls", "tool_calls": [
                            {"id": tool_call_id, "name": name, "args": str(arguments),
                             "progress": 0.5, "progress_message": (
                                 "still waiting for your approval — say it in "
                                 "the chat to answer instead"), "index": 0,
                             "type": "tool_call_chunk"}]}}})
                if now >= deadline:
                    action.decision = "timeout"
                    return False
            return action.decision == "approve" and not self.stop_event.is_set()
        finally:
            self.pending = None

    def resolve(self, action_id: str, decision: str) -> bool:
        action = self.pending
        if action is None or action.action_id != action_id:
            return False
        action.decision = decision
        action.event.set()
        return True

    def resolve_pending(self, approve: bool) -> bool:
        """Approve/reject whatever question is parked right now."""
        action = self.pending
        if action is None:
            return False
        action.decision = "approve" if approve else "reject"
        action.event.set()
        return True

    def stop(self) -> None:
        self.stop_event.set()
        action = self.pending
        if action is not None:
            action.event.set()

    # ── status (for a reload in the middle of a turn) ────────────────

    def status(self) -> dict:
        if self.done:
            return {"active": False, "generationProtocolVersion": PROTOCOL}
        content = json.loads(json.dumps(self.content))
        out = {
            "active": True, "generationProtocolVersion": PROTOCOL, "streamId": self.stream_id,
            "status": "running", "aggregatedContent": content, "createdAt": self.created_at,
            "elapsedMs": now_ms() - self.created_at,
            "resumeState": {
                "runSteps": list(self.run_steps), "aggregatedContent": content,
                "userMessage": {k: self.user_message.get(k) for k in
                                ("messageId", "parentMessageId", "conversationId", "text")},
                "responseMessageId": self.response_message_id,
                "conversationId": self.conversation_id, "sender": self.sender,
                "model": self.model,
            },
        }
        if self.title_event:
            out["resumeState"]["titleEvent"] = self.title_event
        pending = self.pending
        if pending is not None:
            out["pendingAction"] = pending.data
            out["resumeState"]["pendingAction"] = pending.data
        return out


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(self, job: Job) -> Job:
        with self._lock:
            old = self._jobs.get(job.stream_id)
            if old is not None and not old.done:
                raise RuntimeError("a reply is already being written in this chat")
            self._jobs[job.stream_id] = job
        return job

    def get(self, stream_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(stream_id)

    def active_ids(self) -> list[str]:
        with self._lock:
            return [sid for sid, job in self._jobs.items() if not job.done]
