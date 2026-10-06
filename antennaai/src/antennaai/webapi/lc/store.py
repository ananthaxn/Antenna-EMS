"""Storage for the LibreChat web app (v0.5).

LibreChat's client speaks in conversations, messages (a tree through
``parentMessageId``), files, bookmarks (tags) and prompt groups. These
tables hold them in LibreChat's own shape, in the same SQLite file as the
rest of Antenna Studio's state, so a project row, its designs and its
documents are shared with everything else in Antenna Studio.

Every table is prefixed ``lc_`` and created on first use. The store is
built on top of a collaborator (Antenna Studio's own state store, passed
in by the app module) that must provide:

* ``root: Path``                — the state folder (uploads go to ``_files``)
* ``_connect() -> Connection``  — the shared sqlite connection factory
* ``get_project(id)`` / ``list_projects()`` — for slug translation
* a ``meta`` key/value table in the same database

Nothing in the pre-existing tables is changed.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

#: what a client-supplied upload id may contain (it becomes part of a path)
_SAFE_FILE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")

NO_PARENT = "00000000-0000-0000-0000-000000000000"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS lc_conversations (
    conversation_id TEXT PRIMARY KEY,
    title           TEXT NOT NULL DEFAULT 'New Chat',
    project_id      TEXT,
    design_name     TEXT,
    endpoint        TEXT,
    endpoint_type   TEXT,
    model           TEXT,
    tags            TEXT NOT NULL DEFAULT '[]',
    is_archived     INTEGER NOT NULL DEFAULT 0,
    pinned          INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lc_conversations_updated
    ON lc_conversations(updated_at);
CREATE TABLE IF NOT EXISTS lc_messages (
    message_id         TEXT PRIMARY KEY,
    conversation_id    TEXT NOT NULL,
    parent_message_id  TEXT NOT NULL,
    is_created_by_user INTEGER NOT NULL,
    sender             TEXT NOT NULL DEFAULT '',
    text               TEXT NOT NULL DEFAULT '',
    content            TEXT,
    files              TEXT,
    model              TEXT,
    endpoint           TEXT,
    error              INTEGER NOT NULL DEFAULT 0,
    unfinished         INTEGER NOT NULL DEFAULT 0,
    feedback           TEXT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lc_messages_conversation
    ON lc_messages(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS lc_files (
    file_id         TEXT PRIMARY KEY,
    filename        TEXT NOT NULL,
    stored_path     TEXT NOT NULL,
    type            TEXT NOT NULL DEFAULT '',
    bytes           INTEGER NOT NULL DEFAULT 0,
    conversation_id TEXT,
    project_id      TEXT,
    document_id     TEXT,
    inbox_path      TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lc_tags (
    tag         TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    position    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lc_prompt_groups (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    category      TEXT NOT NULL DEFAULT '',
    command       TEXT,
    oneliner      TEXT NOT NULL DEFAULT '',
    production_id TEXT,
    uses          INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lc_prompts (
    id         TEXT PRIMARY KEY,
    group_id   TEXT NOT NULL,
    prompt     TEXT NOT NULL,
    type       TEXT NOT NULL DEFAULT 'text',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

#: the prompts a fresh library starts with
DEFAULT_PROMPTS = (
    ("patch10", "patch10",
     "Design a 10.5 GHz patch on RT5880 (er 2.2, h 1.575 mm), fast sim, "
     "verify S11 below -10 dB"),
    ("vivaldi", "vivaldi",
     "Apply the vivaldi_2to6_golden preset and run a fast simulation"),
    ("check", "check",
     "Compare the recent runs and tell me how far we are from the target"),
)


def now_iso() -> str:
    """LibreChat's timestamp form: UTC, milliseconds, trailing Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _loads(value: str | None, default: Any) -> Any:
    if value in (None, ""):
        return default
    try:
        return json.loads(value)
    except ValueError:
        return default


def project_oid(project_id: str | None) -> str | None:
    """LibreChat's client only accepts 24-hex (MongoDB ObjectId) project ids;
    Antenna Studio's project ids are readable slugs. Each slug gets a stable
    24-hex id derived from it, and the API translates in both directions."""
    if not project_id:
        return None
    import hashlib

    return hashlib.sha1(f"antennaai-project:{project_id}".encode()).hexdigest()[:24]


class LCStore:
    """LibreChat-shaped rows on top of Antenna Studio's state store."""

    def project_slug(self, project_ref: str | None) -> str | None:
        """A project id as either LibreChat (24-hex) or Antenna Studio
        (slug) gives it."""
        if not project_ref:
            return None
        if self.projects.get_project(project_ref) is not None:
            return project_ref
        for project in self.projects.list_projects():
            if project_oid(project["id"]) == project_ref:
                return project["id"]
        return None

    def __init__(self, projects: Any) -> None:
        self.projects = projects
        self.files_root = projects.root / "_files"
        conn = self._connect()
        try:
            conn.executescript(_SCHEMA)
            # 0.6.1: what reading an attached file gave (see webapi intake)
            columns = {r[1] for r in conn.execute("PRAGMA table_info(lc_files)")}
            if "intake" not in columns:
                try:
                    conn.execute("ALTER TABLE lc_files ADD COLUMN intake TEXT")
                except sqlite3.OperationalError as exc:  # another process added it
                    if "duplicate column" not in str(exc):
                        raise
            self._seed_prompts(conn)
            conn.commit()
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        return self.projects._connect()  # noqa: SLF001 — same file, same pragmas

    # ── conversations ────────────────────────────────────────────────

    def _convo_row(self, row: sqlite3.Row) -> dict:
        project_id = row["project_id"]
        return {
            "_id": row["conversation_id"],
            "conversationId": row["conversation_id"],
            "title": row["title"],
            "user": "local",
            "endpoint": row["endpoint"],
            "endpointType": row["endpoint_type"],
            "model": row["model"],
            "chatProjectId": project_oid(project_id),
            "designName": row["design_name"],
            "tags": _loads(row["tags"], []),
            "isArchived": bool(row["is_archived"]),
            "pinned": bool(row["pinned"]),
            "isTemporary": False,
            "files": [],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def get_conversation(self, conversation_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM lc_conversations WHERE conversation_id = ?",
                               (conversation_id,)).fetchone()
            return self._convo_row(row) if row is not None else None
        finally:
            conn.close()

    def ensure_conversation(self, conversation_id: str, *, project_id: str | None = None,
                            design_name: str | None = None, endpoint: str | None = None,
                            endpoint_type: str | None = None, model: str | None = None,
                            title: str = "New Chat") -> dict:
        now = now_iso()
        conn = self._connect()
        try:
            conn.execute(
                "INSERT INTO lc_conversations (conversation_id, title, project_id, design_name,"
                " endpoint, endpoint_type, model, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(conversation_id) DO UPDATE SET"
                "  endpoint = COALESCE(excluded.endpoint, endpoint),"
                "  endpoint_type = COALESCE(excluded.endpoint_type, endpoint_type),"
                "  model = COALESCE(excluded.model, model),"
                "  updated_at = excluded.updated_at",
                (conversation_id, title, project_id, design_name, endpoint, endpoint_type,
                 model, now, now))
            conn.commit()
        finally:
            conn.close()
        return self.get_conversation(conversation_id)  # type: ignore[return-value]

    def update_conversation(self, conversation_id: str, **fields: Any) -> dict | None:
        columns = {"title": "title", "project_id": "project_id", "design_name": "design_name",
                   "model": "model", "endpoint": "endpoint", "is_archived": "is_archived",
                   "pinned": "pinned", "tags": "tags"}
        sets, values = [], []
        for key, value in fields.items():
            if key not in columns:
                continue
            if key == "tags":
                value = json.dumps(list(value or []))
            if key in ("is_archived", "pinned"):
                value = 1 if value else 0
            sets.append(f"{columns[key]} = ?")
            values.append(value)
        if not sets:
            return self.get_conversation(conversation_id)
        sets.append("updated_at = ?")
        values.append(now_iso())
        conn = self._connect()
        try:
            conn.execute(f"UPDATE lc_conversations SET {', '.join(sets)} WHERE conversation_id = ?",
                         (*values, conversation_id))
            conn.commit()
        finally:
            conn.close()
        return self.get_conversation(conversation_id)

    def touch_conversation(self, conversation_id: str) -> None:
        conn = self._connect()
        try:
            conn.execute("UPDATE lc_conversations SET updated_at = ? WHERE conversation_id = ?",
                         (now_iso(), conversation_id))
            conn.commit()
        finally:
            conn.close()

    def list_conversations(self, *, project_id: str | None = None, archived: bool = False,
                           pinned: bool | None = None, tags: list[str] | None = None,
                           search: str | None = None, order: str = "updated_at",
                           direction: str = "desc", limit: int = 25,
                           cursor: str | None = None) -> tuple[list[dict], str | None]:
        order_col = {"updatedAt": "updated_at", "createdAt": "created_at", "title": "title"}.get(
            order, "updated_at")
        desc = direction != "asc"
        where = ["is_archived = ?"]
        values: list[Any] = [1 if archived else 0]
        if project_id:
            where.append("project_id = ?")
            values.append(project_id)
        if pinned is not None:
            where.append("pinned = ?")
            values.append(1 if pinned else 0)
        if search:
            where.append("(title LIKE ? OR conversation_id IN (SELECT conversation_id FROM"
                         " lc_messages WHERE text LIKE ? OR content LIKE ?))")
            like = f"%{search}%"
            values += [like, like, like]
        offset = int(cursor) if cursor and cursor.isdigit() else 0
        conn = self._connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM lc_conversations WHERE {' AND '.join(where)}"
                f" ORDER BY {order_col} {'DESC' if desc else 'ASC'}", values).fetchall()
        finally:
            conn.close()
        convos = [self._convo_row(r) for r in rows]
        if tags:
            convos = [c for c in convos if set(tags) & set(c["tags"])]
        page = convos[offset:offset + limit]
        nxt = str(offset + limit) if offset + limit < len(convos) else None
        return page, nxt

    def delete_conversation(self, conversation_id: str) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM lc_conversations WHERE conversation_id = ?",
                               (conversation_id,))
            conn.execute("DELETE FROM lc_messages WHERE conversation_id = ?", (conversation_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def project_stats(self, project_id: str) -> dict:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS n, MAX(updated_at) AS last FROM lc_conversations"
                " WHERE project_id = ? AND is_archived = 0", (project_id,)).fetchone()
            last_id = conn.execute(
                "SELECT conversation_id FROM lc_conversations WHERE project_id = ?"
                " ORDER BY updated_at DESC LIMIT 1", (project_id,)).fetchone()
            return {"conversationCount": int(row["n"] or 0),
                    "lastConversationAt": row["last"],
                    "lastConversationId": last_id["conversation_id"] if last_id else None}
        finally:
            conn.close()

    def unassign_project(self, project_id: str) -> None:
        conn = self._connect()
        try:
            conn.execute("UPDATE lc_conversations SET project_id = NULL WHERE project_id = ?",
                         (project_id,))
            conn.commit()
        finally:
            conn.close()

    # ── messages ─────────────────────────────────────────────────────

    def _message_row(self, row: sqlite3.Row) -> dict:
        msg: dict[str, Any] = {
            "messageId": row["message_id"],
            "conversationId": row["conversation_id"],
            "parentMessageId": row["parent_message_id"],
            "isCreatedByUser": bool(row["is_created_by_user"]),
            "sender": row["sender"],
            "text": row["text"],
            "model": row["model"],
            "endpoint": row["endpoint"],
            "error": bool(row["error"]),
            "unfinished": bool(row["unfinished"]),
            "isTemporary": False,
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
        content = _loads(row["content"], None)
        if content is not None:
            msg["content"] = content
        files = _loads(row["files"], None)
        if files:
            msg["files"] = files
        feedback = _loads(row["feedback"], None)
        if feedback:
            msg["feedback"] = feedback
        if not msg["isCreatedByUser"]:
            msg["attachments"] = []
        return msg

    def save_message(self, message: dict) -> dict:
        """Insert or replace one message given in LibreChat's shape."""
        now = now_iso()
        conn = self._connect()
        try:
            existing = conn.execute("SELECT created_at FROM lc_messages WHERE message_id = ?",
                                    (message["messageId"],)).fetchone()
            created = existing["created_at"] if existing else message.get("createdAt") or now
            conn.execute(
                "INSERT OR REPLACE INTO lc_messages (message_id, conversation_id,"
                " parent_message_id, is_created_by_user, sender, text, content, files, model,"
                " endpoint, error, unfinished, feedback, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (message["messageId"], message["conversationId"],
                 message.get("parentMessageId") or NO_PARENT,
                 1 if message.get("isCreatedByUser") else 0,
                 message.get("sender") or "", message.get("text") or "",
                 json.dumps(message["content"]) if message.get("content") is not None else None,
                 json.dumps(message["files"]) if message.get("files") else None,
                 message.get("model"), message.get("endpoint"),
                 1 if message.get("error") else 0, 1 if message.get("unfinished") else 0,
                 json.dumps(message["feedback"]) if message.get("feedback") else None,
                 created, now))
            conn.execute("UPDATE lc_conversations SET updated_at = ? WHERE conversation_id = ?",
                         (now, message["conversationId"]))
            conn.commit()
        finally:
            conn.close()
        return self.get_message(message["messageId"])  # type: ignore[return-value]

    def get_message(self, message_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM lc_messages WHERE message_id = ?",
                               (message_id,)).fetchone()
            return self._message_row(row) if row is not None else None
        finally:
            conn.close()

    def list_messages(self, conversation_id: str) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM lc_messages WHERE conversation_id = ?"
                " ORDER BY created_at, rowid", (conversation_id,)).fetchall()
            return [self._message_row(r) for r in rows]
        finally:
            conn.close()

    def update_message_fields(self, message_id: str, **fields: Any) -> dict | None:
        msg = self.get_message(message_id)
        if msg is None:
            return None
        msg.update(fields)
        return self.save_message(msg)

    def chain(self, message_id: str | None) -> list[dict]:
        """The branch from the root down to ``message_id`` (inclusive)."""
        if not message_id or message_id == NO_PARENT:
            return []
        out: list[dict] = []
        seen: set[str] = set()
        current = self.get_message(message_id)
        while current is not None and current["messageId"] not in seen:
            seen.add(current["messageId"])
            out.append(current)
            parent = current.get("parentMessageId")
            if not parent or parent == NO_PARENT:
                break
            current = self.get_message(parent)
        return list(reversed(out))

    # ── files ────────────────────────────────────────────────────────

    def _file_row(self, row: sqlite3.Row) -> dict:
        return {
            "_id": row["file_id"],
            "file_id": row["file_id"],
            "filename": row["filename"],
            "filepath": f"/api/files/download/local/{row['file_id']}",
            "type": row["type"],
            "bytes": row["bytes"],
            "object": "file",
            "source": "local",
            "context": "message_attachment",
            "user": "local",
            "usage": 0,
            "conversationId": row["conversation_id"],
            "projectId": row["project_id"],
            "documentId": row["document_id"],
            "storedPath": row["stored_path"],
            "inboxPath": row["inbox_path"],
            "intake": json.loads(row["intake"]) if row["intake"] else None,
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def add_file(self, *, file_id: str, filename: str, data: bytes, mime: str) -> dict:
        # security: file_id comes from the client and becomes part of
        # the stored path. "../../x" used to write the upload OUTSIDE the
        # files folder (and delete_file then trusted that path). Only a
        # plain id (LibreChat sends a UUID) is accepted.
        if not _SAFE_FILE_ID.fullmatch(str(file_id or "")):
            raise ValueError(f"refusing file id {file_id!r}: letters, digits, "
                             "'-' and '_' only")
        folder = self.files_root
        folder.mkdir(parents=True, exist_ok=True)
        safe = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in Path(filename).name)
        target = folder / f"{file_id}__{safe or 'file'}"
        if target.resolve().parent != folder.resolve():
            raise ValueError(f"refusing file name {filename!r}: it leaves the files folder")
        target.write_bytes(data)
        now = now_iso()
        conn = self._connect()
        try:
            conn.execute(
                "INSERT OR REPLACE INTO lc_files (file_id, filename, stored_path, type, bytes,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (file_id, filename, str(target), mime, len(data), now, now))
            conn.commit()
        finally:
            conn.close()
        return self.get_file(file_id)  # type: ignore[return-value]

    def get_file(self, file_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM lc_files WHERE file_id = ?", (file_id,)).fetchone()
            return self._file_row(row) if row is not None else None
        finally:
            conn.close()

    def update_file(self, file_id: str, **fields: Any) -> None:
        allowed = {"conversation_id", "project_id", "document_id", "inbox_path", "intake"}
        if isinstance(fields.get("intake"), dict):
            fields["intake"] = json.dumps(fields["intake"])
        sets = [f"{k} = ?" for k in fields if k in allowed]
        if not sets:
            return
        conn = self._connect()
        try:
            conn.execute(f"UPDATE lc_files SET {', '.join(sets)}, updated_at = ? WHERE file_id = ?",
                         (*[v for k, v in fields.items() if k in allowed], now_iso(), file_id))
            conn.commit()
        finally:
            conn.close()

    def list_files(self) -> list[dict]:
        conn = self._connect()
        try:
            return [self._file_row(r) for r in conn.execute(
                "SELECT * FROM lc_files ORDER BY created_at DESC").fetchall()]
        finally:
            conn.close()

    def delete_file(self, file_id: str) -> bool:
        record = self.get_file(file_id)
        if record is None:
            return False
        conn = self._connect()
        try:
            conn.execute("DELETE FROM lc_files WHERE file_id = ?", (file_id,))
            conn.commit()
        finally:
            conn.close()
        try:
            stored = Path(record["storedPath"])
            if stored.is_file() and \
                    self.files_root.resolve() in stored.resolve().parents:
                stored.unlink()
        except OSError:
            pass
        return True

    # ── bookmarks (tags) ─────────────────────────────────────────────

    def list_tags(self) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM lc_tags ORDER BY position, tag").fetchall()
            convos = conn.execute("SELECT tags FROM lc_conversations").fetchall()
        finally:
            conn.close()
        counts: dict[str, int] = {}
        for c in convos:
            for tag in _loads(c["tags"], []):
                counts[tag] = counts.get(tag, 0) + 1
        return [{"_id": r["tag"], "tag": r["tag"], "description": r["description"],
                 "position": r["position"], "count": counts.get(r["tag"], 0), "user": "local",
                 "createdAt": r["created_at"], "updatedAt": r["updated_at"]} for r in rows]

    def save_tag(self, tag: str, description: str = "", *, old: str | None = None,
                 position: int | None = None) -> dict:
        tag = (tag or "").strip()
        if not tag:
            raise ValueError("a bookmark needs a name")
        now = now_iso()
        conn = self._connect()
        try:
            if old and old != tag:
                conn.execute("UPDATE lc_tags SET tag = ?, description = ?, updated_at = ?"
                             " WHERE tag = ?", (tag, description, now, old))
                for row in conn.execute("SELECT conversation_id, tags FROM lc_conversations"
                                        ).fetchall():
                    tags = _loads(row["tags"], [])
                    if old in tags:
                        tags = [tag if t == old else t for t in tags]
                        conn.execute("UPDATE lc_conversations SET tags = ? WHERE conversation_id = ?",
                                     (json.dumps(tags), row["conversation_id"]))
            else:
                pos = position
                if pos is None:
                    pos = int(conn.execute("SELECT COALESCE(MAX(position), -1) + 1 AS p"
                                           " FROM lc_tags").fetchone()["p"])
                conn.execute(
                    "INSERT INTO lc_tags (tag, description, position, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?) ON CONFLICT(tag) DO UPDATE SET"
                    " description = excluded.description, updated_at = excluded.updated_at",
                    (tag, description, pos, now, now))
            conn.commit()
        finally:
            conn.close()
        return next(t for t in self.list_tags() if t["tag"] == tag)

    def delete_tag(self, tag: str) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM lc_tags WHERE tag = ?", (tag,))
            for row in conn.execute("SELECT conversation_id, tags FROM lc_conversations").fetchall():
                tags = _loads(row["tags"], [])
                if tag in tags:
                    conn.execute("UPDATE lc_conversations SET tags = ? WHERE conversation_id = ?",
                                 (json.dumps([t for t in tags if t != tag]), row["conversation_id"]))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    # ── prompts (LibreChat prompt groups) ────────────────────────────

    def _seed_prompts(self, conn: sqlite3.Connection) -> None:
        if conn.execute("SELECT value FROM meta WHERE key = 'lc_prompts_seeded'").fetchone():
            return
        now = now_iso()
        for command, name, text in DEFAULT_PROMPTS:
            gid, pid = uuid.uuid4().hex[:24], uuid.uuid4().hex[:24]
            conn.execute("INSERT INTO lc_prompt_groups (id, name, command, oneliner, production_id,"
                         " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (gid, name, command, "", pid, now, now))
            conn.execute("INSERT INTO lc_prompts (id, group_id, prompt, type, created_at, updated_at)"
                         " VALUES (?, ?, ?, 'text', ?, ?)", (pid, gid, text, now, now))
        conn.execute("INSERT INTO meta (key, value) VALUES ('lc_prompts_seeded', '1')")

    def _prompt_row(self, row: sqlite3.Row) -> dict:
        return {"_id": row["id"], "groupId": row["group_id"], "prompt": row["prompt"],
                "type": row["type"], "author": "local", "createdAt": row["created_at"],
                "updatedAt": row["updated_at"]}

    def _group_row(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
        production = None
        if row["production_id"]:
            p = conn.execute("SELECT * FROM lc_prompts WHERE id = ?",
                             (row["production_id"],)).fetchone()
            production = self._prompt_row(p) if p is not None else None
        return {"_id": row["id"], "name": row["name"], "category": row["category"],
                "command": row["command"], "oneliner": row["oneliner"],
                "productionId": row["production_id"], "productionPrompt": production,
                "numberOfGenerations": row["uses"], "author": "local", "authorName": "You",
                "isPublic": False, "createdAt": row["created_at"], "updatedAt": row["updated_at"]}

    def list_prompt_groups(self, *, name: str | None = None, category: str | None = None) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM lc_prompt_groups ORDER BY updated_at DESC").fetchall()
            groups = [self._group_row(conn, r) for r in rows]
        finally:
            conn.close()
        if name:
            groups = [g for g in groups if name.lower() in g["name"].lower()]
        if category:
            groups = [g for g in groups if g["category"] == category]
        return groups

    def get_prompt_group(self, group_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM lc_prompt_groups WHERE id = ?", (group_id,)).fetchone()
            return self._group_row(conn, row) if row is not None else None
        finally:
            conn.close()

    def create_prompt(self, *, prompt: str, ptype: str = "text", group_id: str | None = None,
                      name: str | None = None, category: str = "", command: str | None = None,
                      oneliner: str = "") -> dict:
        now = now_iso()
        pid = uuid.uuid4().hex[:24]
        conn = self._connect()
        try:
            if group_id is None:
                group_id = uuid.uuid4().hex[:24]
                conn.execute("INSERT INTO lc_prompt_groups (id, name, category, command, oneliner,"
                             " production_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (group_id, name or "Untitled", category, command or None, oneliner,
                              pid, now, now))
            else:
                conn.execute("UPDATE lc_prompt_groups SET production_id = ?, updated_at = ?"
                             " WHERE id = ?", (pid, now, group_id))
            conn.execute("INSERT INTO lc_prompts (id, group_id, prompt, type, created_at, updated_at)"
                         " VALUES (?, ?, ?, ?, ?, ?)", (pid, group_id, prompt, ptype, now, now))
            conn.commit()
            p = conn.execute("SELECT * FROM lc_prompts WHERE id = ?", (pid,)).fetchone()
            g = conn.execute("SELECT * FROM lc_prompt_groups WHERE id = ?", (group_id,)).fetchone()
            return {"prompt": self._prompt_row(p), "group": self._group_row(conn, g)}
        finally:
            conn.close()

    def list_prompts(self, group_id: str) -> list[dict]:
        conn = self._connect()
        try:
            return [self._prompt_row(r) for r in conn.execute(
                "SELECT * FROM lc_prompts WHERE group_id = ? ORDER BY created_at DESC",
                (group_id,)).fetchall()]
        finally:
            conn.close()

    def get_prompt(self, prompt_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM lc_prompts WHERE id = ?", (prompt_id,)).fetchone()
            return self._prompt_row(row) if row is not None else None
        finally:
            conn.close()

    def update_prompt_group(self, group_id: str, **fields: Any) -> dict | None:
        allowed = {"name": "name", "category": "category", "command": "command",
                   "oneliner": "oneliner", "productionId": "production_id"}
        sets = [(allowed[k], v) for k, v in fields.items() if k in allowed]
        if sets:
            conn = self._connect()
            try:
                conn.execute(
                    f"UPDATE lc_prompt_groups SET {', '.join(c + ' = ?' for c, _ in sets)},"
                    " updated_at = ? WHERE id = ?", (*[v for _, v in sets], now_iso(), group_id))
                conn.commit()
            finally:
                conn.close()
        return self.get_prompt_group(group_id)

    def make_production(self, prompt_id: str) -> dict | None:
        prompt = self.get_prompt(prompt_id)
        if prompt is None:
            return None
        return self.update_prompt_group(prompt["groupId"], productionId=prompt_id)

    def record_prompt_use(self, group_id: str) -> None:
        conn = self._connect()
        try:
            conn.execute("UPDATE lc_prompt_groups SET uses = uses + 1 WHERE id = ?", (group_id,))
            conn.commit()
        finally:
            conn.close()

    def delete_prompt(self, prompt_id: str) -> dict:
        prompt = self.get_prompt(prompt_id)
        if prompt is None:
            return {"prompt": "not found"}
        conn = self._connect()
        try:
            conn.execute("DELETE FROM lc_prompts WHERE id = ?", (prompt_id,))
            left = conn.execute("SELECT id FROM lc_prompts WHERE group_id = ?"
                                " ORDER BY created_at DESC", (prompt["groupId"],)).fetchall()
            if not left:
                conn.execute("DELETE FROM lc_prompt_groups WHERE id = ?", (prompt["groupId"],))
                conn.commit()
                return {"prompt": "Prompt deleted successfully",
                        "promptGroup": {"message": "Prompt group deleted successfully",
                                        "id": prompt["groupId"]}}
            conn.execute("UPDATE lc_prompt_groups SET production_id = ? WHERE id = ?"
                         " AND production_id = ?", (left[0]["id"], prompt["groupId"], prompt_id))
            conn.commit()
            return {"prompt": "Prompt deleted successfully"}
        finally:
            conn.close()

    def delete_prompt_group(self, group_id: str) -> bool:
        conn = self._connect()
        try:
            conn.execute("DELETE FROM lc_prompts WHERE group_id = ?", (group_id,))
            cur = conn.execute("DELETE FROM lc_prompt_groups WHERE id = ?", (group_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()
