# -*- coding: utf-8 -*-
"""The corrections memory.

Three kinds of memory, each an append-only JSON Lines file a human can
read. Every entry says who, when and why; forgetting APPENDS a
retraction — nothing is ever edited in place or deleted.

  PREFERENCE  per store (quick chats: data_root()/memory/*.jsonl)
              naming and style choices, e.g. "patch names carry the band:
              patch_10p5_aeris".
  RULE        per store (same file), a design rule from the user,
              e.g. "always verify a patch on FR-4 with a fast run before
              a full run". Returned by rules_matching so the agent can
              honour it without being told again.
  FACT        a correction or hard fact from the user or the campaigns,
              e.g. "the USV GCS antenna is a 4x2 dual-slant patch, not a
              single patch". An OVERLAY on the curated knowledge: readers
              show the corrected value labelled "user correction <date>",
              with the previous value next to it and an explicit
              disagreement note where they differ.

Every entry: id, kind, subject, statement, value (structured, optional),
source ("user, conversation <id>"), created_at, retracted. A retraction
is itself an appended record pointing at the id it hides.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _key(text: str) -> str:
    """Normalized comparison key: lowercase, alphanumerics only."""
    return re.sub(r"[^0-9a-z]", "", str(text or "").lower())


class MemoryStore:
    """Append-only JSONL memory: remember/forget/list, with retraction."""

    def __init__(self, path: str | Path, conversation_id: str = "") -> None:
        self.path = Path(path)
        self.conversation_id = str(conversation_id or "")

    # ---------- low level ----------
    def _append(self, record: dict) -> dict:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def _records(self) -> list[dict]:
        if not self.path.is_file():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    # ---------- the API ----------
    def remember(self, kind: str, subject: str, statement: str,
                 value=None, source: str = "user") -> dict:
        """Store one entry and return it.

        ``kind`` is one of: preference, rule, fact.
        """
        rec = {
            "id": uuid.uuid4().hex[:12],
            "kind": str(kind).strip().lower(),
            "subject": str(subject).strip(),
            "statement": str(statement).strip(),
            "value": value,
            "source": f"{source or 'user'}, conversation "
                      f"{self.conversation_id or '?'}",
            "created_at": _now(),
            "retracted": False,
        }
        self._append(rec)
        return rec

    def forget(self, subject: str) -> int:
        """Retract every active entry whose subject matches, by SUBJECT
        (an append-only retraction; nothing is deleted and the entries
        simply stop being active). Returns how many entries were
        retracted — the session's forget tool reports the count."""
        wanted = _key(subject)
        if not wanted:
            return 0
        retracted_ids = {r["retracts"] for r in self._records()
                         if r.get("kind") == "retraction" and r.get("retracts")}
        n = 0
        for rec in self._records():
            if rec.get("kind") == "retraction" or rec.get("retracted"):
                continue
            if rec.get("id") in retracted_ids:
                continue
            if wanted not in _key(rec.get("subject", "")):
                continue
            self._append({
                "id": uuid.uuid4().hex[:12],
                "kind": "retraction",
                "retracts": rec.get("id", ""),
                "subject": rec.get("subject", ""),
                "statement": f"retracted: {rec.get('statement', '')}",
                "source": rec.get("source", "user"),
                "created_at": _now(),
                "retracted": True,
            })
            retracted_ids.add(rec.get("id"))
            n += 1
        return n

    def active(self, kind: str | None = None,
               subject: str | None = None) -> list[dict]:
        """Entries currently in force (never retracted), newest first."""
        retracted = {r["retracts"] for r in self._records()
                     if r.get("kind") == "retraction" and r.get("retracts")}
        out = []
        for rec in self._records():
            if rec.get("kind") == "retraction":
                continue
            if rec.get("id") in retracted or rec.get("retracted"):
                continue
            if kind and rec.get("kind") != kind:
                continue
            if subject and subject.lower() not in \
                    str(rec.get("subject", "")).lower():
                continue
            out.append(rec)
        out.reverse()          # newest first
        return out

    # ---------- structured lookups ----------
    @staticmethod
    def naming_prefix(preferences: list[dict], family: str) -> str | None:
        """A stored naming prefix for this design family, or None.

        A preference qualifies when its value carries a prefix and its
        subject/applies names the family (case-insensitive substring
        either way)."""
        fam = (family or "").strip().lower()
        if not fam:
            return None
        for pref in preferences:
            value = pref.get("value") or {}
            prefix = str(value.get("prefix") or "").strip()
            if not prefix:
                continue
            applies = str(value.get("applies")
                          or pref.get("subject") or "").lower()
            if fam in applies or applies in fam:
                return prefix
        return None

    def facts_for(self, subject: str) -> list[dict]:
        """FACT entries about exactly this subject, newest first.

        Matched on the normalized subject: an entry qualifies when its
        subject contains the query or the query contains the entry's
        subject (alphanumerics only, case-insensitive) — a correction
        saved for "patch_10p5_aeris substrate" never shows on a dipole
        query."""
        wanted = _key(subject)
        if not wanted:
            return []
        out = []
        for rec in self.active(kind="fact"):
            entry_key = _key(rec.get("subject", ""))
            if not entry_key:
                continue
            if wanted in entry_key or entry_key in wanted:
                out.append(rec)
        return out

    def rules_matching(self, text: str) -> list[dict]:
        """RULE entries whose subject or statement mentions any keyword
        of ``text`` (words of 4+ letters), newest first."""
        q_words = [w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
                   if len(w) >= 4]
        out = []
        for rec in self.active(kind="rule"):
            hay = (str(rec.get("subject", "")) + " "
                   + str(rec.get("statement", ""))).lower()
            if not q_words or any(w in hay for w in q_words):
                out.append(rec)
        return out
