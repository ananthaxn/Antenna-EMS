"""LibreChat's HTTP API, served by Antenna Studio.

The web app in ``antennaai/web`` is LibreChat v0.8.8-rc3's own client,
used as it is. This router answers the calls that client makes, in the
shapes LibreChat's server uses (recorded from a real v0.8.8-rc3 server),
backed by Antenna Studio's store and Antenna Studio's agent instead of
MongoDB and LangChain.

Routes the client may call for features Antenna Studio switches off
(agents, MCP, sharing, memories) answer with LibreChat's own "empty"
shapes so the client stays quiet. Antenna Studio's own routes (the
panel, the icon, and everything under ``/api/antenna/``) live in the app
module, not here.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import threading
import uuid
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from . import defaults
from .bridge import TurnEmitter
from .jobs import PROTOCOL, Job, JobManager
from .store import NO_PARENT, LCStore
from antennaai.paths import data_root  # the quick-chat documents folder

router = APIRouter()
jobs = JobManager()
_tasks: set = set()
_lc: LCStore | None = None


def core():
    """The core app module (imported late: it includes this router)."""
    from antennaai.webapi import app as core_app

    return core_app


_lc_lock = threading.Lock()


def lc() -> LCStore:
    """The one LCStore. Made under a lock: the page's first burst of
    requests runs on several threads, and two of them creating it at
    once both tried to add the same new column (2026-09-24: "duplicate
    column name: intake", and the projects list failed to load)."""
    global _lc
    store = core()._store()
    if _lc is None or _lc.projects is not store:
        with _lc_lock:
            if _lc is None or _lc.projects is not store:
                _lc = LCStore(store)
    return _lc


def _version() -> str:
    try:
        from antennaai import __version__

        return f"Antenna {__version__}"
    except Exception:  # noqa: BLE001
        return "Antenna"


async def _json(request: Request) -> dict:
    # R7: Starlette parses the body as JSON regardless of Content-Type,
    # so a cross-site page could POST JSON as text/plain - a
    # CORS-safelisted type that needs no preflight. Requiring
    # application/json forces any browser attempt into a preflight,
    # which the CORS allowlist then rejects.
    ctype = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if ctype != "application/json":
        raise HTTPException(status_code=415, detail="expected application/json")
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


# ── log-in, the user, config ─────────────────────────────────────────

def _auth() -> dict:
    return {"token": "antenna-local", "user": defaults.user()}


@router.post("/api/auth/refresh")
@router.post("/api/auth/login")
def auth_refresh() -> dict:
    return _auth()


@router.post("/api/auth/logout")
def auth_logout() -> dict:
    return {"message": "Logout successful"}


@router.get("/api/user")
def user() -> dict:
    return defaults.user()


@router.get("/api/user/terms")
def user_terms() -> dict:
    return {"termsAccepted": True}


@router.get("/api/roles/{name}")
def role(name: str) -> dict:
    return defaults.role(name)


@router.get("/api/config")
def config() -> dict:
    return defaults.config(_version())


@router.get("/api/banner")
def banner() -> Response:
    return Response(status_code=200)


@router.get("/api/balance")
def balance() -> dict:
    return {}


@router.get("/health")
def health() -> Response:
    return Response("OK", media_type="text/plain")


# ── models ───────────────────────────────────────────────────────────

@router.get("/api/endpoints")
def endpoints() -> dict:
    return defaults.endpoints()


@router.get("/api/endpoints/token-config")
def token_config() -> dict:
    return {}


@router.get("/api/models")
def models() -> dict:
    return {defaults.ENDPOINT: core().available_models()}


@router.get("/api/keys")
def keys() -> dict:
    return {"expiresAt": None}


@router.get("/api/presets")
def presets() -> list:
    return []


# ── features Antenna Studio does not use: LibreChat's empty answers ──

@router.get("/api/agents")
def agents_list() -> dict:
    return {"object": "list", "data": [], "first_id": None, "last_id": None,
            "has_more": False, "after": None}


@router.get("/api/agents/tools/web_search/auth")
def web_search_auth() -> dict:
    return {"authenticated": False, "authTypes": [], "rerankerType": "none"}


@router.get("/api/agents/tools/calls")
def tool_calls() -> list:
    return []


@router.get("/api/agents/tools")
def agent_tools() -> list:
    return []


@router.get("/api/agents/chat/queued-turns")
@router.get("/api/agents/chat/queued-turns/{conversation_id}")
def queued_turns(conversation_id: str | None = None) -> dict:
    return {"queuedTurns": []}


@router.get("/api/mcp/servers")
def mcp_servers() -> dict:
    return {}


@router.get("/api/mcp/tools")
def mcp_tools() -> dict:
    return {"servers": {}}


@router.get("/api/mcp/connection/status")
def mcp_status() -> dict:
    return {"success": True, "connectionStatus": {}}


@router.get("/api/permissions/mcpServer/effective/all")
def mcp_permissions() -> dict:
    return {}


@router.get("/api/user/settings/favorites")
@router.get("/api/user/settings/pinned-order")
def user_settings_lists() -> list:
    return []


@router.get("/api/user/settings/skills/active")
def skill_states() -> dict:
    return {}


@router.get("/api/files/speech/config/get")
def speech_config() -> dict:
    return {"sttExternal": False, "ttsExternal": False}


@router.get("/api/share/link/{conversation_id}")
def share_link(conversation_id: str) -> dict:
    return {"success": False, "shareId": None, "conversationId": conversation_id}


@router.get("/api/categories")
def prompt_categories() -> list:
    return []


# ── conversations ────────────────────────────────────────────────────

def _convo_or_404(conversation_id: str) -> dict:
    convo = lc().get_conversation(conversation_id)
    if convo is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return convo


def _truthy(value: str | None) -> bool | None:
    if value is None:
        return None
    return value.lower() in ("1", "true", "yes")


@router.get("/api/convos")
def list_convos(request: Request, cursor: str | None = None, limit: int = 25,
                isArchived: str | None = None, pinned: str | None = None,
                sortBy: str = "updatedAt", sortDirection: str = "desc",
                search: str | None = None, projectId: str | None = None) -> dict:
    tags = request.query_params.getlist("tags") or request.query_params.getlist("tags[]")
    convos, nxt = lc().list_conversations(
        project_id=lc().project_slug(projectId) if projectId else None, archived=bool(_truthy(isArchived)), pinned=_truthy(pinned),
        tags=tags or None, search=search, order=sortBy, direction=sortDirection,
        limit=limit, cursor=cursor)
    return {"conversations": convos, "nextCursor": nxt}


@router.get("/api/convos/gen_title/{conversation_id}")
def gen_title(conversation_id: str) -> dict:
    convo = _convo_or_404(conversation_id)
    return {"title": convo["title"]}


@router.get("/api/convos/{conversation_id}")
def get_convo(conversation_id: str) -> dict:
    return _convo_or_404(conversation_id)


@router.post("/api/convos/update", status_code=201)
async def update_convo(request: Request) -> dict:
    arg = (await _json(request)).get("arg") or {}
    cid = str(arg.get("conversationId") or "")
    _convo_or_404(cid)
    fields = {}
    if "title" in arg:
        fields["title"] = str(arg["title"] or "").strip() or "New Chat"
    return lc().update_conversation(cid, **fields)  # type: ignore[return-value]


@router.post("/api/convos/archive")
async def archive_convo(request: Request) -> dict:
    arg = (await _json(request)).get("arg") or {}
    cid = str(arg.get("conversationId") or "")
    _convo_or_404(cid)
    return lc().update_conversation(cid, is_archived=bool(arg.get("isArchived")))  # type: ignore


@router.post("/api/convos/pin")
async def pin_convo(request: Request) -> dict:
    arg = (await _json(request)).get("arg") or {}
    cid = str(arg.get("conversationId") or "")
    _convo_or_404(cid)
    return lc().update_conversation(cid, pinned=bool(arg.get("pinned")))  # type: ignore


@router.delete("/api/convos", status_code=201)
async def delete_convo(request: Request) -> dict:
    arg = (await _json(request)).get("arg") or {}
    cid = str(arg.get("conversationId") or "")
    deleted = lc().delete_conversation(cid) if cid else False
    return {"acknowledged": True, "deletedCount": 1 if deleted else 0,
            "messages": {"acknowledged": True}, "conversationIds": [cid] if deleted else []}


@router.delete("/api/convos/all", status_code=201)
def delete_all_convos() -> dict:
    convos, _ = lc().list_conversations(limit=100000)
    archived, _ = lc().list_conversations(limit=100000, archived=True)
    ids = [c["conversationId"] for c in convos + archived]
    for cid in ids:
        lc().delete_conversation(cid)
    return {"acknowledged": True, "deletedCount": len(ids), "conversationIds": ids}


@router.post("/api/convos/duplicate", status_code=201)
async def duplicate_convo(request: Request) -> dict:
    body = await _json(request)
    source = _convo_or_404(str(body.get("conversationId") or ""))
    new_id = str(uuid.uuid4())
    convo = lc().ensure_conversation(new_id, project_id=lc().project_slug(source.get("chatProjectId")),
                                     design_name=source.get("designName"),
                                     endpoint=source.get("endpoint"),
                                     endpoint_type=source.get("endpointType"),
                                     model=source.get("model"),
                                     title=f"{source['title']} (copy)")
    remap: dict[str, str] = {NO_PARENT: NO_PARENT}
    for msg in lc().list_messages(source["conversationId"]):
        remap[msg["messageId"]] = str(uuid.uuid4())
    for msg in lc().list_messages(source["conversationId"]):
        copy = dict(msg, messageId=remap[msg["messageId"]], conversationId=new_id,
                    parentMessageId=remap.get(msg.get("parentMessageId") or NO_PARENT, NO_PARENT))
        lc().save_message(copy)
    return {"conversation": convo, "messages": lc().list_messages(new_id)}


# ── messages ─────────────────────────────────────────────────────────

@router.get("/api/messages")
def search_messages(conversationId: str | None = None, search: str | None = None,
                    cursor: str | None = None, pageSize: int = 25) -> dict:
    if conversationId:
        return {"messages": lc().list_messages(conversationId), "nextCursor": None}
    if not search:
        return {"messages": [], "nextCursor": None}
    needle = search.lower()
    hits: list[dict] = []
    convos, _ = lc().list_conversations(limit=100000)
    for convo in convos:
        for msg in lc().list_messages(convo["conversationId"]):
            if needle in _message_text(msg).lower():
                hits.append(dict(msg, title=convo["title"]))
    offset = int(cursor) if cursor and cursor.isdigit() else 0
    return {"messages": hits[offset:offset + pageSize],
            "nextCursor": str(offset + pageSize) if offset + pageSize < len(hits) else None}


@router.get("/api/messages/{conversation_id}")
def get_messages(conversation_id: str) -> list:
    return lc().list_messages(conversation_id)


@router.get("/api/messages/{conversation_id}/{message_id}")
def get_message(conversation_id: str, message_id: str) -> list:
    msg = lc().get_message(message_id)
    return [msg] if msg else []


@router.put("/api/messages/{conversation_id}/{message_id}")
async def edit_message(conversation_id: str, message_id: str, request: Request) -> dict:
    body = await _json(request)
    msg = lc().get_message(message_id)
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    text = str(body.get("text") or "")
    index = body.get("index")
    if isinstance(index, int) and msg.get("content"):
        content = list(msg["content"])
        if 0 <= index < len(content):
            part = dict(content[index])
            key = "think" if part.get("type") == "think" else "text"
            part[key] = text
            content[index] = part
            msg = lc().update_message_fields(message_id, content=content) or msg
    else:
        msg = lc().update_message_fields(message_id, text=text) or msg
    return msg


@router.put("/api/messages/{conversation_id}/{message_id}/feedback")
async def feedback(conversation_id: str, message_id: str, request: Request) -> dict:
    body = await _json(request)
    msg = lc().update_message_fields(message_id, feedback=body.get("feedback"))
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return {"messageId": message_id, "conversationId": conversation_id,
            "feedback": body.get("feedback")}


def _message_text(msg: dict) -> str:
    parts = msg.get("content")
    if not parts:
        return str(msg.get("text") or "")
    out = []
    for part in parts:
        if part.get("type") == "text":
            out.append(str(part.get("text") or ""))
    return "\n".join(out).strip() or str(msg.get("text") or "")


# ── bookmarks (tags) ─────────────────────────────────────────────────

@router.get("/api/tags")
def list_tags() -> list:
    return lc().list_tags()


@router.post("/api/tags")
async def create_tag(request: Request) -> dict:
    body = await _json(request)
    try:
        tag = lc().save_tag(str(body.get("tag") or ""), str(body.get("description") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    cid = body.get("conversationId")
    if body.get("addToConversation") and cid:
        convo = _convo_or_404(str(cid))
        lc().update_conversation(str(cid), tags=list(dict.fromkeys([*convo["tags"], tag["tag"]])))
        tag = next(t for t in lc().list_tags() if t["tag"] == tag["tag"])
    return tag


@router.put("/api/tags/convo/{conversation_id}")
async def tag_convo(conversation_id: str, request: Request) -> list:
    body = await _json(request)
    _convo_or_404(conversation_id)
    tags = [str(t) for t in body.get("tags") or []]
    for tag in tags:
        if not any(t["tag"] == tag for t in lc().list_tags()):
            lc().save_tag(tag)
    lc().update_conversation(conversation_id, tags=tags)
    return tags


@router.put("/api/tags/{tag}")
async def update_tag(tag: str, request: Request) -> dict:
    body = await _json(request)
    try:
        return lc().save_tag(str(body.get("tag") or tag), str(body.get("description") or ""),
                             old=tag)
    except (ValueError, StopIteration) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/api/tags/{tag}")
def delete_tag(tag: str) -> dict:
    lc().delete_tag(tag)
    return {"tag": tag, "deleted": True}


# ── prompts ──────────────────────────────────────────────────────────

@router.get("/api/prompts/all")
def all_prompt_groups() -> list:
    return lc().list_prompt_groups()


@router.get("/api/prompts/groups")
def prompt_groups(pageNumber: int = 1, pageSize: int = 10, name: str | None = None,
                  category: str | None = None, limit: int | None = None,
                  cursor: str | None = None) -> dict:
    groups = lc().list_prompt_groups(name=name, category=category)
    size = limit or pageSize
    start = int(cursor) if cursor and cursor.isdigit() else (max(pageNumber, 1) - 1) * size
    page = groups[start:start + size]
    more = start + size < len(groups)
    return {"promptGroups": page, "pageNumber": str(pageNumber), "pageSize": str(size),
            "pages": str(max(1, -(-len(groups) // size))), "has_more": more,
            "after": str(start + size) if more else None}


@router.get("/api/prompts/groups/{group_id}")
def prompt_group(group_id: str) -> dict:
    group = lc().get_prompt_group(group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Prompt group not found")
    return group


@router.patch("/api/prompts/groups/{group_id}")
async def update_prompt_group(group_id: str, request: Request) -> dict:
    body = await _json(request)
    group = lc().update_prompt_group(group_id, **body)
    if group is None:
        raise HTTPException(status_code=404, detail="Prompt group not found")
    return group


@router.delete("/api/prompts/groups/{group_id}")
def delete_prompt_group(group_id: str) -> dict:
    lc().delete_prompt_group(group_id)
    return {"promptGroup": "Prompt group deleted successfully", "id": group_id}


@router.post("/api/prompts/groups/{group_id}/use")
def use_prompt_group(group_id: str) -> dict:
    lc().record_prompt_use(group_id)
    return {"success": True}


@router.post("/api/prompts/groups/{group_id}/prompts")
async def add_prompt(group_id: str, request: Request) -> dict:
    body = await _json(request)
    prompt = body.get("prompt") or {}
    return lc().create_prompt(prompt=str(prompt.get("prompt") or ""),
                              ptype=str(prompt.get("type") or "text"), group_id=group_id)


@router.get("/api/prompts")
def prompts(groupId: str | None = None) -> list:
    return lc().list_prompts(groupId) if groupId else []


@router.post("/api/prompts")
async def create_prompt(request: Request) -> dict:
    body = await _json(request)
    prompt = body.get("prompt") or {}
    group = body.get("group") or {}
    return lc().create_prompt(prompt=str(prompt.get("prompt") or ""),
                              ptype=str(prompt.get("type") or "text"),
                              group_id=prompt.get("groupId") or None,
                              name=group.get("name"), category=str(group.get("category") or ""),
                              command=group.get("command"), oneliner=str(group.get("oneliner") or ""))


@router.get("/api/prompts/{prompt_id}")
def get_prompt(prompt_id: str) -> dict:
    prompt = lc().get_prompt(prompt_id)
    if prompt is None:
        raise HTTPException(status_code=404, detail="Prompt not found")
    return prompt


@router.patch("/api/prompts/{prompt_id}/tags/production")
def make_production(prompt_id: str) -> dict:
    lc().make_production(prompt_id)
    return {"message": "Prompt production made successfully"}


@router.delete("/api/prompts/{prompt_id}")
def delete_prompt(prompt_id: str) -> dict:
    return lc().delete_prompt(prompt_id)


# ── files ────────────────────────────────────────────────────────────

@router.get("/api/files/config")
def files_config() -> Response:
    return Response(status_code=200)


@router.get("/api/files")
def list_files() -> list:
    return [_file_out(f) for f in lc().list_files()]


def _file_out(record: dict) -> dict:
    out = {k: v for k, v in record.items() if k not in ("storedPath", "inboxPath")}
    out["llmDeliveryPath"] = "text"
    return out


@router.post("/api/files")
async def upload_file(file: UploadFile = File(...), file_id: str | None = Form(default=None),
                      conversationId: str | None = Form(default=None)) -> dict:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty.")
    fid = file_id or str(uuid.uuid4())
    try:
        record = lc().add_file(file_id=fid, filename=file.filename or "upload", data=data,
                               mime=file.content_type or "application/octet-stream")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    # The document is read when it is ATTACHED to a chat message, which is
    # what the web client always does next. The reply says so.
    return {"message": "File uploaded. It is read when it is attached to a chat "
                       "message (send it as one of the message's files).",
            **_file_out(record), "temp_file_id": file_id}


@router.delete("/api/files")
async def delete_files(request: Request) -> dict:
    body = await _json(request)
    for item in body.get("files") or []:
        fid = item.get("file_id") if isinstance(item, dict) else None
        if fid:
            lc().delete_file(str(fid))
    return {"message": "Files deleted successfully"}


@router.get("/api/files/download/{user_id}/{file_id}")
def download_file(user_id: str, file_id: str) -> FileResponse:
    record = lc().get_file(file_id)
    if record is None or not Path(record["storedPath"]).is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(record["storedPath"], filename=record["filename"],
                        media_type=record["type"] or "application/octet-stream")


# ── search ───────────────────────────────────────────────────────────

@router.get("/api/search/enable")
def search_enabled() -> bool:
    return True


# ── the chat stream ──────────────────────────────────────────────────

def _title_from(text: str) -> str:
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    title = " ".join(words[:8]).strip(" .,:;!?")
    if len(words) > 8:
        title += "…"
    return title[:80] or "New Chat"


def _turn_failure_note(result) -> str | None:
    """A visible warning when a turn's tool calls failed or were dropped.

    A turn whose every call failed — and whose remaining queue the
    circuit breaker silently dropped — still ended with a normal-looking
    reply, so two whole batches of edits were believed applied and were
    not (2026-10-02, twice). The counts in the reply text make a
    half-run turn unmistakable."""
    calls = list(getattr(result, "calls", None) or [])
    failed = sum(1 for c in calls if not c.get("ok"))
    skipped = int(getattr(result, "skipped_calls", 0) or 0)
    if not failed and not skipped:
        return None
    parts = []
    if failed:
        parts.append(f"{failed} tool call(s) failed")
    if skipped:
        parts.append(f"{skipped} queued call(s) were dropped by the "
                     "failure cutoff")
    return ("\n\n⚠ Turn finished with problems — " + " and ".join(parts)
            + ". The design may be incomplete; check the tool rows above.")


def _history(parent_id: str | None) -> list[dict]:
    """The branch the new message continues, as the agent's history."""
    out = []
    for msg in lc().chain(parent_id):
        text = _message_text(msg) if not msg["isCreatedByUser"] else _user_text(msg)
        if not text:
            continue
        out.append({"role": "user" if msg["isCreatedByUser"] else "assistant", "content": text})
    return out


def _user_text(msg: dict) -> str:
    text = str(msg.get("text") or "")
    files = msg.get("files") or []
    if files:
        text += "\n\n" + _attachment_note(files)
    return text


def _attachment_note(files: list[dict]) -> str:
    lines = []
    for f in files:
        record = lc().get_file(str(f.get("file_id") or "")) or {}
        where = []
        if record.get("documentId"):
            where.append("added to this project's documents")
        if record.get("storedPath"):
            where.append(f"saved at {record['storedPath']}")
        intake = record.get("intake") or {}
        if intake.get("message"):
            where.append(intake["message"])
        lines.append(f"- {f.get('filename') or record.get('filename')}"
                     + (f" ({'; '.join(where)})" if where else ""))
    return "ATTACHED FILES (the user attached these to this message):\n" + "\n".join(lines)


def _file_parts(files: list[dict]) -> list[dict]:
    out = []
    for f in files or []:
        record = lc().get_file(str(f.get("file_id") or ""))
        if record is not None:
            out.append({k: record[k] for k in ("file_id", "filename", "filepath", "type", "bytes")})
    return out


@router.post("/api/agents/chat/abort")
async def abort(request: Request) -> dict:
    body = await _json(request)
    sid = str(body.get("conversationId") or body.get("streamId") or "")
    job = jobs.get(sid)
    if job is None or job.done:
        return {"success": False, "aborted": None, "generationProtocolVersion": PROTOCOL}
    job.stop()
    return {"success": True, "aborted": sid, "generationProtocolVersion": PROTOCOL}


@router.post("/api/agents/chat/resume")
async def resume(request: Request) -> dict:
    body = await _json(request)
    sid = str(body.get("conversationId") or "")
    job = jobs.get(sid)
    if job is None or job.done:
        raise HTTPException(status_code=404, detail="This reply is no longer running.")
    decisions = body.get("decisions") or []
    decision = "reject"
    if decisions:
        decision = "approve" if str(decisions[0].get("decision")) == "approve" else "reject"
    if not job.resolve(str(body.get("actionId") or ""), decision):
        raise HTTPException(status_code=409, detail="That question was already answered.")
    return {"streamId": sid, "conversationId": sid, "status": "resuming",
            "generationProtocolVersion": PROTOCOL}


@router.get("/api/agents/chat/active")
def active() -> dict:
    return {"activeJobIds": jobs.active_ids()}


@router.get("/api/agents/chat/status/{conversation_id}")
def status(conversation_id: str) -> dict:
    job = jobs.get(conversation_id)
    if job is None:
        return {"active": False, "generationProtocolVersion": PROTOCOL}
    return job.status()


@router.get("/api/agents/chat/stream/{stream_id}")
async def stream(stream_id: str, request: Request) -> StreamingResponse:
    job = jobs.get(stream_id)
    if job is None:
        raise HTTPException(status_code=404, detail="No reply is running in this chat.")

    async def events():
        async for event in job.follow():
            if await request.is_disconnected():
                return
            if event.get("__ping__"):
                yield ": ping\n\n"
                continue
            yield f"event: message\ndata: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/api/agents/chat/{endpoint}")
async def chat(endpoint: str, request: Request) -> JSONResponse:
    body = await _json(request)
    text = str(body.get("text") or "")
    conversation_id = body.get("conversationId")
    if not conversation_id or conversation_id in ("new", "NEW_CONVO"):
        conversation_id = str(uuid.uuid4())
    conversation_id = str(conversation_id)
    model = str(body.get("model") or "") or None
    is_new = lc().get_conversation(conversation_id) is None
    project_id = lc().project_slug(body.get("chatProjectId") or body.get("projectId") or None)
    design = None
    if is_new:
        # the first message of a chat decides its design: a design named
        # in the message ("start a new design called X", "a fresh patch
        # for X") is created and bound, or bound when it exists, ahead of
        # the panel's picked design — which used to take the message over
        # whatever was on screen (2026-10-05).
        design = core().design_for_first_message(text) \
            or core().design_for_new_conversation(project_id)
    convo = lc().ensure_conversation(
        conversation_id, project_id=project_id, design_name=design, endpoint=endpoint,
        endpoint_type="custom", model=model)

    regenerate = bool(body.get("isRegenerate") or body.get("isContinued"))
    parent = str(body.get("parentMessageId") or NO_PARENT)
    if regenerate:
        # LibreChat sends the user message being answered again as the
        # request's own message (overrideParentMessageId/messageId)
        user_msg = None
        for ref in (body.get("overrideParentMessageId"), body.get("messageId"), parent):
            if ref and ref != NO_PARENT:
                user_msg = lc().get_message(str(ref))
                if user_msg is not None and user_msg.get("isCreatedByUser"):
                    break
                user_msg = None
        if user_msg is None:
            raise HTTPException(status_code=400, detail="Nothing to regenerate from.")
    else:
        files = _file_parts(body.get("files") or [])
        user_msg = lc().save_message({
            "messageId": str(body.get("messageId") or uuid.uuid4()),
            "conversationId": conversation_id, "parentMessageId": parent,
            "isCreatedByUser": True, "sender": "User", "text": text,
            "files": files or None, "endpoint": endpoint})
    response_id = str(body.get("responseMessageId") or "") if regenerate else ""
    if not response_id or lc().get_message(response_id) is not None:
        response_id = str(uuid.uuid4())

    job = Job(conversation_id, user_message=user_msg, response_message_id=response_id,
              sender="Antenna", model=model or "", endpoint=endpoint)
    try:
        jobs.start(job)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    job.emit({"created": True, "message": {
        k: user_msg.get(k) for k in ("messageId", "parentMessageId", "conversationId", "sender",
                                     "text", "isCreatedByUser", "files") if k in user_msg},
        "streamId": job.stream_id})
    if is_new or convo["title"] == "New Chat":
        title = _title_from(user_msg.get("text") or text)
        lc().update_conversation(conversation_id, title=title)
        job.title_event = {"event": "title", "data": {"conversationId": conversation_id,
                                                      "title": title}}
        job.emit(job.title_event)

    task = asyncio.get_running_loop().create_task(
        _run(job, conversation_id, user_msg, model, regenerate, is_new=is_new))
    _tasks.add(task)  # held until done: a bare task can be garbage-collected
    task.add_done_callback(_tasks.discard)
    return JSONResponse({"streamId": job.stream_id, "conversationId": conversation_id,
                         "generationCreatedAt": job.created_at, "status": "started",
                         "generationProtocolVersion": PROTOCOL})


async def _run(job: Job, conversation_id: str, user_msg: dict, model: str | None,
               regenerate: bool, is_new: bool = False) -> None:
    emitter = TurnEmitter(job)
    convo = lc().get_conversation(conversation_id) or {}
    history = _history(user_msg.get("parentMessageId"))
    attached = [f for f in (user_msg.get("files") or []) if f.get("filename")]
    documents = [str(f.get("filename") or "") for f in attached]

    # A quick chat that asks for an antenna gets a design of its own, shown
    # in the panel, instead of the hidden scratch design.
    if not convo.get("designName") and core().wants_a_design(str(user_msg.get("text") or ""),
                                                             len(attached)):
        try:
            emitter.tool_start("new_design", {})
            name = core().design_for_chat(
                lc().project_slug(convo.get("chatProjectId")),
                convo.get("title") or "",
                str(user_msg.get("text") or ""), len(attached))
            emitter.tool_done({"tool": "new_design", "args": {"name": name}, "ok": True,
                               "result": f"Made the design '{name}' for this chat. It is "
                                         "shown in the Antenna panel."})
            convo = lc().get_conversation(conversation_id) or convo
        except Exception as exc:  # noqa: BLE001 — the turn still runs on the scratch design
            emitter.tool_done({"tool": "new_design", "ok": False, "error": str(exc)})

    # The attached documents' NAMES are handed to the turn runner, which
    # resolves and reads them itself (one visible row for the whole batch).
    # Quick chats (no project) copy their attachments into the shared quick
    # documents folder, which the session's quick recall indexes — so the
    # documents work without a project too.
    quick_docs = data_root() / "quick" / "documents"
    if attached and not lc().project_slug(convo.get("chatProjectId")):
        quick_docs.mkdir(parents=True, exist_ok=True)
        for f in attached:
            record = lc().get_file(str(f.get("file_id") or "")) or {}
            stored = record.get("storedPath")
            if stored and Path(stored).is_file():
                target = quick_docs / Path(stored).name
                if not target.exists():
                    shutil.copyfile(stored, target)

    if documents:
        emitter.tool_start("read_documents", {"files": documents})
        emitter.progress(f"reading {len(documents)} attached document(s)")
        emitter.tool_done({"tool": "read_documents",
                           "args": {"files": documents},
                           "ok": True,
                           "result": f"{len(documents)} attached document(s) handed to the "
                                     f"design session: " + ", ".join(documents)})
    agent_text = _user_text(user_msg)
    if is_new and convo.get("designName"):
        # the first reply of a conversation says which design it is
        # working on, streamed ahead of the model's own words
        emitter.token(f"Working on design {convo['designName']}.\n\n")
    error = False
    said: str | None = None
    try:
        result = await core().run_agent_turn(
            design_name=convo.get("designName"),
            project_id=lc().project_slug(convo.get("chatProjectId")),
            model=model, text=agent_text, history=history, emitter=emitter,
            should_stop=job.stop_event.is_set, documents=documents or None,
            conversation_id=conversation_id,
            attachments=[str(f.get("filename") or "") for f in
                         (user_msg.get("files") or [])])
        said = result.said
        failure_note = _turn_failure_note(result)
        if failure_note:
            said = (said or "") + failure_note
    except Exception as exc:  # noqa: BLE001 — the turn's only exit path
        error = True
        said = f"{exc}"
    try:
        emitter.finish(said, error=error)
    except Exception:  # noqa: BLE001
        pass
    aborted = job.stop_event.is_set()
    response = {
        "messageId": job.response_message_id, "conversationId": conversation_id,
        "parentMessageId": user_msg["messageId"], "isCreatedByUser": False,
        "sender": job.sender, "model": job.model, "endpoint": job.endpoint,
        "text": "", "content": job.content, "error": error, "unfinished": aborted,
    }
    saved = lc().save_message(response)
    final = {"final": True, "conversation": lc().get_conversation(conversation_id),
             "title": (lc().get_conversation(conversation_id) or {}).get("title"),
             "requestMessage": {k: user_msg.get(k) for k in
                                ("messageId", "parentMessageId", "conversationId", "sender",
                                 "text", "isCreatedByUser", "files") if k in user_msg},
             "responseMessage": {**saved, "attachments": []},
             "generationProtocolVersion": PROTOCOL}
    if aborted:
        final["aborted"] = True
        final["earlyAbort"] = False
    job.emit(final)
    job.finish()
