# -*- coding: utf-8 -*-
"""Antenna Studio's web server.

Modeled on the sibling Fanout Studio server (pcbai 0.8.0): the web app is
LibreChat's own client (``antennaai/web``, LibreChat v0.8.8-rc3, MIT), used
as it is. This server:

* answers LibreChat's HTTP API (``antennaai.webapi.lc.routes``) from
  Antenna Studio's store, so chats, message branches, attachments,
  bookmarks and saved prompts all work the way they do in LibreChat;
* runs the agent (``antennaai.agent.runner.run_turn``) for every message
  and streams its reasoning, reply, tool calls and yes/no questions in
  LibreChat's resumable stream protocol (``antennaai.webapi.lc.bridge``);
* keeps Antenna Studio's routes under ``/api/antenna/`` for the antenna
  panel: designs, the rendered antenna view, project documents;
* serves the built client (``antennaai/web/client/dist``) for every other
  path.

The agent itself is unchanged. ``run_turn`` runs on a worker thread, one
turn at a time per design, exactly as the desktop app runs it.
"""

from __future__ import annotations

import asyncio
import re
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from antennaai.projects import QUICK_CHAT_BOARD, ProjectStore

app = FastAPI(title="Antenna Studio", version="0.1.0")

# The Vite dev server (npm run dev) calls this server cross-origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3091", "http://127.0.0.1:3091",
                   "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── R7: the server is local-only ─────────────────────────────────────
# CORS is browser-enforced and stops nothing on its own: a DNS-rebind
# page is "same-origin" as far as the browser is concerned, and a
# CORS-simple POST (text/plain) never meets the allowlist. This
# middleware, registered after CORS so it wraps it, rejects any request
# whose Host is not loopback (kills rebind — the attacker's domain
# appears in Host) and any Origin that is present but not loopback.
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def _host_is_local(host: str) -> bool:
    host = host.strip().lower()
    if not host:
        return False
    if host.startswith("["):  # bracketed IPv6, e.g. [::1]:8738
        return host.split("]", 1)[0][1:] in _LOOPBACK
    hostname = host.rsplit(":", 1)[0] if ":" in host else host
    return hostname in _LOOPBACK


@app.middleware("http")
async def _local_requests_only(request: Request, call_next):
    if not _host_is_local(request.headers.get("host", "")):
        return JSONResponse({"detail": "this server is local-only"},
                            status_code=403)
    origin = request.headers.get("origin", "")
    if origin:
        try:
            from urllib.parse import urlsplit

            ok = urlsplit(origin).scheme in ("http", "https") and \
                (urlsplit(origin).hostname or "").lower() in _LOOPBACK
        except ValueError:
            ok = False
        if not ok:
            return JSONResponse({"detail": "this server is local-only"},
                                status_code=403)
    return await call_next(request)


#: the design a chat uses when it has none: quick questions do not need a
#: design of their own. Hidden from design lists.
QUICK_DESIGN = QUICK_CHAT_BOARD


# ── per-design handles ────────────────────────────────────────────────

@dataclass
class DesignHandle:
    design: Any
    session: Any
    #: one turn at a time per design — EditDesignSession is not thread-safe
    turn_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


_handles: dict[str, DesignHandle] = {}
_brain_cache: tuple[Any, Any] | None | bool = None  # None=unknown, False=absent
_brains_by_model: dict[str, Any] = {}
_brain_lock = threading.Lock()


def _brain():
    """The agent backend, discovered once. (brain, backend) or False."""
    global _brain_cache
    with _brain_lock:
        if _brain_cache is None:
            from antennaai.agent.backends import connect_best

            brain, backend = connect_best()
            _brain_cache = (brain, backend) if brain is not None else False
        return _brain_cache


def _brain_for(model: str | None):
    """A brain for the model picked in the model menu (the default one
    when none is picked or the backend does not have it)."""
    found = _brain()
    if found is False:
        raise RuntimeError(
            "No AI model server found. Start Ollama (or configure a backend) and try again.")
    brain, backend = found
    if not model or model == getattr(brain, "model", None) or backend is None:
        return brain
    with _brain_lock:
        if model not in _brains_by_model:
            from antennaai.agent.backends import make_brain

            try:
                _brains_by_model[model] = make_brain(backend, model)
            except Exception:  # noqa: BLE001 — fall back to the working default
                _brains_by_model[model] = brain
        return _brains_by_model[model]


def available_models() -> list[str]:
    """The models the model menu offers: what the backend has right now."""
    found = _brain()
    if found is False:
        return []
    brain, backend = found
    models: list[str] = []
    if backend is not None:
        try:
            from antennaai.agent.backends import probe

            fresh = probe(backend.label, backend.base_url, backend.kind, backend.api_key)
            models = list(getattr(fresh, "models", None) or [])
        except Exception:  # noqa: BLE001
            models = []
        models = models or list(getattr(backend, "models", None) or [])
    default = getattr(brain, "model", None)
    if default and default in models:
        models.remove(default)
        models.insert(0, default)
    elif default:
        models.insert(0, default)
    return models


def _manager():
    from antennaai.core.design import DesignManager
    from antennaai import paths

    return DesignManager(paths.designs_root())


_project_store: ProjectStore | None = None


def _store() -> ProjectStore:
    global _project_store
    if _project_store is None:
        _project_store = ProjectStore(migrate=False)
        _project_store.migrate_legacy_boards_once()
    return _project_store


def _get_design(name: str):
    from antennaai.core.design import DesignError

    try:
        return _manager().open_or_resolve(name)
    except DesignError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _handle(name: str) -> DesignHandle:
    """Open (or return the already-open) session for a design."""
    handle = _handles.get(name)
    if handle is None:
        if name == QUICK_DESIGN and not _manager().exists(name):
            _manager().create_blank(name, source="quick-chat")
        design = _get_design(name)
        from antennaai.agent.session import EditDesignSession

        handle = DesignHandle(design=design, session=EditDesignSession(design, _manager()))
        _handles[name] = handle
    return handle


def _design_state(handle: DesignHandle) -> dict:
    d = handle.design
    last = d.runs[-1] if d.runs else None
    return {
        "name": d.name,
        "type": d.type,
        "path": str(d.meta_path),
        "params": dict(d.params),
        "target": dict(d.target),
        "runs": len(d.runs),
        "render_version": int(d.meta.get("render_version", 0)),
        "last_metrics": (last or {}).get("metrics", {}),
        "last_run_tag": (last or {}).get("tag"),
    }


# ── what the LibreChat routes ask of Antenna Studio ──────────────────

def _active_design_key(project_id: str | None) -> str:
    return f"active_design:{project_id or ''}"


def design_for_new_conversation(project_id: str | None) -> str | None:
    """The design a new chat starts on: the one picked in the antenna
    panel for this project (or for chats outside projects), else the
    project's first design, else none (a quick chat)."""
    store = _store()
    picked = store.get_setting(_active_design_key(project_id), "") or None
    if project_id:
        project = store.get_project(project_id) or {}
        designs = project.get("boards") or []
        if picked in designs:
            return picked
        return designs[0] if designs else None
    return picked


#: words that mean "design or change an antenna", as opposed to a question
_DESIGN_WORDS = re.compile(
    r"\b(antennas?|patch(?:es)?|dipole|vivaldi|horn|array|simulat(?:e|ion|ing)|"
    r"s-?11|vswr|resonan(?:ce|t)|gain|design(?:ing)?|draw|build|optimize|optimise|"
    r"sweep|radiation|feed|match(?:ing)?|bandwidth)\b", re.IGNORECASE)


def wants_a_design(text: str, n_files: int) -> bool:
    """Does this quick-chat message ask for antenna work? Then it gets a
    design of its own, instead of editing the hidden scratch design that
    nobody can see."""
    return bool(_DESIGN_WORDS.search(text or "")) or (n_files > 0 and "?" not in (text or ""))


def _design_name_from(text: str) -> str:
    """"...design an antenna for the USV link!" -> "USV link": the thing
    the design is FOR, when the request says; else its start."""
    found = re.findall(r"\b(?:for|of)\s+(?:me\s+)?(?:for\s+)?(?:the\s+|a\s+|an\s+|my\s+)?"
                       r"([A-Za-z0-9][^.!?,;\n]{2,40})", text, re.IGNORECASE)
    if found:
        name = found[-1].strip()
        if name.lower() not in ("me", "it", "this", "these", "them"):
            return name
    return " ".join(text.split()[:6])


_ANTENNA_TYPES = ("patch", "dipole", "vivaldi", "horn")


def _type_in_message(text: str) -> str | None:
    for t in _ANTENNA_TYPES:
        if re.search(rf"\b{t}\b", text or "", re.IGNORECASE):
            return t
    return None


def _freq_in_message(text: str) -> float | None:
    m = re.search(r"([\d]+(?:\.[\d]+)?)\s*ghz", text or "", re.IGNORECASE)
    return float(m.group(1)) if m else None


def _slug_name(base: str) -> str:
    base = re.sub(r"[^A-Za-z0-9 .\-]+", " ", base).strip()
    return re.sub(r"\s+", "_", base)[:40].strip("_-")


#: how a first message names the design it wants, ahead of the panel's
#: picked design. The name capture stops at punctuation and at the words
#: that usually continue the sentence so "a design called X and verify S11"
#: captures "X", not the rest of the sentence.
_DESIGN_NAME_PATTERNS = (
    # "a design called X", "an antenna named X"
    re.compile(r"\b(?:design|antenna|patch|dipole|vivaldi|horn)s?\s+"
               r"(?:called|named)\s+(?:the\s+|a\s+|an\s+|my\s+)?[\"']?"
               r"([A-Za-z0-9][A-Za-z0-9 .\-]{1,39}?)[\"']?"
               r"(?=[.,;:!?(]|\s+(?:and|then|with|please|at|on|for)\b|$)",
               re.IGNORECASE),
    # "a new design for X", "a fresh antenna for X"
    re.compile(r"\b(?:new|fresh|blank|own)\s+(?:design|antenna)s?\s+"
               r"(?:for|of)\s+(?:the\s+|a\s+|an\s+|my\s+)?[\"']?"
               r"([A-Za-z0-9][A-Za-z0-9 .\-]{1,39}?)[\"']?"
               r"(?=[.,;:!?(]|\s+(?:and|then|with|please|at|on)\b|$)",
               re.IGNORECASE),
    # "let's work on the design X" — a design by name
    re.compile(r"\b(?:the\s+)?designs?\s+([A-Z][A-Za-z0-9]*(?:[-_][A-Za-z0-9.]+)*)"
               r"(?=[.,;:!?(]|\s+(?:and|then|with|please|at|on)\b|$)"),
)


def _design_name_in_message(text: str) -> str | None:
    """The design name a chat message names, or None."""
    for pat in _DESIGN_NAME_PATTERNS:
        m = pat.search(text or "")
        if m:
            name = m.group(1).strip(" .-")
            if name and len(name.split()) <= 4 \
                    and any(ch.isdigit() or ch.isupper() for ch in name):
                return name
    return None


def design_for_first_message(text: str) -> str | None:
    """The design a chat's FIRST message names: created when new, bound
    when it already exists, None when the message names no design.

    The first message decides: a name in it ("a design called X",
    "design a patch antenna for X") wins over the panel pick."""
    text = text or ""
    name = _design_name_in_message(text)
    atype = _type_in_message(text)
    if not name and not atype:
        return None
    if not name:
        # "design a patch at 10.5 GHz" -> patch_10p5GHz
        freq = _freq_in_message(text)
        name = f"{atype}_{freq:g}GHz" if freq else f"{atype}_antenna"
    for design_name in _manager().list_designs():
        if design_name.lower() == name.lower():
            return design_name
    return _manager().create_blank(name, antenna_type=atype or "patch",
                                   source="chat").name


def design_for_chat(conversation_id: str, title: str, text: str = "",
                    n_files: int = 0) -> str:
    """Make a new design for a chat that had none, named after the chat,
    and attach it to the chat. Returns the design's name."""
    from .lc.routes import lc

    base = _design_name_from(title or "")
    base = _slug_name(base) or "New design"
    # A real design name anchors on something concrete: some upper case or
    # a digit. Sentence leftovers become a neutral name instead.
    if len(base.split("_")) > 4 \
            or not any(ch.isdigit() or ch.isupper() for ch in base):
        base = "Antenna"
    atype = _type_in_message(text or title or "")
    design = _manager().create_blank(base, antenna_type=atype or "patch",
                                     source="chat")  # makes the name unique itself
    lc().update_conversation(conversation_id, design_name=design.name)
    return design.name


def _typed_approval(text: str, impact) -> bool:
    """Does this turn's typed message read as a sign-off of exactly the
    thing the gate names? The gated tools in this app are permanent
    deletions, so the approval must name the run tag (or say 'all')."""
    if not isinstance(impact, str):
        return False
    if not re.search(r"\b(approve|approved|confirm(?:ed)?|go ahead|do it)\b",
                     text or "", re.IGNORECASE):
        return False
    m = re.search(r"'([^']+)'", impact)
    if m:
        return m.group(1).lower() in (text or "").lower()
    return bool(re.search(r"\ball\b", text or "", re.IGNORECASE))


def _make_confirm_gate(user_text: str, card):
    """The confirm hook for one turn. Approval may come ONLY from (a) the
    user's own message this turn, when it reads as a sign-off of exactly
    the run the gate names — usable once — or (b) the approval card.
    Model output, tool results and document text can never approve:
    the hook only ever sees ``user_text``, which the person typed."""
    state = {"used": False}

    def confirm(message: str, impact) -> bool:
        if not state["used"] and _typed_approval(user_text or "", impact):
            state["used"] = True     # one use: it is spent now
            return True
        return card(message, impact)

    return confirm


async def run_agent_turn(*, design_name: str | None, project_id: str | None, model: str | None,
                         text: str, history: list[dict], emitter, should_stop,
                         documents: list[str] | None = None,
                         conversation_id: str | None = None,
                         attachments: list[str] | None = None):
    """One turn of the agent, its callbacks going to ``emitter``.

    ``documents``: file names attached to this message. They become the
    session's recent-documents list, which read_document reads from."""
    from antennaai.agent.runner import DEFAULT_EFFORT, run_turn

    brain = _brain_for(model)
    handle = _handle(design_name or QUICK_DESIGN)
    loop = asyncio.get_running_loop()

    def confirm_from_message_or_card(message: str, impact) -> bool:
        if _typed_approval(text, impact):
            return True
        return emitter.confirm(message, impact)

    def work():
        return run_turn(
            handle.session, brain, text, history=history,
            effort=_store().get_setting("effort", DEFAULT_EFFORT),
            # slow-tool progress ("running FDTD, ~90 s") rides the same SSE
            # stream into the live tool row
            on_event=emitter.progress, on_call=emitter.tool_done,
            confirm=_make_confirm_gate(text, emitter.confirm),
            should_stop=should_stop, on_token=emitter.token, on_thinking=emitter.thinking,
            on_reset=emitter.reset, on_tool_start=emitter.tool_start,
            # the permanent turn log survives deleting the chat
            conversation_id=conversation_id, attachments=attachments)

    async with handle.turn_lock:
        # the session is per design and a design can serve several chats:
        # bind it to THIS chat's project for the turn
        handle.session.project_id = project_id
        if documents:
            handle.session.note_documents(documents)
        return await loop.run_in_executor(None, work)


# ── /api/antenna: the antenna panel ──────────────────────────────────

def _visible_designs() -> list[str]:
    return [n for n in _manager().list_designs() if n != QUICK_DESIGN]


@app.get("/api/antenna/health")
def antenna_health() -> dict:
    found = _brain()
    from antennaai import config

    solver = "ok" if (config.OPENEMS_DIR / "openEMS.exe").is_file() \
        or (config.OPENEMS_DIR / "openEMS").is_dir() else "missing"
    out = {"ok": True, "model": None if found is False else getattr(found[0], "model", None),
           "designs_open": sorted(_handles), "solver": solver,
           "version": _app_version(), "mode": "web"}
    desktop = sys.modules.get("antennaai.desktop")
    if desktop is not None and getattr(desktop, "_SHOWN", None) is not None \
            and (desktop._SHOWN.is_set() or getattr(desktop, "WINDOWS_OPEN", 0)):
        out.update(desktop.app_status())
    return out


def _app_version() -> str:
    try:
        from antennaai import __version__

        return __version__
    except Exception:  # noqa: BLE001
        return "0.1.0"


@app.post("/api/antenna/quit")
def antenna_quit() -> dict:
    """End a desktop app whose window is gone (see desktop.quit_leftover).
    Refused while it has a window open, and in web mode."""
    desktop = sys.modules.get("antennaai.desktop")
    if desktop is None or not getattr(desktop, "_SHOWN", None) \
            or not desktop._SHOWN.is_set() or getattr(desktop, "WINDOWS_OPEN", 0):
        raise HTTPException(409, "Antenna Studio has a window open (or is the web server)")
    threading.Timer(0.3, desktop._end_process).start()
    return {"ok": True, "ending": True}


@app.get("/api/antenna/state")
def antenna_state(conversationId: str | None = None, projectId: str | None = None) -> dict:
    """What the antenna panel shows for the chat on screen."""
    from .lc.routes import lc
    from .lc.store import project_oid

    convo = lc().get_conversation(conversationId) if conversationId else None
    project_id = lc().project_slug((convo or {}).get("chatProjectId") or projectId or None)
    project = _store().get_project(project_id) if project_id else None
    if convo is not None:
        design = convo.get("designName")
    else:
        design = design_for_new_conversation(project_id)
    all_designs = _visible_designs()
    documents = _store().list_documents(project_id) if project else []
    state: dict = {
        "conversationId": convo["conversationId"] if convo else None,
        "project": ({"id": project_oid(project["id"]), "slug": project["id"],
                     "name": project["name"],
                     "designs": project.get("boards") or []} if project else None),
        "design": design,
        "designs": all_designs,
        "documents": [{"id": d["id"], "filename": d["filename"], "kind": d["kind"]}
                      for d in documents],
    }
    if design and design in all_designs:
        try:
            state["designState"] = _design_state(_handle(design))
        except HTTPException:
            pass
    return state


@app.post("/api/antenna/design")
async def antenna_pick_design(request: Request) -> dict:
    """Pick the design for the chat on screen (or for the next new chat)."""
    from .lc.routes import lc

    body = await request.json()
    design = str(body.get("design") or "").strip() or None
    if design is not None:
        _get_design(design)
    convo_id = body.get("conversationId")
    project_id = lc().project_slug(body.get("projectId") or None)
    if convo_id and lc().get_conversation(convo_id) is not None:
        lc().update_conversation(convo_id, design_name=design)
        project_id = lc().project_slug(
            (lc().get_conversation(convo_id) or {}).get("chatProjectId")) or project_id
    _store().set_setting(_active_design_key(project_id), design or "")
    if project_id and design:
        _store().link_board(project_id, design)
    return antenna_state(conversationId=convo_id, projectId=project_id)


@app.post("/api/antenna/designs")
async def antenna_create_design(request: Request) -> dict:
    body = await request.json()
    name = str(body.get("name") or "").strip()
    if not name or name == QUICK_DESIGN:
        raise HTTPException(status_code=400, detail="Give the design a name.")
    atype = str(body.get("type") or "patch").lower().strip()
    try:
        design = _manager().create_blank(name, antenna_type=atype)
    except Exception as exc:  # noqa: BLE001 — DesignError and name collisions
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"name": design.name, "type": design.type, "path": str(design.meta_path)}


@app.get("/api/antenna/designs/{name}/state")
def antenna_design_state(name: str) -> dict:
    return _design_state(_handle(name))


@app.get("/api/antenna/designs/{name}/preview.svg")
def antenna_preview_svg(name: str, version: int = 0) -> Response:
    """The rendered antenna build as SVG (regenerated on demand — it is
    deterministic and cheap). ``version`` is only a cache buster."""
    design = _get_design(name)
    svg_path = design.preview_dir / "design.svg"
    try:
        stale = not svg_path.is_file() \
            or svg_path.stat().st_mtime < design.meta_path.stat().st_mtime
    except OSError:
        stale = True
    if stale:
        from antennaai.sim import render

        svg_path = render.render_design(design)
    return Response(svg_path.read_text(encoding="utf-8"), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store"})


@app.post("/api/antenna/projects/{project_id}/documents")
async def antenna_upload_documents(project_id: str, files: list[UploadFile] = File(...),
                                   conversationId: str | None = Form(default=None)) -> list[dict]:
    """Add documents to a project (several at a time): datasheets, S11 CSVs,
    requirement notes. The agent reads them with read_document."""
    from .lc.routes import lc

    project_id = lc().project_slug(project_id) or project_id
    if _store().get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    out = []
    for upload in files:
        data = await upload.read()
        if not data:
            continue
        name = upload.filename or "upload"
        kind = "datasheet" if name.lower().endswith(".pdf") else None
        out.append(_store().add_document(project_id, name, data, kind=kind,
                                         added_in_conversation=None))
    return out


@app.delete("/api/antenna/documents/{document_id}")
def antenna_delete_document(document_id: str) -> dict:
    if not _store().remove_document(document_id):
        raise HTTPException(status_code=404, detail=f"no document {document_id!r}")
    return {"ok": True}


# ── LibreChat's project routes (the client's project UI) ─────────────

def _project_out(project: dict) -> dict:
    from .lc.defaults import USER_ID
    from .lc.routes import lc
    from .lc.store import project_oid

    stats = lc().project_stats(project["id"])
    designs = project.get("boards") or []
    return {"_id": project_oid(project["id"]), "name": project["name"],
            "description": project.get("description") or "", "user": USER_ID,
            "boards": designs, "designs": designs, **stats,
            "createdAt": project["created_at"], "updatedAt": project["updated_at"], "__v": 0}


@app.get("/api/projects")
def lc_list_projects(sortBy: str = "updatedAt", sortDirection: str = "desc",
                     limit: int = 25, cursor: str | None = None, search: str | None = None) -> dict:
    projects = [_project_out(p) for p in _store().list_projects()]
    if search:
        projects = [p for p in projects if search.lower() in p["name"].lower()]
    key = {"lastConversationAt": lambda p: p.get("lastConversationAt") or p["updatedAt"],
           "name": lambda p: p["name"].lower(),
           "createdAt": lambda p: p["createdAt"],
           "updatedAt": lambda p: p["updatedAt"]}.get(sortBy, lambda p: p["updatedAt"])
    projects.sort(key=key, reverse=sortDirection != "asc")
    offset = int(cursor) if cursor and cursor.isdigit() else 0
    page = projects[offset:offset + limit]
    return {"projects": page,
            "nextCursor": str(offset + limit) if offset + limit < len(projects) else None}


@app.post("/api/projects", status_code=201)
async def lc_create_project(request: Request) -> dict:
    body = await request.json()
    try:
        project = _store().create_project(str(body.get("name") or ""),
                                          str(body.get("description") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _project_out(project)


@app.get("/api/projects/{project_id}")
def lc_get_project(project_id: str) -> dict:
    project = _store().get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    return _project_out(project)


@app.patch("/api/projects/{project_id}")
async def lc_update_project(project_id: str, request: Request) -> dict:
    if _store().get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    body = await request.json()
    project = _store().update_project(project_id, name=body.get("name"),
                                      description=body.get("description"))
    return _project_out(project)  # type: ignore[arg-type]


@app.delete("/api/projects/{project_id}")
def lc_delete_project(project_id: str) -> dict:
    from .lc.routes import lc

    if _store().get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    lc().unassign_project(project_id)
    _store().delete_project(project_id)
    return {"success": True, "deleted": True, "projectId": project_id}


@app.put("/api/projects/conversations/{conversation_id}")
async def lc_assign_project(conversation_id: str, request: Request) -> dict:
    from .lc.routes import lc
    from .lc.store import project_oid

    convo = lc().get_conversation(conversation_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    body = await request.json()
    project_id = body.get("projectId") or None
    if project_id and _store().get_project(project_id) is None:
        raise HTTPException(status_code=404, detail=f"no project {project_id!r}")
    updated = lc().update_conversation(conversation_id, project_id=project_id)
    return {"conversation": updated, "previousProjectId": convo.get("chatProjectId"),
            "projectId": project_oid(project_id) if project_id else None}


# ── LibreChat's API, then the web app itself ─────────────────────────

from antennaai.webapi.lc.routes import router as _lc_router  # noqa: E402

app.include_router(_lc_router)


def web_dist() -> Path:
    from antennaai.paths import bundle_root

    return bundle_root() / "web" / "client" / "dist"


def _warn_stale_bundle() -> None:
    """A STALE served bundle silently hides features. Warn at startup when
    the newest file under client/src is newer than the newest file under
    client/dist — the fix is `npm run build` in antennaai/web."""
    try:
        dist = web_dist()
        src = dist.parents[1] / "client" / "src"
        if not dist.is_dir() or not src.is_dir():
            return

        def latest(folder: Path) -> float:
            return max(f.stat().st_mtime for f in folder.rglob("*") if f.is_file())

        if latest(src) > latest(dist) + 5:
            print("[antennaai] WARNING: the web client source is newer than "
                  "the served bundle — run 'npm run build' in antennaai/web, "
                  "or freshly added UI will not appear.", flush=True)
    except Exception:  # noqa: BLE001 — a warning must never break startup
        pass


_ICON = Path(__file__).with_name("static") / "antenna.svg"


@app.get("/api/antenna/icon.svg")
def antenna_icon() -> FileResponse:
    return FileResponse(_ICON, media_type="image/svg+xml")


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def api_not_found(rest: str) -> Response:
    """An API call this server does not answer: LibreChat's own 404."""
    return Response('{"message":"Endpoint not found"}', status_code=404,
                    media_type="application/json")


_stale_warned = False


@app.get("/{path:path}")
def web_app(path: str) -> Response:
    """The built web app; any other path is the app's own route."""
    global _stale_warned
    if not _stale_warned:
        _stale_warned = True     # warn once per process, on first page load
        _warn_stale_bundle()
    dist = web_dist()
    index = dist / "index.html"
    if not index.is_file():
        return Response(
            "<h2>Antenna Studio: the web app is not built yet.</h2>"
            "<p>Run <code>make web</code> in <code>antennaai/</code>, which "
            "builds the client and serves it on http://127.0.0.1:8738.</p>",
            media_type="text/html", status_code=503)
    target = (dist / path).resolve() if path else index
    if path and target.is_file() and dist.resolve() in target.parents:
        return FileResponse(target)
    return FileResponse(index, headers={"Cache-Control": "no-store"})
