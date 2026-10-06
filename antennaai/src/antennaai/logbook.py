# -*- coding: utf-8 -*-
"""Flight-data recorder: one JSONL line per thing that happened.

The user tests this application by hand and then wants to reconstruct,
afterwards, exactly what the app did — which button, which file, how
long the window stayed frozen, what the model said. That is a *post
mortem* job, not a tailing job, so the format is machine-readable
first (``tools/logbook_report.py`` renders it for humans) and every
line is self-contained: a truncated tail still parses line by line.

Design constraints, in the order they win arguments:

1. **The recorder never takes the app down.** Every public entry point
   swallows its own exceptions; a broken sink loses events, not the
   GUI. ``Logbook.dropped`` counts what was lost, and ``run.end``
   reports it, so silence is visible rather than assumed.

   That promise is only worth what the counting is worth. Until
   2026-09-15 ``dropped`` was incremented in exactly one place — the
   sink write — while eight other paths lost events and said nothing,
   so a run that lost a whole span tree still reported ``dropped: 0``.
   Every loss path now funnels through :meth:`Logbook._drop`, and
   ``run.end`` carries ``dropped_kinds`` naming what went missing.

   Two numbers, not one, because they are different facts. ``dropped``
   is events that never reached the sink. ``spans_voided`` is spans
   that could not be opened at all: the span degrades to
   ``_NULL_SPAN``, which holds no book, so everything nested under it
   disappears and cannot be counted event by event. One voided span
   therefore means "an unknown amount is missing here", which is a
   different warning to the reader than "n events were lost".

   Not counted, deliberately: the ``ContextVar`` token bookkeeping in
   :meth:`Span.__enter__`, :meth:`Span.__exit__` and
   :meth:`Span.activate`. When those fail no event is lost — the
   events are still written, they just nest under the wrong parent.
   Counting them as drops would overstate the loss.
2. **The last event before a crash must survive.** Every line is
   flushed to the OS on write, so a process death (unhandled
   exception, SIGKILL, the user killing the window) keeps everything.
   A power cut needs ``fsync=True``, which is a real trade: measured
   on the dev box, 23 us/event flushed (43k events/s) against 194
   us/event fsynced (5k events/s). Default is flush.
3. **Ordering survives equal timestamps.** ``seq`` is allocated inside
   the same lock as the write, so line order and ``seq`` order are the
   same order even with a dozen threads writing.
4. **Secrets never land on disk.** Fields are scrubbed by key name and
   by value shape before serialisation (:func:`scrub`).
5. **An extreme log must not eat the disk.** Strings are capped, the
   file rotates at ~50 MB, and old runs are deleted on startup.

Event envelope — every line is a JSON object carrying at least::

    {"seq": 12,            # monotonic int, allocation order == file order
     "t": 3.482,           # seconds since run start, 3dp, monotonic clock
     "ts": "2026-09-02T10:15:03.482Z",   # wall clock, UTC, for correlation
     "kind": "ui.click",   # dotted event kind, see KINDS
     "thread": "MainThread",
     ...}                  # free-form, kind-specific fields

Events emitted inside an active span also carry ``span`` (the span id
they belong to), which is what lets the report indent a click, the
tool call it started and the render that followed underneath one
another.
"""

from __future__ import annotations

import atexit
import contextvars
import functools
import json
import os
import platform
import re
import sys
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

__all__ = [
    "Logbook",
    "Span",
    "KINDS",
    "book",
    "start_run",
    "end_run",
    "log",
    "span",
    "click",
    "key",
    "nav",
    "chat_user",
    "chat_ai",
    "thinking",
    "tool_call",
    "tool_result",
    "file_open",
    "file_write",
    "file_drop",
    "state_change",
    "error",
    "render",
    "ai_connect",
    "current_path",
    "logs_dir",
    "latest_run",
    "scrub",
    "install_excepthook",
]

# ── knobs ──────────────────────────────────────────────────────────

STR_CAP = 4000          # chars kept of any single string field
LIST_CAP = 200          # items kept of any single list field
DEPTH_CAP = 6           # how deep into nested containers we walk
MAX_BYTES = 50 * 1024 * 1024   # rotate a run's file at ~50 MB
KEEP_RUNS = 20          # runs kept in the logs folder; older are deleted

#: The event kinds this module emits or offers a helper for. Free-form
#: kinds are allowed — this is documentation and the report's ordering
#: hint, not a whitelist.
KINDS = (
    "run.start", "run.end", "run.rotate",
    "ui.click", "ui.key", "ui.nav", "ui.screens",
    "chat.user", "chat.ai", "chat.thinking",
    "tool.call", "tool.result",
    "file.open", "file.write", "file.drop",
    "state.change",
    "span.open", "perf",
    "error", "render", "ai.connect",
)

_RESERVED = frozenset({"seq", "t", "ts", "kind", "thread"})

# ── redaction ──────────────────────────────────────────────────────

# Exact key names that are always a secret. Deliberately *not* a
# substring match: "tokens" (a model's token count) is data we want,
# "token" is a credential we must never keep.
_SECRET_KEYS = frozenset({
    "api_key", "apikey", "api-key", "x-api-key", "authorization", "auth",
    "token", "access_token", "refresh_token", "id_token", "bearer",
    "password", "passwd", "pwd", "secret", "client_secret", "private_key",
    "session_key", "credential", "credentials", "cookie", "set-cookie",
})
_SECRET_SUFFIXES = ("_key", "_token", "_secret", "_password", "_passwd")

# Value shapes that are a credential wherever they appear: an HTTP
# bearer header, and the common vendor key prefixes.
_SECRET_VALUE = re.compile(
    r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"
    r"|\b(?:sk|rk|pk)-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{16,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bxox[baprs]-[A-Za-z0-9-]{10,}"
)

REDACTED = "***"


def _is_secret_key(name: str) -> bool:
    low = str(name).strip().lower().replace(" ", "_")
    if low in _SECRET_KEYS:
        return True
    return any(low.endswith(suffix) for suffix in _SECRET_SUFFIXES)


def scrub(value: Any) -> Any:
    """Replace anything that looks like a credential with ``***``.

    Works on the value *and* on mapping keys, at any nesting depth.
    Exposed because a caller that builds a payload by hand (an HTTP
    header dict, say) can scrub it before handing it over.
    """
    return _clean(value, STR_CAP, 0)


# ── field cleaning (redact → truncate → JSON-safe) ─────────────────


def _truncate(text: str, cap: int) -> str:
    if len(text) <= cap:
        return text
    return text[:cap] + f"…(+{len(text) - cap} chars)"


def _clean(value: Any, cap: int, depth: int) -> Any:
    if value is None or isinstance(value, bool) or isinstance(value, int):
        return value
    if isinstance(value, float):
        # NaN/Infinity are not JSON; keep them visible as text instead
        # of writing a line no strict parser can read back.
        if value != value or value in (float("inf"), float("-inf")):
            return repr(value)
        return value
    if isinstance(value, str):
        return _truncate(_SECRET_VALUE.sub(REDACTED, value), cap)
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    if depth >= DEPTH_CAP:
        return _truncate(_SECRET_VALUE.sub(REDACTED, str(value)), cap)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in list(value.items())[:LIST_CAP]:
            key = str(k)
            out[key] = REDACTED if _is_secret_key(key) else _clean(v, cap, depth + 1)
        if len(value) > LIST_CAP:
            out["…"] = f"(+{len(value) - LIST_CAP} keys)"
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        out_list = [_clean(v, cap, depth + 1) for v in items[:LIST_CAP]]
        if len(items) > LIST_CAP:
            out_list.append(f"…(+{len(items) - LIST_CAP} items)")
        return out_list
    if isinstance(value, Path):
        return _truncate(str(value), cap)
    return _truncate(_SECRET_VALUE.sub(REDACTED, str(value)), cap)


# ── the file sink ──────────────────────────────────────────────────


class _FileSink:
    """Append-only text sink that flushes every line and rotates by size.

    Rotation keeps the run's parts adjacent and sortable:
    ``<stem>.jsonl`` then ``<stem>.p2.jsonl``, ``<stem>.p3.jsonl`` …
    ``tools/logbook_report.py`` stitches them back together.
    """

    def __init__(self, path: Path, *, max_bytes: int = MAX_BYTES, fsync: bool = False):
        self.path = Path(path)
        self.max_bytes = int(max_bytes)
        self.fsync = bool(fsync)
        self.part = 1
        self.bytes = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a", encoding="utf-8", newline="\n")
        try:
            self.bytes = self.path.stat().st_size
        except OSError:
            self.bytes = 0

    def write(self, line: str) -> None:
        data = line + "\n"
        self._fh.write(data)
        self._fh.flush()
        if self.fsync:
            os.fsync(self._fh.fileno())
        self.bytes += len(data.encode("utf-8", "replace"))

    def should_rotate(self) -> bool:
        return self.max_bytes > 0 and self.bytes >= self.max_bytes

    def rotate(self) -> Path:
        """Move to the next part file. Returns the new path."""
        old = self.path
        base = _run_stem(old)
        self.part += 1
        self.path = old.parent / f"{base}.p{self.part}.jsonl"
        try:
            self._fh.close()
        except OSError:
            pass
        self._fh = open(self.path, "a", encoding="utf-8", newline="\n")
        self.bytes = 0
        _write_latest_pointer(self.path)
        return self.path

    def close(self) -> None:
        try:
            self._fh.flush()
            if self.fsync:
                os.fsync(self._fh.fileno())
        except (OSError, ValueError):
            pass
        try:
            self._fh.close()
        except (OSError, ValueError):
            pass


# ── paths ──────────────────────────────────────────────────────────


def logs_dir() -> Path:
    """``<data root>/logs``, created on demand."""
    from .paths import data_root

    d = Path(data_root()) / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _run_stem(path: Path) -> str:
    """``20260902T101503Z-4711`` for any part file of that run."""
    name = Path(path).name
    if name.endswith(".jsonl"):
        name = name[: -len(".jsonl")]
    return re.sub(r"\.p\d+$", "", name)


def _new_run_path(directory: Path | None = None) -> Path:
    d = Path(directory) if directory is not None else logs_dir()
    d.mkdir(parents=True, exist_ok=True)
    # Colons are illegal in Windows filenames, so the ISO timestamp is
    # written in its basic form. It still sorts chronologically.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = d / f"{stamp}-{os.getpid()}.jsonl"
    n = 0
    while path.exists():          # two runs inside one second
        n += 1
        path = d / f"{stamp}-{os.getpid()}-{n}.jsonl"
    return path


def _write_latest_pointer(path: Path) -> None:
    """Name the current run in ``latest.txt``.

    A symlink would be nicer, but the user is on Windows where creating
    one needs a privilege the app does not have. A one-line text file
    works everywhere.
    """
    try:
        (Path(path).parent / "latest.txt").write_text(
            str(Path(path).resolve()) + "\n", encoding="utf-8"
        )
    except OSError:
        pass


def latest_run(directory: Path | None = None) -> Path | None:
    """The newest run file: ``latest.txt`` if it points somewhere real,
    otherwise the newest ``*.jsonl`` by name (which is by timestamp)."""
    try:
        d = Path(directory) if directory is not None else logs_dir()
        pointer = d / "latest.txt"
        if pointer.is_file():
            target = Path(pointer.read_text(encoding="utf-8").strip())
            if target.is_file():
                return target
        candidates = sorted(p for p in d.glob("*.jsonl") if p.is_file())
        return candidates[-1] if candidates else None
    except OSError:
        return None


def _prune_runs(directory: Path, keep: int, *, current: Path | None = None) -> list[Path]:
    """Delete all but the newest ``keep`` runs. Returns what was deleted.

    Runs are grouped by stem so a rotated run's parts live and die
    together. Never raises — a log folder we cannot tidy is not a
    reason to fail a launch.
    """
    deleted: list[Path] = []
    try:
        groups: dict[str, list[Path]] = {}
        for p in Path(directory).glob("*.jsonl"):
            if p.is_file():
                groups.setdefault(_run_stem(p), []).append(p)
        keep_stem = _run_stem(current) if current is not None else None
        stems = sorted(groups)
        doomed = stems[: max(0, len(stems) - max(0, int(keep)))]
        for stem in doomed:
            if stem == keep_stem:
                continue
            for p in groups[stem]:
                try:
                    p.unlink()
                    deleted.append(p)
                except OSError:
                    pass
    except OSError:
        pass
    return deleted


# ── spans ──────────────────────────────────────────────────────────

_current_span: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "antennaai_logbook_span", default=None
)


class Span:
    """A measured interval. Context manager, decorator, or manual.

    The clock starts when the span is *created*, which is what makes
    "time from the click to the work finishing" measurable: the click
    handler creates the span and a worker thread finishes it.

        # context manager — the common case
        with logbook.span("erc.run", board=name):
            run_erc()

        # decorator — a fresh span per call
        @logbook.span("render.canvas")
        def repaint(self): ...

        # across threads — start at the click, end when the work lands
        s = logbook.span("click.erc", button="ercBtn")
        worker.finished.connect(lambda: s.finish(ok=True))

    On exit a ``perf`` event is written carrying ``duration_ms`` — on
    the exception path too, and the exception is re-raised untouched.
    An ``span.open`` event is written at the start, so a run that dies
    mid-span still shows which action was in flight; the report calls
    those out as never closed, which is the signature of a hang.
    """

    __slots__ = ("id", "name", "parent", "fields", "_book", "_t0", "_done",
                 "_token", "_opened")

    def __init__(self, book: "Logbook", name: str, parent: str | None = None,
                 **fields: Any) -> None:
        self._book = book
        self.name = str(name)
        self.fields: dict[str, Any] = dict(fields)
        self._t0 = time.perf_counter()
        self._done = False
        self._token = None
        self.id = ""
        self.parent = parent if parent is not None else _current_span.get()
        self._opened = False
        try:
            self.id = f"s{book._next_span_id()}"
            self._opened = book._emit_raw(
                "span.open", {"id": self.id, "parent": self.parent,
                              "name": self.name, **self.fields})
        except Exception:
            _lost(book, "span.open")

    # -- context manager -------------------------------------------
    def __enter__(self) -> "Span":
        try:
            self._token = _current_span.set(self.id)
        except Exception:
            # No event is lost here, so this is not a drop: events
            # still get written, they just nest under the wrong
            # parent. See the counting note in the module docstring.
            self._token = None
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if self._token is not None:
                _current_span.reset(self._token)
                self._token = None
        except Exception:
            # Not a drop: nothing is lost, later events just nest
            # under a stale parent. See the module docstring.
            pass
        if exc is None:
            self.finish(ok=True)
        else:
            self.finish(ok=False, error=type(exc).__name__, message=str(exc))
        return False          # never swallow the caller's exception

    # -- decorator -------------------------------------------------
    def __call__(self, func: Callable) -> Callable:
        """Use the span as a decorator: one fresh span per call."""
        book, name, fields = self._book, self.name, dict(self.fields)
        self._void()

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            with Span(book, name, **fields):
                return func(*args, **kwargs)

        return wrapper

    def _void(self) -> None:
        """Retire a span that turned out to be a decorator template."""
        self._done = True
        if self._opened:
            try:
                self._book._emit_raw("perf", {
                    "id": self.id, "parent": self.parent, "name": self.name,
                    "duration_ms": 0.0, "ok": True, "voided": True})
            except Exception:
                _lost(self._book, "perf")

    # -- manual ----------------------------------------------------
    @contextmanager
    def activate(self):
        """Bind this span as the parent of events on *this* thread.

        For the worker-thread half of a cross-thread span: the events
        the worker emits nest under the click that started it, and the
        span is not finished on the way out.
        """
        token = None
        try:
            token = _current_span.set(self.id)
        except Exception:
            # Not a drop — mis-parented, not lost. As above.
            pass
        try:
            yield self
        finally:
            try:
                if token is not None:
                    _current_span.reset(token)
            except Exception:
                # Not a drop — mis-parented, not lost. As above.
                pass

    def child(self, name: str, **fields: Any) -> "Span":
        """A span explicitly parented to this one, on any thread."""
        try:
            return Span(self._book, name, parent=self.id, **fields)
        except Exception:
            # Everything that would have nested under this span is now
            # unrecorded, and _NULL_SPAN has no book to count it on.
            _voided(self._book)
            return _NULL_SPAN

    def note(self, **fields: Any) -> None:
        """Add fields to the ``perf`` event this span will write."""
        try:
            self.fields.update(fields)
        except Exception:
            _lost(self._book, "span.note")

    @property
    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self._t0) * 1000.0

    def finish(self, ok: bool = True, **fields: Any) -> float:
        """Write the ``perf`` event. Idempotent; returns duration in ms."""
        try:
            if self._done:
                return 0.0
            self._done = True
            ms = round((time.perf_counter() - self._t0) * 1000.0, 3)
            payload = dict(self.fields)
            payload.update(fields)
            payload.update({"id": self.id, "parent": self.parent,
                            "name": self.name, "duration_ms": ms, "ok": bool(ok)})
            self._book._emit_raw("perf", payload)
            return ms
        except Exception:
            _lost(self._book, "perf")
            return 0.0


def _lost(book: "Logbook | None", what: str) -> None:
    """One event never reached the sink. Called from except branches,
    so it must not raise and must tolerate a bookless span."""
    if book is None:
        return
    try:
        book._drop(what)
    except Exception:
        pass


def _voided(book: "Logbook | None") -> None:
    """A span could not be opened; its whole subtree is unrecorded."""
    if book is None:
        return
    try:
        book._void_span()
    except Exception:
        pass


class _NullSpan(Span):
    """Returned when even span creation failed. Does nothing, safely."""

    def __init__(self) -> None:          # noqa: D107 - deliberately empty
        self._book = None
        self.name = "null"
        self.fields = {}
        self._t0 = time.perf_counter()
        self._done = True
        self._token = None
        self.id = ""
        self.parent = None
        self._opened = False

    def __enter__(self) -> "Span":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def __call__(self, func: Callable) -> Callable:
        return func

    @contextmanager
    def activate(self):
        yield self

    def child(self, name: str, **fields: Any) -> "Span":
        return self

    def note(self, **fields: Any) -> None:
        return None

    def finish(self, ok: bool = True, **fields: Any) -> float:
        return 0.0


_NULL_SPAN = _NullSpan()


# ── the recorder ───────────────────────────────────────────────────


class Logbook:
    """The recorder. Thread-safe; no public method ever raises.

    A Logbook with no sink is a working no-op, which is what the
    process-wide instance is before :func:`start_run` — GUI code can
    call ``logbook.click(...)`` unconditionally.
    """

    def __init__(self, sink: Callable[[str], None] | _FileSink | None = None, *,
                 str_cap: int = STR_CAP, path: Path | None = None) -> None:
        self._lock = threading.RLock()
        self._sink = sink
        self._path = Path(path) if path is not None else None
        self._str_cap = int(str_cap)
        self._seq = 0
        self._span_seq = 0
        self._t0 = time.perf_counter()
        self._started_ts = datetime.now(timezone.utc)
        self.dropped = 0
        self.spans_voided = 0
        self.drop_kinds: dict[str, int] = {}
        self.written = 0
        self.bytes = 0
        self._closed = False

    # -- introspection ---------------------------------------------
    @property
    def path(self) -> Path | None:
        sink = self._sink
        if isinstance(sink, _FileSink):
            return sink.path
        return self._path

    def is_running(self) -> bool:
        return self._sink is not None and not self._closed

    def stats(self) -> dict:
        return {"events": self.written, "dropped": self.dropped,
                "spans_voided": self.spans_voided,
                "drop_kinds": dict(self.drop_kinds),
                "bytes": self.bytes,
                "elapsed_s": round(time.perf_counter() - self._t0, 3),
                "path": str(self.path) if self.path else None}

    # -- internals -------------------------------------------------
    def _next_span_id(self) -> int:
        with self._lock:
            self._span_seq += 1
            return self._span_seq

    def _drop(self, what: str = "?") -> None:
        """Record one event that never reached the sink.

        Every loss path in this module funnels here, which is the
        whole point: ``dropped`` is only trustworthy if nothing loses
        an event behind its back. Called from the except branch of
        code that is already failing, so it swallows its own errors —
        a failure to count must not become a second exception.
        """
        try:
            with self._lock:
                self.dropped += 1
                self.drop_kinds[what] = self.drop_kinds.get(what, 0) + 1
        except Exception:
            pass

    def _void_span(self) -> None:
        """Record a span that could not be opened. Everything that
        would have nested under it is gone, and there is no object
        left to count those events on — so the span is the unit."""
        try:
            with self._lock:
                self.spans_voided += 1
                self.drop_kinds["span.voided"] = (
                    self.drop_kinds.get("span.voided", 0) + 1)
        except Exception:
            pass

    def _emit_raw(self, kind: str, fields: dict) -> bool:
        """Serialise and write one event. Returns True if it landed.

        Everything below the public surface funnels through here, and
        nothing it can throw escapes: a sink that fails costs an event
        (counted in ``dropped``), never the caller's call stack.
        """
        if self._sink is None or self._closed:
            return False
        try:
            cleaned = {}
            for k, v in fields.items():
                key = str(k)
                if key in _RESERVED:
                    key += "_"
                cleaned[key] = (REDACTED if _is_secret_key(key)
                                else _clean(v, self._str_cap, 0))
            now_mono = time.perf_counter() - self._t0
            stamp = datetime.now(timezone.utc).isoformat(
                timespec="milliseconds").replace("+00:00", "Z")
            thread_name = threading.current_thread().name
            cur = _current_span.get()
            with self._lock:
                sink = self._sink
                if sink is None or self._closed:
                    return False
                # Rotation first: its marker has to take a lower seq than
                # the event that triggered it, or the stitched run reads
                # out of order.
                if isinstance(sink, _FileSink) and sink.should_rotate():
                    previous = sink.path
                    new_path = sink.rotate()
                    self._seq += 1
                    sink.write(json.dumps({
                        "seq": self._seq, "t": round(now_mono, 3),
                        "ts": stamp, "kind": "run.rotate", "thread": thread_name,
                        "previous": str(previous), "path": str(new_path),
                    }, ensure_ascii=False))
                    self.written += 1
                self._seq += 1
                rec = {
                    "seq": self._seq,
                    "t": round(now_mono, 3),
                    "ts": stamp,
                    "kind": str(kind),
                    "thread": thread_name,
                }
                if cur and "id" not in cleaned:
                    rec["span"] = cur
                rec.update(cleaned)
                line = json.dumps(rec, ensure_ascii=False, default=str,
                                  allow_nan=False)
                if isinstance(sink, _FileSink):
                    sink.write(line)
                    self.bytes = sink.bytes
                else:
                    sink(line)
                    self.bytes += len(line) + 1
                self.written += 1
                return True
        except Exception:
            self._drop(str(kind))
            return False

    # -- public surface --------------------------------------------
    def log(self, kind: str, **fields: Any) -> None:
        """Record one event of any kind. Never raises."""
        self._emit_raw(kind, fields)

    def span(self, kind: str, **fields: Any) -> Span:
        """Open a measured span (see :class:`Span`). Never raises."""
        try:
            return Span(self, kind, **fields)
        except Exception:
            self._void_span()
            return _NULL_SPAN

    def close(self, **fields: Any) -> None:
        """Write ``run.end`` and close the file. Never raises."""
        try:
            if self._sink is None or self._closed:
                return
            end = {
                "events": self.written + 1, "dropped": self.dropped,
                "spans_voided": self.spans_voided,
                "bytes": self.bytes,
                "duration_s": round(time.perf_counter() - self._t0, 3),
                **fields}
            if self.drop_kinds:
                end.setdefault("drop_kinds", dict(self.drop_kinds))
            self._emit_raw("run.end", end)
            with self._lock:
                self._closed = True
                sink, self._sink = self._sink, None
            if isinstance(sink, _FileSink):
                sink.close()
        except Exception:
            self._drop("run.end")


# ── the process-wide recorder ──────────────────────────────────────

_BOOK = Logbook(sink=None)
_START_LOCK = threading.RLock()
_atexit_registered = False


def book() -> Logbook:
    """The process-wide recorder. Always a usable object."""
    return _BOOK


def start_run(*, argv: Iterable[str] | None = None, directory: Path | None = None,
              sink: Callable[[str], None] | None = None,
              keep_runs: int = KEEP_RUNS, max_bytes: int = MAX_BYTES,
              fsync: bool = False, hook_exceptions: bool = True,
              **extra: Any) -> Path | None:
    """Open a new run file and write ``run.start``. Never raises.

    Returns the path of the run file, or None if logging could not be
    started (in which case every other call in this module quietly
    becomes a no-op — the app still runs).
    """
    global _BOOK
    try:
        with _START_LOCK:
            if _BOOK.is_running():
                _BOOK.close(reason="restart")
            path = None
            if sink is None:
                d = Path(directory) if directory is not None else logs_dir()
                _prune_runs(d, keep_runs)
                path = _new_run_path(d)
                real_sink: Any = _FileSink(path, max_bytes=max_bytes, fsync=fsync)
                _write_latest_pointer(path)
                _prune_runs(d, keep_runs, current=path)
            else:
                real_sink = sink
            _BOOK = Logbook(real_sink, path=path)
        _BOOK.log("run.start",
                  version=_app_version(),
                  python=platform.python_version(),
                  platform=f"{platform.system()} {platform.release()}",
                  machine=platform.machine(),
                  pid=os.getpid(),
                  cwd=str(Path.cwd()),
                  executable=sys.executable,
                  argv=list(argv) if argv is not None else list(sys.argv),
                  frozen=bool(getattr(sys, "frozen", False)),
                  log_path=str(path) if path else None,
                  **extra)
        if hook_exceptions:
            install_excepthook()
        global _atexit_registered
        if not _atexit_registered:
            atexit.register(_atexit_close)
            _atexit_registered = True
        return path
    except Exception:
        return None


def _app_version() -> str:
    try:
        from . import __version__

        return str(__version__)
    except Exception:
        return "unknown"


def _atexit_close() -> None:
    try:
        _BOOK.close(reason="atexit")
    except Exception:
        pass


def end_run(**fields: Any) -> None:
    """Write ``run.end`` and close the current run. Never raises."""
    _BOOK.close(**fields)


def current_path() -> Path | None:
    """Path of the run file currently being written, if any."""
    try:
        return _BOOK.path
    except Exception:
        return None


# ── module-level helpers: the surface the GUI calls ────────────────
#
# Every one of these is a thin, never-raising wrapper. Signatures are
# keyword-friendly on purpose: extra keywords are recorded verbatim.


def log(kind: str, **fields: Any) -> None:
    """Record any event: ``log("ui.drag", handle="split", to=340)``."""
    _BOOK.log(kind, **fields)


def span(kind: str, **fields: Any) -> Span:
    """Open a measured span. Context manager, decorator, or manual."""
    return _BOOK.span(kind, **fields)


def click(widget: str = "", *, text: str = "", cls: str = "",
          window: str = "", x: int | None = None, y: int | None = None,
          **fields: Any) -> None:
    """A user click. ``widget`` is the Qt objectName."""
    _BOOK.log("ui.click", widget=widget, text=text, cls=cls, window=window,
              x=x, y=y, **fields)


def key(shortcut: str, *, action: str = "", window: str = "", **fields: Any) -> None:
    """A *shortcut* — never a keystroke.

    Raw typing is deliberately not recorded: that would be a
    keylogger, and it would capture passwords pasted into a field. The
    text the user actually sends is recorded whole by :func:`chat_user`.
    """
    _BOOK.log("ui.key", shortcut=shortcut, action=action, window=window, **fields)


def nav(to: str, *, frm: str = "", index: int | None = None, **fields: Any) -> None:
    """A page/tab change.

    The event field is ``from``; the parameter is ``frm`` because
    ``from`` is a Python keyword and cannot be one.
    """
    payload = {"from": frm, "to": to, "index": index}
    payload.update(fields)
    _BOOK.log("ui.nav", **payload)


def chat_user(text: str, **fields: Any) -> None:
    """What the user sent, whole."""
    _BOOK.log("chat.user", text=text, chars=len(text or ""), **fields)


def chat_ai(text: str, *, model: str = "", tokens: int | None = None,
            **fields: Any) -> None:
    """What the model answered, whole."""
    _BOOK.log("chat.ai", text=text, chars=len(text or ""), model=model,
              tokens=tokens, **fields)


def thinking(text: str, **fields: Any) -> None:
    """Reasoning/status text shown to the user while a turn runs."""
    _BOOK.log("chat.thinking", text=text, chars=len(text or ""), **fields)


def tool_call(name: str, args: Any = None, **fields: Any) -> None:
    """A tool the agent decided to run, with its arguments."""
    _BOOK.log("tool.call", name=name, args=args, **fields)


def tool_result(name: str, *, ok: bool = True, duration_ms: float | None = None,
                summary: Any = None, **fields: Any) -> None:
    """A tool's outcome. ``summary`` — not the payload.

    A schematic dump is megabytes; the log wants "42 components, 17
    nets". Truncation would keep the log honest either way, but a
    summary you chose is readable and a truncated blob is not — and
    scrubbing walks containers, so a 50-item nested payload costs
    ~200 us to record against ~20 us for a summary string.
    """
    _BOOK.log("tool.result", name=name, ok=bool(ok),
              duration_ms=(None if duration_ms is None else round(float(duration_ms), 3)),
              summary=summary, **fields)


def _file_event(kind: str, path: Any, **fields: Any) -> None:
    size = mtime = None
    try:
        p = Path(path)
        st = p.stat()
        size = st.st_size
        mtime = datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z")
        abs_path = str(p.resolve())
    except Exception:
        abs_path = str(path)
    _BOOK.log(kind, path=abs_path, size=size, mtime=mtime, **fields)


def file_open(path: Any, **fields: Any) -> None:
    """A file the app read. Absolute path, size and mtime are captured."""
    _file_event("file.open", path, **fields)


def file_write(path: Any, **fields: Any) -> None:
    """A file the app wrote. Call *after* the write so size is the new size."""
    _file_event("file.write", path, **fields)


def file_drop(path: Any, **fields: Any) -> None:
    """A file the user dragged onto the window."""
    _file_event("file.drop", path, **fields)


def state_change(what: str, before: Any = None, after: Any = None, **fields: Any) -> None:
    """Something changed: what it was, what it became."""
    _BOOK.log("state.change", what=what, before=before, after=after, **fields)


def error(exc: BaseException | None = None, *, where: str = "", message: str = "",
          **fields: Any) -> None:
    """An error, with its traceback if an exception object is given."""
    if exc is not None:
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        _BOOK.log("error", type=type(exc).__name__, message=message or str(exc),
                  where=where, traceback=tb, **fields)
    else:
        _BOOK.log("error", type="", message=message, where=where, **fields)


def render(what: str, *, duration_ms: float | None = None, **fields: Any) -> None:
    """A repaint/redraw finished."""
    _BOOK.log("render", what=what,
              duration_ms=(None if duration_ms is None else round(float(duration_ms), 3)),
              **fields)


def ai_connect(backend: str, *, ok: bool = True, model: str = "",
               base_url: str = "", **fields: Any) -> None:
    """A backend connection attempt. Any api_key keyword is redacted."""
    _BOOK.log("ai.connect", backend=backend, ok=bool(ok), model=model,
              base_url=base_url, **fields)


# ── uncaught exceptions ────────────────────────────────────────────

_hooked = False


def install_excepthook() -> None:
    """Record uncaught exceptions, then defer to the previous hook.

    Chained rather than replaced: whatever the app did with a crash
    before, it still does. Never raises.
    """
    global _hooked
    try:
        if _hooked:
            return
        _hooked = True
        prev = sys.excepthook

        def hook(exc_type, exc, tb):
            try:
                _BOOK.log("error", type=getattr(exc_type, "__name__", str(exc_type)),
                          message=str(exc), where="sys.excepthook", fatal=True,
                          traceback="".join(traceback.format_exception(exc_type, exc, tb)))
                # Deliberately NOT closed here. A Qt app SURVIVES an
                # uncaught exception — the dialog prints, the event
                # loop carries on — and it keeps working for hours.
                # Closing the book with the exception meant everything
                # the person did afterwards was unrecorded (2026-09-07:
                # one menu-click TypeError at 10:53:32, then an entire
                # session of design work with no ledger). The recorder
                # dies only when the process does (atexit).
            except Exception:
                # The crash event itself is what just went missing —
                # priority 2 of this module's contract. It has to show
                # up in run.end, or the post mortem of a crashed run
                # reads as a run that ended cleanly.
                _BOOK._drop("error")
            prev(exc_type, exc, tb)

        sys.excepthook = hook

        prev_thread = getattr(threading, "excepthook", None)

        def thread_hook(args):
            try:
                _BOOK.log("error", type=getattr(args.exc_type, "__name__", ""),
                          message=str(args.exc_value), where="threading.excepthook",
                          thread_name=getattr(args.thread, "name", ""),
                          traceback="".join(traceback.format_exception(
                              args.exc_type, args.exc_value, args.exc_traceback)))
            except Exception:
                _BOOK._drop("error")
            if prev_thread is not None:
                prev_thread(args)

        if prev_thread is not None:
            threading.excepthook = thread_hook
    except Exception:
        return
