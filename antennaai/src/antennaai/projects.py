# -*- coding: utf-8 -*-
"""Projects, conversations, messages, documents — the web front end's
persistent model (v0.4 Stage 1).

Everything lives in ONE SQLite file at ``data_root()/projects/projects.sqlite3``,
standard-library ``sqlite3`` only (no ORM). Every SQL statement in this
module is a FIXED literal string: optional fields go through
``COALESCE(?, col)`` rather than assembling SQL text, and search passes the
raw term through a single bound parameter with ``instr()`` doing the
substring test — so no query text ever depends on input, in any way.
(Full-text search was considered; its MATCH expressions must be built as
strings, which this repository's scanner rejects, and at single-user scale
``instr`` is instant.) A project's documents are files under
``data_root()/projects/<id>/documents/``.

The parts library stays GLOBAL: a document belongs to a project, a part does
not — the same part is the same part in every project. Ingestion keeps going
through the existing path (which already reuses an extraction by content
SHA); the project only records which documents (and through them, which
parts) it uses.

Migration: on first start, every existing board becomes one project with the
same name, owning that board. It is idempotent — running it twice changes
nothing — and it never modifies or moves any board file.

Deleting a project moves its folder to ``projects/_trash/<id>_<epoch>``
(the same convention ``agent/boards.py`` uses for boards) after dumping its
conversations and messages to JSON beside it, so nothing is ever permanently
deleted.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from antennaai.paths import data_root

SCHEMA_VERSION = 1
TITLE_PLACEHOLDER = "New chat"
TITLE_MAX_CHARS = 60

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    pinned      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS migrated_boards (
    board_name TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS project_boards (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    board_name TEXT NOT NULL,
    PRIMARY KEY (project_id, board_name)
);
CREATE TABLE IF NOT EXISTS conversations (
    id         TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    board_name TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    pinned     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_conversations_project
    ON conversations(project_id, updated_at);
CREATE TABLE IF NOT EXISTS messages (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    parent_id       TEXT,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL DEFAULT '',
    reasoning       TEXT NOT NULL DEFAULT '',
    tool_calls      TEXT NOT NULL DEFAULT '[]',
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS documents (
    id                     TEXT PRIMARY KEY,
    project_id             TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    filename               TEXT NOT NULL,
    sha256                 TEXT NOT NULL,
    kind                   TEXT NOT NULL,
    stored_path            TEXT NOT NULL,
    mpn                    TEXT,
    added_in_conversation  TEXT,
    created_at             TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_project ON documents(project_id);
CREATE TABLE IF NOT EXISTS tags (
    tag         TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_tags (
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    tag             TEXT NOT NULL REFERENCES tags(tag) ON DELETE CASCADE ON UPDATE CASCADE,
    PRIMARY KEY (conversation_id, tag)
);
CREATE TABLE IF NOT EXISTS prompts (
    id         TEXT PRIMARY KEY,
    command    TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

#: the prompts a fresh library starts with (v0.4 Stage 7.3), from the brief
DEFAULT_PROMPTS = (
    ("inbox", "Place the whole inbox",
     "Place every datasheet in the parts inbox on the design, each large part on its own page."),
    ("ddr4", "Wire the DDR4 to the FPGA",
     "Wire the DDR4 memory to the FPGA. Call how_to_connect first, show me the proposed pin "
     "pairs with their evidence, and ask before wiring anything uncertain."),
    ("check", "Check the design",
     "Run detect_conflicts on the design and tell me, in plain words, anything that looks wrong."),
)
_PROMPT_COMMAND = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(name: str, *, max_len: int = 48) -> str:
    """A board/project name becomes a URL-safe slug: lowercase, [a-z0-9-]."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    slug = slug[:max_len].strip("-")
    return slug or "project"


def document_kind_for(filename: str) -> str:
    """The Document kinds the brief names, from the file extension."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return "datasheet"
    if suffix in {".csv", ".tsv", ".pin", ".ibs", ".bdl"}:
        return "pinfile"
    if suffix in {".dat", ".net", ".cir"}:
        return "netlist"
    if suffix in {".md", ".txt", ".rst"}:
        return "reference"
    return "other"


#: the hidden board behind chats that have no board of their own (v0.5 web
#: app): never a project, never listed
QUICK_CHAT_BOARD = "Quick chat scratch"


class ProjectStore:
    """All reads and writes for projects / conversations / messages /
    documents. Opens a short-lived connection per operation (WAL + busy
    timeout), so the FastAPI thread pool and the WebSocket loop can share
    one store without thread-affinity problems."""

    def __init__(self, root: str | Path | None = None, *, migrate: bool = True,
                 boards_root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else data_root() / "projects"
        self.db_path = self.root / "projects.sqlite3"
        self.boards_root = Path(boards_root) if boards_root is not None else None
        self.root.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()
        if migrate:
            self.migrate_existing_boards()

    # ── connections ──────────────────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def _ensure_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(_SCHEMA)
            row = conn.execute(
                "SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            if row is not None and int(row["value"]) > SCHEMA_VERSION:
                raise RuntimeError(
                    f"projects.sqlite3 schema v{row['value']} is newer than "
                    f"this build understands (v{SCHEMA_VERSION})")
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('schema_version', ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(SCHEMA_VERSION),))
            conn.commit()
        finally:
            conn.close()

    # ── settings (v0.4 Stage 7.5) ──────────────────────────────────────

    def get_setting(self, key: str, default: str = "") -> str:
        conn = self._connect()
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = ?",
                               (f"setting:{key}",)).fetchone()
            return row["value"] if row else default
        finally:
            conn.close()

    def set_setting(self, key: str, value: str) -> None:
        conn = self._connect()
        try:
            conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)"
                         " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (f"setting:{key}", str(value)))
            conn.commit()
        finally:
            conn.close()

    # ── prompts library (v0.4 Stage 7.3) ───────────────────────────────

    def _seed_prompts(self, conn: sqlite3.Connection) -> None:
        if conn.execute("SELECT value FROM meta WHERE key = 'prompts_seeded'").fetchone():
            return
        now = _now()
        for command, name, text in DEFAULT_PROMPTS:
            conn.execute(
                "INSERT OR IGNORE INTO prompts (id, command, name, text, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)", (uuid.uuid4().hex, command, name, text, now, now))
        conn.execute("INSERT INTO meta (key, value) VALUES ('prompts_seeded', '1')")

    def list_prompts(self) -> list[dict]:
        conn = self._connect()
        try:
            self._seed_prompts(conn)
            conn.commit()
            return [dict(r) for r in conn.execute("SELECT * FROM prompts ORDER BY command")]
        finally:
            conn.close()

    def save_prompt(self, command: str, name: str, text: str,
                    prompt_id: str | None = None) -> dict:
        """Create (no id) or replace one saved prompt. ``command`` is what
        follows the "/" in the message box."""
        command = str(command or "").strip().lstrip("/").lower()
        if not _PROMPT_COMMAND.match(command):
            raise ValueError("a command is 1-32 letters, digits, '-' or '_' (e.g. ddr4)")
        name = str(name or "").strip() or command
        text = str(text or "").strip()
        if not text:
            raise ValueError("a prompt needs its text")
        now = _now()
        conn = self._connect()
        try:
            self._seed_prompts(conn)
            clash = conn.execute("SELECT id FROM prompts WHERE command = ?", (command,)).fetchone()
            if clash is not None and clash["id"] != prompt_id:
                raise ValueError(f"/{command} is already a saved prompt")
            if prompt_id is None:
                prompt_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO prompts (id, command, name, text, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)", (prompt_id, command, name, text, now, now))
            else:
                if conn.execute("UPDATE prompts SET command = ?, name = ?, text = ?, updated_at = ?"
                                " WHERE id = ?", (command, name, text, now, prompt_id)).rowcount == 0:
                    raise KeyError(prompt_id)
            conn.commit()
            return dict(conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone())
        finally:
            conn.close()

    def delete_prompt(self, prompt_id: str) -> bool:
        conn = self._connect()
        try:
            gone = conn.execute("DELETE FROM prompts WHERE id = ?", (prompt_id,)).rowcount
            conn.commit()
            return bool(gone)
        finally:
            conn.close()

    # ── migration ────────────────────────────────────────────────────────

    def migrate_legacy_boards_once(self) -> dict:
        """The web app's migration (v0.5): boards that existed before
        projects did become projects, once. A board made later, outside a
        project, stays a loose board — in LibreChat's layout chats and
        boards do not have to belong to a project."""
        conn = self._connect()
        try:
            done = conn.execute("SELECT value FROM meta WHERE key = 'boards_migrated'"
                                ).fetchone() is not None
        finally:
            conn.close()
        return {"created": 0} if done else self.migrate_existing_boards()

    def migrate_existing_boards(self) -> dict:
        """Every existing board becomes one project (same name) owning that
        board.

        Runs in full exactly once: the first pass records the
        ``boards_migrated`` meta key and every board name in the
        ``migrated_boards`` ledger. On every later start only GENUINELY NEW
        boards (names never seen by any earlier pass) are added — a project
        the user deleted is never recreated for a board that was already
        migrated, because its name stays in the ledger after the cascade.

        Idempotent: a board whose link still exists is skipped untouched,
        so later renames/pins are never clobbered. Two boards that slug to
        the same project id get DIFFERENT ids (the second via
        ``_unique_project_id``) instead of the second attaching silently to
        the first. Board files are never modified or moved — the board
        directory is only listed, by name."""
        from antennaai.agent.boards import BoardManager

        manager = (BoardManager(self.boards_root) if self.boards_root is not None
                   else BoardManager())
        created = 0
        conn = self._connect()
        try:
            first_pass = conn.execute(
                "SELECT value FROM meta WHERE key = 'boards_migrated'"
            ).fetchone() is None
            for board in manager.list_boards():
                if board.name == QUICK_CHAT_BOARD:
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO migrated_boards (board_name)"
                    " VALUES (?)", (board.name,))
                seen_before = cur.rowcount == 0
                # Already alive and linked: skip untouched (idempotency).
                linked = conn.execute(
                    "SELECT project_id FROM project_boards WHERE board_name = ?",
                    (board.name,)).fetchone()
                if linked is not None:
                    continue
                # Migrated before, but its project was deleted since: a
                # deletion is a decision — never recreate the project.
                if seen_before and not first_pass:
                    continue
                project_id = self._unique_project_id(slugify(board.name), conn)
                now = _now()
                conn.execute(
                    "INSERT INTO projects (id, name, description,"
                    " created_at, updated_at) VALUES (?, ?, '', ?, ?)",
                    (project_id, board.name, now, now))
                conn.execute(
                    "INSERT INTO project_boards (project_id, board_name)"
                    " VALUES (?, ?)", (project_id, board.name))
                created += 1
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('boards_migrated', '1')"
                " ON CONFLICT(key) DO UPDATE SET value = '1'")
            conn.commit()
        finally:
            conn.close()
        return {"created": created}

    # ── projects ─────────────────────────────────────────────────────────

    def _unique_project_id(self, base: str, conn: sqlite3.Connection) -> str:
        candidate, n = base, 1
        while conn.execute("SELECT 1 FROM projects WHERE id = ?",
                           (candidate,)).fetchone():
            n += 1
            candidate = "-".join([base, str(n)])
        return candidate

    def create_project(self, name: str, description: str = "") -> dict:
        name = (name or "").strip()
        if not name:
            raise ValueError("project name must not be empty")
        conn = self._connect()
        try:
            pid = self._unique_project_id(slugify(name), conn)
            now = _now()
            conn.execute(
                "INSERT INTO projects (id, name, description, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?)",
                (pid, name, description, now, now))
            conn.commit()
            return self.get_project(pid, conn=conn)
        finally:
            conn.close()

    def get_project(self, project_id: str, conn: sqlite3.Connection | None = None
                    ) -> dict | None:
        own = conn is None
        conn = conn or self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            project = dict(row)
            project["pinned"] = bool(project["pinned"])
            project["boards"] = [
                r["board_name"] for r in conn.execute(
                    "SELECT board_name FROM project_boards WHERE project_id = ?"
                    " ORDER BY board_name", (project_id,))]
            return project
        finally:
            if own:
                conn.close()

    def list_projects(self) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT p.*, COUNT(b.board_name) AS board_count"
                " FROM projects p LEFT JOIN project_boards b"
                " ON b.project_id = p.id"
                " GROUP BY p.id"
                " ORDER BY p.pinned DESC, p.updated_at DESC").fetchall()
            out = []
            for row in rows:
                project = dict(row)
                project["pinned"] = bool(project["pinned"])
                out.append(project)
            return out
        finally:
            conn.close()

    def update_project(self, project_id: str, *, name: str | None = None,
                       description: str | None = None,
                       pinned: bool | None = None) -> dict | None:
        if name is None and description is None and pinned is None:
            return self.get_project(project_id)
        conn = self._connect()
        try:
            # Optional fields through COALESCE(?, col): one fixed statement
            # covers every combination; NULL keeps the current value.
            conn.execute(
                """
                UPDATE projects SET
                    name        = COALESCE(?, name),
                    description = COALESCE(?, description),
                    pinned      = COALESCE(?, pinned),
                    updated_at  = COALESCE(?, updated_at)
                WHERE id = ?
                """,
                (name.strip() if name is not None else None,
                 description,
                 (1 if pinned else 0) if pinned is not None else None,
                 _now(),
                 project_id,
                 ))
            conn.commit()
            return self.get_project(project_id, conn=conn)
        finally:
            conn.close()

    def delete_project(self, project_id: str) -> Path | None:
        """Move the project folder to projects/_trash/<id>_<epoch> (the
        boards convention), then remove the rows. NEVER a permanent delete:
        the transcript is ALWAYS dumped to conversations.json in the trash
        destination — whether or not the project ever had a documents
        folder — so conversations and messages survive a deletion no matter
        what existed on disk."""
        conn = self._connect()
        try:
            row = conn.execute("SELECT id FROM projects WHERE id = ?",
                               (project_id,)).fetchone()
            if row is None:
                return None
            folder = self.root / project_id
            trash = self.root / "_trash"
            trash.mkdir(parents=True, exist_ok=True)
            dest = trash / f"{project_id}_{int(time.time())}"
            n = 1
            while dest.exists():
                n += 1
                dest = trash / f"{project_id}_{int(time.time())}_{n}"
            # The transcript is DB-only, so it is dumped FIRST and ALWAYS —
            # before the folder question is even asked. (The first version
            # of this dump sat inside `if folder.is_dir():` and a project
            # without documents lost every conversation permanently.)
            dump = {
                "project": self.get_project(project_id, conn=conn),
                "conversations": [],
            }
            for conv in conn.execute(
                    "SELECT * FROM conversations WHERE project_id = ?"
                    " ORDER BY created_at", (project_id,)).fetchall():
                convo = dict(conv)
                convo["pinned"] = bool(convo["pinned"])
                convo["messages"] = [
                    dict(m) for m in conn.execute(
                        "SELECT * FROM messages WHERE conversation_id = ?"
                        " ORDER BY created_at, rowid",
                        (conv["id"],)).fetchall()]
                dump["conversations"].append(convo)
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "conversations.json").write_text(
                json.dumps(dump, indent=2, ensure_ascii=False),
                encoding="utf-8")
            if folder.is_dir():
                shutil.move(str(folder), str(dest / "documents_folder"))
            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            conn.commit()
            return dest
        finally:
            conn.close()

    # ── conversations ────────────────────────────────────────────────────

    def link_board(self, project_id: str, board_name: str) -> dict | None:
        """Attach an EXISTING board to a project, immediately — a board
        created from the web UI must never wait for the next startup
        migration. Also marks the board name as seen in the
        migrated_boards ledger, so the migration can never create a
        second, standalone project for it."""
        conn = self._connect()
        try:
            if conn.execute("SELECT 1 FROM projects WHERE id = ?",
                            (project_id,)).fetchone() is None:
                raise ValueError(f"no such project {project_id!r}")
            conn.execute(
                "INSERT OR IGNORE INTO migrated_boards (board_name)"
                " VALUES (?)", (board_name,))
            conn.execute(
                "INSERT OR IGNORE INTO project_boards (project_id, board_name)"
                " VALUES (?, ?)", (project_id, board_name))
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?",
                         (_now(), project_id))
            conn.commit()
            return self.get_project(project_id, conn=conn)
        finally:
            conn.close()

    def projects_of_board(self, board_name: str) -> list[str]:
        """Which projects own a board (usually one; a board may be shared)."""
        conn = self._connect()
        try:
            return [r["project_id"] for r in conn.execute(
                "SELECT project_id FROM project_boards WHERE board_name = ?"
                " ORDER BY project_id", (board_name,)).fetchall()]
        finally:
            conn.close()

    def create_conversation(self, project_id: str, title: str = TITLE_PLACEHOLDER,
                            board_name: str | None = None) -> dict:
        conn = self._connect()
        try:
            if conn.execute("SELECT 1 FROM projects WHERE id = ?",
                            (project_id,)).fetchone() is None:
                raise ValueError(f"no such project {project_id!r}")
            now = _now()
            conv_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO conversations (id, project_id, title,"
                " board_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (conv_id, project_id, title or TITLE_PLACEHOLDER,
                 board_name, now, now))
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?",
                         (now, project_id))
            conn.commit()
            return self.get_conversation(conv_id, conn=conn)
        finally:
            conn.close()

    def get_conversation(self, conversation_id: str,
                         conn: sqlite3.Connection | None = None) -> dict | None:
        own = conn is None
        conn = conn or self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?",
                (conversation_id,)).fetchone()
            if row is None:
                return None
            conv = dict(row)
            conv["pinned"] = bool(conv["pinned"])
            conv["tags"] = self._tags_of(conn, conv["id"])
            return conv
        finally:
            if own:
                conn.close()

    @staticmethod
    def _tags_of(conn: sqlite3.Connection, conversation_id: str) -> list[str]:
        return [r["tag"] for r in conn.execute(
            "SELECT tag FROM conversation_tags WHERE conversation_id = ? ORDER BY tag",
            (conversation_id,))]

    # ── bookmarks / tags (v0.4 Stage 7.4) ──────────────────────────────

    def list_tags(self) -> list[dict]:
        conn = self._connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT t.tag, t.description, t.created_at, COUNT(c.conversation_id) AS count"
                " FROM tags t LEFT JOIN conversation_tags c ON c.tag = t.tag"
                " GROUP BY t.tag ORDER BY t.tag")]
        finally:
            conn.close()

    def save_tag(self, tag: str, description: str = "", old: str | None = None) -> dict:
        tag = " ".join(str(tag or "").split())[:40]
        if not tag:
            raise ValueError("a bookmark needs a name")
        conn = self._connect()
        try:
            if old is None:
                conn.execute("INSERT OR IGNORE INTO tags (tag, description, created_at)"
                             " VALUES (?, ?, ?)", (tag, str(description or ""), _now()))
                conn.execute("UPDATE tags SET description = ? WHERE tag = ?",
                             (str(description or ""), tag))
            else:
                if old != tag and conn.execute("SELECT 1 FROM tags WHERE tag = ?", (tag,)).fetchone():
                    raise ValueError(f"there is already a bookmark called {tag!r}")
                if conn.execute("UPDATE tags SET tag = ?, description = ? WHERE tag = ?",
                                (tag, str(description or ""), old)).rowcount == 0:
                    raise KeyError(old)
            conn.commit()
            return dict(conn.execute("SELECT * FROM tags WHERE tag = ?", (tag,)).fetchone())
        finally:
            conn.close()

    def delete_tag(self, tag: str) -> bool:
        """Removes the bookmark; the conversations it marked are untouched."""
        conn = self._connect()
        try:
            gone = conn.execute("DELETE FROM tags WHERE tag = ?", (tag,)).rowcount
            conn.commit()
            return bool(gone)
        finally:
            conn.close()

    def set_conversation_tags(self, conversation_id: str, tags: list[str]) -> list[str]:
        """Replace a conversation's bookmarks; unknown names are created."""
        clean = sorted({" ".join(str(t).split())[:40] for t in tags if str(t).strip()})
        conn = self._connect()
        try:
            if conn.execute("SELECT 1 FROM conversations WHERE id = ?",
                            (conversation_id,)).fetchone() is None:
                raise KeyError(conversation_id)
            now = _now()
            for tag in clean:
                conn.execute("INSERT OR IGNORE INTO tags (tag, description, created_at)"
                             " VALUES (?, '', ?)", (tag, now))
            conn.execute("DELETE FROM conversation_tags WHERE conversation_id = ?",
                         (conversation_id,))
            conn.executemany("INSERT INTO conversation_tags (conversation_id, tag) VALUES (?, ?)",
                             [(conversation_id, t) for t in clean])
            conn.commit()
            return clean
        finally:
            conn.close()

    def list_conversations(self, project_id: str, limit: int = 30,
                           offset: int = 0) -> dict:
        conn = self._connect()
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE project_id = ?",
                (project_id,)).fetchone()[0]
            rows = conn.execute(
                "SELECT * FROM conversations WHERE project_id = ?"
                " ORDER BY updated_at DESC, rowid DESC LIMIT ? OFFSET ?",
                (project_id, limit, offset)).fetchall()
            items = []
            for row in rows:
                conv = dict(row)
                conv["pinned"] = bool(conv["pinned"])
                conv["tags"] = self._tags_of(conn, conv["id"])
                items.append(conv)
            return {"total": total, "items": items}
        finally:
            conn.close()

    def update_conversation(self, conversation_id: str, *, title: str | None = None,
                            board_name: str | None = None,
                            pinned: bool | None = None) -> dict | None:
        conn = self._connect()
        try:
            # Same COALESCE(?, col) pattern as update_project: one fixed
            # statement, NULL leaves the column unchanged.
            conn.execute(
                """
                UPDATE conversations SET
                    title      = COALESCE(?, title),
                    board_name = COALESCE(?, board_name),
                    pinned     = COALESCE(?, pinned),
                    updated_at = COALESCE(?, updated_at)
                WHERE id = ?
                """,
                (title.strip() if title is not None else None,
                 board_name,
                 (1 if pinned else 0) if pinned is not None else None,
                 _now(),
                 conversation_id,
                 ))
            row = conn.execute(
                "SELECT project_id FROM conversations WHERE id = ?",
                (conversation_id,)).fetchone()
            if row is not None:
                conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?",
                             (_now(), row["project_id"]))
            conn.commit()
            return self.get_conversation(conversation_id, conn=conn)
        finally:
            conn.close()

    def delete_conversation(self, conversation_id: str) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?",
                               (conversation_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    # ── messages ─────────────────────────────────────────────────────────

    def add_message(self, conversation_id: str, role: str, content: str = "",
                    *, reasoning: str = "", tool_calls: list | dict | None = None,
                    parent_id: str | None = None) -> dict:
        """One message, saved AS IT HAPPENS: the WS handler calls this the
        moment the user speaks or a tool call / reply lands, so a crash
        mid-turn loses nothing that was already said."""
        if role not in {"user", "assistant", "tool", "event"}:
            raise ValueError(f"unknown message role {role!r}")
        now = _now()
        message = {
            "id": uuid.uuid4().hex,
            "conversation_id": conversation_id,
            "parent_id": parent_id,
            "role": role,
            "content": content,
            "reasoning": reasoning,
            "tool_calls": json.dumps(tool_calls if tool_calls is not None else [],
                                     ensure_ascii=False),
            "created_at": now,
        }
        conn = self._connect()
        try:
            conv = conn.execute(
                "SELECT project_id, title FROM conversations WHERE id = ?",
                (conversation_id,)).fetchone()
            if conv is None:
                raise ValueError(f"no such conversation {conversation_id!r}")
            conn.execute(
                "INSERT INTO messages (id, conversation_id, parent_id, role,"
                " content, reasoning, tool_calls, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (message["id"], conversation_id, message["parent_id"], role,
                 content, reasoning, message["tool_calls"], now))
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id))
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?",
                         (now, conv["project_id"]))
            conn.commit()
        finally:
            conn.close()
        # A new conversation's title IS its first user message, cut to ~60
        # characters. No model call, per the brief.
        if role == "user" and conv["title"] == TITLE_PLACEHOLDER and content.strip():
            self.update_conversation(conversation_id,
                                     title=content.strip()[:TITLE_MAX_CHARS])
        return message

    def list_messages(self, conversation_id: str) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ?"
                " ORDER BY created_at, rowid", (conversation_id,)).fetchall()
            out = []
            for row in rows:
                message = dict(row)
                message["tool_calls"] = json.loads(message["tool_calls"])
                out.append(message)
            return out
        finally:
            conn.close()

    def branch_rows(self, conversation_id: str, leaf_id: str | None = None) -> list[dict]:
        """The rows on ONE branch of the conversation (v0.4 Stage 7).

        A conversation is a tree of turns: a user row's ``parent_id`` is the
        last row of the turn it continues (None: a first turn), and the other
        rows of a turn point at their user row. Editing or regenerating
        starts a new user row with the SAME parent, so both are kept.
        Rows written before Stage 7 have no parents and read as one line.

        ``leaf_id`` names any row of the branch's last turn; None means the
        newest turn."""
        rows = self.list_messages(conversation_id)
        turn_of: dict[str, int] = {}
        turns: list[dict] = []
        for row in rows:
            if row["role"] == "user":
                if row["parent_id"]:
                    parent = turn_of.get(row["parent_id"])
                elif self._explicit_root(row) or not turns:
                    parent = None
                else:
                    parent = len(turns) - 1      # legacy: a straight line
                turns.append({"rows": [row], "parent": parent})
                turn_of[row["id"]] = len(turns) - 1
                continue
            owner = turn_of.get(row["parent_id"]) if row["parent_id"] else (len(turns) - 1 if turns else None)
            if owner is None:
                turns.append({"rows": [row], "parent": None})
                owner = len(turns) - 1
            else:
                turns[owner]["rows"].append(row)
            turn_of[row["id"]] = owner
        if not turns:
            return []
        leaf = turn_of.get(leaf_id) if leaf_id else len(turns) - 1
        if leaf is None:
            return []
        path: list[int] = []
        while leaf is not None:
            path.append(leaf)
            leaf = turns[leaf]["parent"]
        return [r for i in reversed(path) for r in turns[i]["rows"]]

    @staticmethod
    def _explicit_root(row: dict) -> bool:
        """A user row sent as a NEW first turn (an edit of the first
        message) is stored with the tool_calls marker ``{"root": true}``,
        since parent_id None already means "legacy straight line"."""
        calls = row.get("tool_calls")
        return isinstance(calls, dict) and bool(calls.get("root"))

    def conversation_history(self, conversation_id: str,
                             leaf_id: str | None = None) -> list[dict]:
        """The model-facing history for run_turn: user and assistant turns
        of ONE branch, in order. tool/event rows are kept for the UI, not
        fed back to the model — the same shape the Qt app has always
        assembled."""
        return [
            {"role": m["role"], "content": m["content"]}
            for m in self.branch_rows(conversation_id, leaf_id)
            if m["role"] in {"user", "assistant"}
        ]

    # ── documents ────────────────────────────────────────────────────────

    def documents_dir(self, project_id: str) -> Path:
        return self.root / project_id / "documents"

    def add_document(self, project_id: str, filename: str, data: bytes, *,
                     kind: str | None = None, mpn: str | None = None,
                     added_in_conversation: str | None = None) -> dict:
        """Save one uploaded file under the PROJECT's documents (visible to
        every conversation in the project) and record it. A re-upload of
        byte-identical content returns the existing row instead of a
        second copy — the same content-SHA reuse rule ingest follows."""
        import hashlib

        conn = self._connect()
        try:
            sha = hashlib.sha256(data).hexdigest()
            existing = conn.execute(
                "SELECT * FROM documents WHERE project_id = ? AND sha256 = ?",
                (project_id, sha)).fetchone()
            if existing is not None:
                doc = dict(existing)
                doc["duplicate"] = True
                return doc
            safe = re.sub(r"[^A-Za-z0-9_.\- ]+", "_",
                          Path(filename).name).strip() or "document"
            folder = self.documents_dir(project_id)
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / safe
            n = 1
            while target.exists():
                n += 1
                target = folder.joinpath(
                    Path(safe).stem + "_" + str(n) + Path(safe).suffix)
            target.write_bytes(data)
            doc = {
                "id": uuid.uuid4().hex,
                "project_id": project_id,
                "filename": filename,
                "sha256": sha,
                "kind": kind or document_kind_for(filename),
                "stored_path": str(target),
                "mpn": mpn,
                "added_in_conversation": added_in_conversation,
                "created_at": _now(),
            }
            conn.execute(
                "INSERT INTO documents (id, project_id, filename, sha256,"
                " kind, stored_path, mpn, added_in_conversation, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (doc["id"], project_id, doc["filename"], sha, doc["kind"],
                 doc["stored_path"], mpn, added_in_conversation,
                 doc["created_at"]))
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?",
                         (_now(), project_id))
            conn.commit()
            return doc
        finally:
            conn.close()

    def list_documents(self, project_id: str) -> list[dict]:
        conn = self._connect()
        try:
            return [dict(r) for r in conn.execute(
                "SELECT * FROM documents WHERE project_id = ?"
                " ORDER BY created_at, rowid", (project_id,)).fetchall()]
        finally:
            conn.close()

    def get_document(self, document_id: str) -> dict | None:
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM documents WHERE id = ?",
                               (document_id,)).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def remove_document(self, document_id: str) -> bool:
        doc = self.get_document(document_id)
        if doc is None:
            return False
        conn = self._connect()
        try:
            conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            conn.commit()
        finally:
            conn.close()
        try:
            stored = Path(doc["stored_path"])
            if stored.is_file() and self.documents_dir(doc["project_id"]) in stored.parents:
                stored.unlink()
        except OSError:
            pass  # the row is gone; a wedged file is not worth failing over
        return True

    # ── search ───────────────────────────────────────────────────────────

    def search(self, query: str, *, project_id: str | None = None,
               limit: int = 50) -> list[dict]:
        """Conversation titles AND message text, within one project or
        across all of them. The first term pre-filters through the bound
        parameter of a fixed instr() statement (substring test; lower() for
        ASCII case-insensitivity); every term must be present, checked in
        Python, which gives AND semantics without ever assembling query
        text."""
        terms = [t for t in query.split() if t]
        if not terms:
            return []
        term = terms[0]
        conn = self._connect()
        try:
            hits: list[dict] = []

            def keep(text: str | None) -> bool:
                hay = (text or "").lower()
                return all(t.lower() in hay for t in terms)

            for row in conn.execute(
                    """
                    SELECT m.id AS ref_id, m.content AS text,
                           m.conversation_id, c.project_id,
                           c.title AS conversation_title
                    FROM messages m
                    JOIN conversations c ON c.id = m.conversation_id
                    WHERE instr(lower(m.content), lower(?)) > 0
                    ORDER BY m.created_at DESC, m.rowid DESC
                    LIMIT 400
                    """, (term,)):
                hit = dict(row)
                if not keep(hit["text"]):
                    continue
                hit["kind"] = "message"
                hit["snippet"] = hit["text"][:300]
                hits.append(hit)
            for row in conn.execute(
                    """
                    SELECT c.id AS ref_id, c.title AS text,
                           c.id AS conversation_id, c.project_id,
                           c.title AS conversation_title
                    FROM conversations c
                    WHERE instr(lower(c.title), lower(?)) > 0
                    ORDER BY c.updated_at DESC
                    LIMIT 100
                    """, (term,)):
                hit = dict(row)
                if not keep(hit["text"]):
                    continue
                hit["kind"] = "title"
                hit["snippet"] = hit["text"]
                hits.append(hit)
            if project_id is not None:
                hits = [h for h in hits if h["project_id"] == project_id]
            return hits[:limit]
        finally:
            conn.close()
