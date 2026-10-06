# -*- coding: utf-8 -*-
"""The permanent turn log: one JSONL file per conversation per day.

The owner deleted a chat that looped and every scrap of evidence went
with it (deleting a conversation deletes its messages). This log lives
under ``<data root>\\logs\\turns\\<YYYY-MM-DD>\\<conversation id>.jsonl``
— outside the chat store, never deleted by deleting a chat.

One JSON object per line, written from :mod:`antennaai.agent.runner` (turn
start, every tool call, every guard, turn end) and around every brain
call (prompt size, seconds, timeout, thinking/reply lengths).

Nothing here may ever fail a turn: every write is wrapped, and a log
that cannot be written is silently dropped.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

_SAFE = re.compile(r"[^A-Za-z0-9_.\-]+")

#: how much of any free-text field is worth logging
CAP = 300


def _clean(name: str) -> str:
    return _SAFE.sub("_", str(name or "")).strip("_")[:80] or "unknown"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class TurnLog:
    """Append-only JSONL writer for ONE conversation. Never raises."""

    def __init__(self, conversation_id: str) -> None:
        self.conversation_id = _clean(conversation_id)
        self._path: Path | None = None

    def path_for(self, day: str) -> Path:
        from antennaai.paths import turnlogs_root

        return turnlogs_root() / day / f"{self.conversation_id}.jsonl"

    def event(self, kind: str, **fields) -> None:
        try:
            record = {"ts": _now(), "kind": str(kind)}
            for key, value in fields.items():
                if isinstance(value, str) and len(value) > CAP:
                    value = value[:CAP] + f"…({len(value)} chars)"
                record[key] = value
            line = json.dumps(record, default=str, ensure_ascii=False)
            day = datetime.now().strftime("%Y-%m-%d")
            path = self.path_for(day)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line.replace("\n", " ") + "\n")
            self._path = path
        except Exception:  # noqa: BLE001 — logging must never fail a turn
            pass

    def last_path(self) -> Path | None:
        return self._path


def get(conversation_id: str | None) -> TurnLog | None:
    """A logger for the conversation, or None when there is no id."""
    cid = str(conversation_id or "").strip()
    if not cid:
        return None
    return TurnLog(cid)


def cap(text, limit: int = CAP):
    """A logged-safe short string."""
    if text is None:
        return None
    text = str(text)
    return text if len(text) <= limit else text[:limit] + f"…({len(text)} chars)"
