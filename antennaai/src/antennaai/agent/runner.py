# -*- coding: utf-8 -*-
"""The agent loop: user text -> plan -> execute -> EVIDENCE BACK -> repeat.

The rule that makes this loop intelligent: **the model sees what its
tools returned.** An earlier version fed back only ``tool(args) -> ok``,
so read tools produced data the model never saw — it could not answer
"which of my runs met the target?" because it could not read the run
ledger. Full results (bounded) now go back every round, and every turn
opens with a briefing of the design's real state.

Bounded rounds (no runaway loops), every tool result fed back, and the
session's facade does the actual work; this loop only orchestrates and
records.
"""

from __future__ import annotations

import json
import re
import time

from antennaai.agent import present, turnlog
from antennaai.agent.brain import TOOL_SPECS, textual_tool_calls
from antennaai.agent.session import (
    DESIGN_CHANGING,
    READ_ONLY_TOOLS,
    ConfirmationRequired,
    EditDesignSession,
    ToolCall,
    ToolError,
    TurnResult,
    design_brief,
)

#: How many tool rounds a turn may take, per effort level. The old
#: single ceiling of 12 was both too low for a real design (one tuning
#: cycle — preset, feasibility, fast run, adjust, a 3-4 value sweep —
#: is more than twelve steps, and the turn simply stopped mid-job) and
#: invisible to the user, who only ever saw "thinking (round 7/12)".
#: The user picks the level in the chat bar now; the number is never
#: printed at them.
EFFORT_ROUNDS = {"quick": 8, "balanced": 60, "thorough": 120}
DEFAULT_EFFORT = "balanced"
MAX_ROUNDS = EFFORT_ROUNDS[DEFAULT_EFFORT]
#: Per tool result fed back to the model. Sized in the PCBAI studio
#: against its measured corpora (16,000 held the worst single tool
#: result with ~20% headroom); the worst cases here are a run record
#: (parameters, metrics, plots, summary — a few KB) and a get_run with
#: its artifact listing, both far inside the cap. A cap this generous
#: means the model never plans from a truncated metric table.
MAX_RESULT_CHARS = 16000
#: Per round, across all results. Measured basis (PCBAI): one
#: worst-case result plus the typical companions of the same round
#: fits with room for a second large result; the planner's window is
#: 262144 tokens, so a full 32000-char round is ~8000 tokens of it.
MAX_ROUND_CHARS = 32000
#: Trailing conversation carried into a turn. Sized for recall over
#: brevity (PCBAI, measured 2026-09-11): with a short history, a fact
#: told 12 exchanges earlier was already cut and the model answered
#: "I don't have that" for a convention the user had stated in this
#: very conversation. 30 keeps ~15 exchanges; at ~500 chars a message
#: that is ~4k tokens of window. The alternative is the person
#: repeating themselves.
MAX_HISTORY_MESSAGES = 30

#: Consecutive failures of ONE tool before the turn gives up on it.
#:
#: Measured in the PCBAI studio: a sweep deleted 26 records, after
#: which the model kept calling the tool on references that had gone
#: with them — thirty-seven identical failures in a row and a turn
#: that ended with "(no reply)". Nothing in the loop noticed. Four
#: strikes is enough to know a tool is not going to start working.
MAX_CONSECUTIVE_TOOL_FAILURES = 4

#: search_knowledge calls allowed in one turn. Inherited bound: the
#: model looped on a search that could only return fragments, for many
#: minutes, and never answered.
MAX_SEARCHES_PER_TURN = 8
#: look-only calls (read the design, the documents) in a row with no
#: change to the design, before the turn must answer with what it has.
MAX_LOOKS_WITHOUT_CHANGE = 30
#: a turn older than this answers with what it has instead of going on.
#: 3600 s, not 1200: a full-profile FDTD run can legitimately take 45
#: minutes, so the wall must never fire out from under a final
#: confirmation run that is still making progress.
MAX_TURN_SECONDS = 60 * 60

WRAP_UP = ("Looking is over for this turn. Reply now in plain text: what you "
           "found, what you changed, and exactly what you need from the person "
           "to go further. Do not call any more tools.")

#: Tools whose results change the design state (parameters, target,
#: runs ledger). After one of these the model's picture of the design
#: is stale, so the turn re-briefs it rather than letting it plan
#: against superseded runs. The gated deletions belong here too: they
#: change which runs exist.
DESIGN_CHANGING_TOOLS = frozenset(set(DESIGN_CHANGING) | {"delete_run", "delete_all_runs"})

#: Every tool name the model may call — the check for calls written as
#: prose recognises only REAL tool names.
VALID_TOOLS = frozenset(spec["function"]["name"] for spec in TOOL_SPECS)

#: Tools that only read. They never mark the turn "changed" (no
#: re-render, no undo snapshot consumed) — but their results still go
#: to the model. ask_user rides with them: it changes nothing, and a
#: repeated identical question is refused like any duplicate read.
READ_ONLY = frozenset(set(READ_ONLY_TOOLS) | {"ask_user"})

#: 2026-10-03, twice in one afternoon (PCBAI): the model ended whole
#: work batches with "batch done: 27" and ZERO tool calls. Nothing
#: failed, so the turn-failure note stayed silent and the person read a
#: success. Three layers answer this, in order: the textual-call
#: re-ask recovers the rarer "calls written as text" shape; a bare
#: claim gets ONE retry ("No tool call ran…") before any warning; and
#: only a retry that still changes nothing earns the warning. A turn
#: that DID edit but claims a larger number gets the partial-claim
#: warning.
NO_CHANGE_WARNING = ("\n\n⚠ No changes were made to the design in this "
                     "turn, although the reply may say so.")

#: Reply phrases that CLAIM a change went onto the design.
_CLAIM_RE = re.compile(
    r"\b(simulated|ran|tuned|optimi[sz]ed|set|updated|applied|changed|"
    r"added|removed|deleted|saved|done)\b", re.IGNORECASE)

#: User phrasings that ASK for a change.
_EDIT_ASK_RE = re.compile(
    r"\b(set|change|tune|optimi[sz]e|simulate|run|sweep|apply|add|remove|"
    r"delete|design|make|update|target|build)\b", re.IGNORECASE)

_QUESTION_START_RE = re.compile(
    r"^(what|which|who|when|where|why|how|is|are|do|does|did|can|could|"
    r"would|will|should|list|show|describe|explain|tell)\b", re.IGNORECASE)


def _question(text: str) -> bool:
    t = (text or "").strip()
    return t.endswith("?") or bool(_QUESTION_START_RE.match(t))


def _no_edit_turn(user_text: str, calls: list, said: str | None) -> bool:
    """A turn that changed nothing in the design while talking as if it
    did (or while the person had asked for a change). Questions and
    turns that legitimately only read stay quiet, and a turn with a
    FAILED call is already explained by that call's visible error row
    (and the webapi turn-failure note) — "delete run NOPE" answered
    with "no run tagged NOPE" is honest, not a hallucination."""
    for entry in calls:
        if entry.get("ok") and entry.get("tool") in DESIGN_CHANGING_TOOLS:
            return False
    text = (said or "").strip()
    if not text or text.endswith("?"):
        return False
    if _question(user_text or ""):
        return False
    if not _CLAIM_RE.search(text) and any(not e.get("ok") for e in calls):
        return False
    return bool(_CLAIM_RE.search(text) or _EDIT_ASK_RE.search(user_text or ""))


#: numbers must not be glued to a letter (patch_it3, sub_h) to count as
#: a claimed COUNT, and must not be a VALUE with a unit suffix ("S11 of
#: -10 dB" — the 10 is decibels, not a count)
_CLAIMED_NUM_RE = re.compile(r"(?<![A-Za-z-])(\d{1,4})(?![a-zA-Z])")

#: the NARROW claim-word set for counting against edits (the partial
#: warning demands a number clearly attached to a claim)
_CLAIM_COUNT_RE = re.compile(
    r"\b(done|simulated|ran|tuned|swept|updated|added|applied)\b",
    re.IGNORECASE)


def _claimed_count(said: str | None) -> int | None:
    """The largest number the reply attaches to a claim word ("batch
    done: 27", "simulated all 9", "all 4 sweep points done"), or None."""
    text = said or ""
    best: int | None = None
    for m in _CLAIM_COUNT_RE.finditer(text):
        for span in (text[max(0, m.start() - 24):m.start()],
                     text[m.end():m.end() + 24]):
            for n in _CLAIMED_NUM_RE.finditer(span):
                val = int(n.group(1))
                if best is None or val > best:
                    best = val
    return best


def _partial_claim(said: str | None, calls: list) -> str | None:
    """The partial-claim warning: the turn DID change the design, but
    the reply claims a larger number than the design-changing calls
    that actually ran."""
    claimed = _claimed_count(said)
    if claimed is None or claimed < 2:
        return None
    made = sum(1 for e in calls if e.get("ok")
               and e.get("tool") in DESIGN_CHANGING_TOOLS)
    if made and claimed > made:
        return (f"\n\n⚠ Only {made} change(s) were made in this turn, but "
                f"the reply mentions {claimed}.")
    return None


def _can_stream(brain) -> bool:
    """Does this brain's plan() accept the stream callbacks?"""
    import inspect

    try:
        params = inspect.signature(brain.plan).parameters
    except (TypeError, ValueError):
        return False
    return "on_token" in params or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _takes(brain, name: str) -> bool:
    """Does this brain's plan() accept the keyword ``name``?"""
    import inspect

    try:
        return name in inspect.signature(brain.plan).parameters
    except TypeError:
        return False


def _design_brief_safe(session: EditDesignSession) -> str:
    """The session's design_brief, never raising: a briefing failure
    must not break a turn."""
    try:
        return design_brief(session)
    except Exception as exc:  # noqa: BLE001
        return f"design brief: unavailable ({exc})"


def run_turn(
    session: EditDesignSession,
    brain,
    user_text: str,
    *,
    history: list[dict] | None = None,
    on_event=None,
    confirm=None,
    on_call=None,
    should_stop=None,
    effort: str = DEFAULT_EFFORT,
    on_token=None,
    on_thinking=None,
    on_reset=None,
    on_tool_start=None,
    conversation_id: str | None = None,
    attachments: list[str] | None = None,
) -> TurnResult:
    """One conversational turn. Returns evidence; never raises on tool
    errors (they are reported to the model and in the result).

    ``on_event(message)`` is called as work happens (thinking, each tool
    starting and finishing) so a UI can show that the turn is alive —
    a full-profile FDTD run can legitimately take 45 minutes, and a
    silent window is indistinguishable from a hang.

    ``on_call(entry)`` is called once per finished tool call with the
    same dict that lands in ``result.calls`` (plus ``"s"``: seconds the
    call took) — a UI ledger can stream rows without re-parsing events.

    ``on_tool_start(name, args)`` is called just before each tool runs,
    so a UI can show the call as it starts (the web app's live tool row).

    ``should_stop()`` is polled between rounds and calls; when it
    returns True the turn winds down on that boundary — everything
    already applied stays applied, nothing is rolled back mid-tool, and
    ``said`` notes the stop.

    ``conversation_id``/``attachments`` feed the PERMANENT turn log
    (``<data root>\\logs\\turns\\<day>\\<conversation id>.jsonl``), which
    survives deleting the chat and is the evidence when a turn loops or
    times out.
    """
    def _say(message: str) -> None:
        if on_event is None:
            return
        try:
            on_event(message)
        except Exception:  # noqa: BLE001 — progress must never break a turn
            pass
    session.begin_turn()
    # Slow tools (run_simulation, run_sweep, …) report what they are
    # doing through here — "building geometry + mesh for vivaldi (fast
    # profile)..." — so nobody stares at a silent "thinking" while a
    # long call runs.
    session.set_progress_cb(_say)
    tlog = turnlog.get(conversation_id) or turnlog.get(
        f"design-{session.design.name}")
    turn_started = time.monotonic()
    thinking_chars = [0]
    _user_thinking = on_thinking

    def _thinking(text: str) -> None:
        try:
            thinking_chars[0] += len(str(text or ""))
        except Exception:  # noqa: BLE001
            pass
        if _user_thinking is not None:
            try:
                _user_thinking(text)
            except Exception:  # noqa: BLE001
                pass

    tlog.event("start", user_text=turnlog.cap(user_text, 1000),
               attachments=[str(a) for a in (attachments or [])][:40])
    messages = list(history or [])[-MAX_HISTORY_MESSAGES:]

    brief = _design_brief_safe(session)
    if brief:
        messages.append(
            {
                "role": "user",
                "content": (
                    "DESIGN STATE (read this before planning; it is current and "
                    "authoritative):\n" + brief
                ),
            }
        )
        messages.append(
            {"role": "assistant", "content": "Design state read. What would you like changed?"}
        )

    messages.append({"role": "user", "content": user_text})
    result = TurnResult()

    def _stopped() -> bool:
        return should_stop is not None and should_stop()

    max_rounds = EFFORT_ROUNDS.get(effort, MAX_ROUNDS)
    #: consecutive failures per tool, reset whenever that tool works
    strikes: dict[str, int] = {}
    #: (tool, args) pairs that have ALREADY failed once this turn
    failed_before: set[str] = set()
    #: (tool, args) pairs that already SUCCEEDED this turn. A read-only
    #: tool asked twice with the same arguments gets the memo, not a
    #: second run: an identical re-read fills the context, and a slow
    #: local model then "thinks" for minutes.
    succeeded_before: set[str] = set()
    #: set when a tool is abandoned, so the turn can say so and stop
    gave_up_on: list[str] = []
    design_is_stale = False
    asked_the_user = False
    rounds_used = 0
    nudged = False
    textual_reasked = False
    edit_reasked = False
    approved_this_turn: set[str] = set()
    starved_retried = False
    searches = 0
    looks_since_change = 0
    wrap_up = False            # the turn must answer now, no more tools
    wrapped = False            # ...and it has been told so
    hit_time_limit = False     # the 60-minute wall, not the look guards
    tripped_on = ""            # the tool that was queued when time ran out
    started = time.monotonic()
    #: pattern guards: per-tool-name attempts since the design last
    #: changed, and (tool, subject) attempts for the read tools
    tool_counts: dict[str, int] = {}
    subject_counts: dict[tuple[str, str], int] = {}
    #: rolling compression: the previous round's TOOL RESULTS message is
    #: rewritten to one-line summaries when the next round's results come
    #: in, so the prompt cannot grow without bound
    last_results_idx: int | None = None
    prior_result_lines: list[str] = []
    #: read signatures whose FULL results sit in the live TOOL RESULTS
    #: message. When rolling compression summarizes that message away,
    #: these are released from succeeded_before — the model no longer
    #: has the result, so "already have this result" would strand it.
    compressed_pending: list[str] = []
    round_read_sigs: list[str] = []
    brain_retried = False
    for round_index in range(max_rounds):
        rounds_used = round_index + 1
        if _stopped():
            n = len(result.calls)
            result.said = (
                f"Stopped — {n} tool call(s) already applied. Those changes "
                "stay in the design; use Undo to revert them."
                if n
                else "Stopped before any tool ran."
            )
            break
        # No round counter. "thinking (round 7/12)" told the user
        # nothing they could act on and implied a budget they had not
        # chosen; the working-out is in the folded panel instead.
        if design_is_stale:
            # The runs the model is holding may have been deleted or
            # superseded. Re-brief before it plans against them.
            design_is_stale = False
            fresh = _design_brief_safe(session)
            if fresh:
                messages.append({
                    "role": "user",
                    "content": ("DESIGN STATE CHANGED — this replaces anything "
                                "earlier. Plan only against what is listed "
                                "here; runs and parameters not in this list no "
                                "longer exist:\n" + fresh),
                })
        _say("thinking…")
        streamed = [False]
        thinking_chars[0] = 0
        round_t0 = time.monotonic()
        prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)

        def _brain_plan():
            if (on_token is None and _user_thinking is None) or not _can_stream(brain):
                # the v0.3 call, unchanged — also for a brain (ApiBrain,
                # a test double) whose plan() takes no stream callbacks.
                # on_thinking still goes through when the brain takes it:
                # the runner counts thinking chars for the cut-off guard,
                # not only for the live display.
                if _takes(brain, "on_thinking"):
                    thinking = _thinking if _takes(brain, "on_thinking") else None
                    kwargs0 = {"on_thinking": thinking} if thinking else {}
                    if _takes(brain, "user_text"):
                        kwargs0["user_text"] = user_text
                    return brain.plan(messages, **kwargs0)
                if _takes(brain, "user_text"):
                    return brain.plan(messages, user_text=user_text)
                return brain.plan(messages)

            def _token(text, _mark=streamed):
                _mark[0] = True
                on_token(text) if on_token is not None else None

            kwargs = {"on_token": _token, "on_thinking": _thinking}
            if _takes(brain, "user_text"):
                kwargs["user_text"] = user_text
            if should_stop is not None and _takes(brain, "should_stop"):
                kwargs["should_stop"] = should_stop
            return brain.plan(messages, **kwargs)

        try:
            reply = _brain_plan()
        except RuntimeError as exc:
            # Never a bare "timed out". Log it, retry ONCE with the old
            # tool results summarised away, and if the model still does
            # not answer, end the turn with what was DONE and how to
            # resume.
            tlog.event("model_call", round=rounds_used,
                       seconds=round(time.monotonic() - round_t0, 1),
                       prompt_chars=prompt_chars,
                       prompt_tokens_est=prompt_chars // 4,
                       timed_out=True, error=turnlog.cap(str(exc)))
            if not brain_retried:
                brain_retried = True
                _say("the model stalled — compressing the context and trying once more…")
                for idx, mmsg in enumerate(messages):
                    if isinstance(mmsg, dict) and str(mmsg.get("content") or "") \
                            .startswith("TOOL RESULTS:"):
                        messages[idx] = {"role": "user", "content": _compress_results(
                            "ALL EARLIER ROUNDS", prior_result_lines)}
                # every full result just went to one-line summaries: the
                # model no longer HAS any of them, so none may be
                # refused as a duplicate
                succeeded_before.clear()
                try:
                    reply = _brain_plan()
                except RuntimeError as exc2:
                    tlog.event("model_call", round=rounds_used, retry=True,
                               timed_out=True, error=turnlog.cap(str(exc2)))
                    result.said = _model_unreachable(result.calls, str(exc2))
                    break
            else:
                result.said = _model_unreachable(result.calls, str(exc))
                break
        tlog.event("model_call", round=rounds_used,
                   seconds=round(time.monotonic() - round_t0, 1),
                   prompt_chars=prompt_chars,
                   prompt_tokens_est=prompt_chars // 4,
                   timed_out=False,
                   thinking_chars=thinking_chars[0],
                   reply_chars=len(reply.said or ""),
                   tool_calls=len(reply.calls or []))
        if _stopped():
            # stopped in the middle of the model's answer: keep what it had
            # written, run none of the tools it may have been asking for
            n = len(result.calls)
            result.said = reply.said or (
                f"Stopped — {n} tool call(s) already applied. Those changes "
                "stay in the design; use Undo to revert them."
                if n
                else "Stopped before any tool ran.")
            result.stopped = True
            break
        if reply.calls and streamed[0] and on_reset is not None:
            # text streamed in a round that ended in tool calls is not the
            # reply: the display clears it before the next round
            try:
                on_reset()
            except Exception:  # noqa: BLE001
                pass
        if reply.calls and wrapped:
            # told to answer, asked for more tools instead: end the turn
            # with the summary built from what it did
            gave_up_on.append("more lookups")
            break
        if not reply.calls:
            said_now = (reply.said or "").strip()
            silent = said_now in ("", "(no reply)")
            cut = _cut_off_by_thinking(reply.said, thinking_chars[0])
            if ((silent or cut) and result.calls and not nudged
                    and round_index < max_rounds - 1 and not _stopped()):
                # The model went silent after doing work (it ran a
                # sweep, compared the runs, and said nothing). Ask once
                # for the summary before falling back to one built from
                # the ledger.
                nudged = True
                messages.append({"role": "assistant", "content": reply.said or ""})
                messages.append({"role": "user", "content": (
                    "You stopped without replying. Reply now in plain text: what "
                    "you changed or measured, what you could not do and why, and "
                    "what is left. Call a tool only if the request is not finished.")})
                continue
            if cut and not starved_retried:
                # The model thought for thousands of chars, then
                # produced a 10-character reply fragment — the thinking
                # spent the whole answer budget and the tool plan was
                # truncated. One retry, told not to re-analyse.
                starved_retried = True
                messages.append({"role": "assistant", "content": reply.said or ""})
                messages.append({"role": "user", "content": (
                    "Your reply was cut off: the thinking spent the whole answer "
                    "budget. Do not re-analyse. Either emit the next tool call "
                    "plainly, or reply in two sentences with what you know now.")})
                continue
            if cut:
                result.said = _summary_from_ledger(
                    result.calls,
                    "the model's answer was cut off by its own thinking, twice")
                break
            # Calls written as PROSE (an XML <tool_call> block, or bare
            # tool(...) lines with real names and valid arguments): the
            # model meant to act and nothing ran. Re-ask ONCE so it makes
            # real calls — never execute calls parsed out of prose here.
            # Only on edit requests, only when nothing has run yet, so a
            # "how do I …?" answer that shows an example never re-asks.
            needs_honesty = _no_edit_turn(user_text, result.calls, reply.said)
            if needs_honesty and not textual_reasked and not edit_reasked \
                    and round_index < max_rounds - 1 and not _stopped():
                ghosts = textual_tool_calls(reply.said or "", VALID_TOOLS)
                if ghosts:
                    textual_reasked = True
                    tlog.event("guard", what="textual_tool_calls",
                               found=len(ghosts))
                    messages.append({"role": "assistant",
                                     "content": reply.said or ""})
                    messages.append({"role": "user", "content": (
                        "You wrote tool calls as text; they did not run. "
                        "Call the tools now.")})
                    continue
            if needs_honesty and not edit_reasked and _CLAIM_RE.search(reply.said or "") \
                    and _EDIT_ASK_RE.search(user_text or "") and not _question(user_text) \
                    and round_index < max_rounds - 1 and not _stopped():
                # A bare claim on an edit request: ONE retry before any
                # warning — maybe the model simply needs to be told to
                # act. A reply that makes no claim (an acknowledgment,
                # "Got it.") and a reply on a non-edit message keep the
                # warning-only path: re-asking those reads as noise.
                edit_reasked = True
                tlog.event("guard", what="no_edit_retry")
                messages.append({"role": "assistant",
                                 "content": reply.said or ""})
                messages.append({"role": "user", "content": (
                    "No tool call ran, so nothing changed in the design. "
                    "Make the tool calls now.")})
                continue
            result.said = reply.said
            if needs_honesty:
                result.said += NO_CHANGE_WARNING
            else:
                partial = _partial_claim(reply.said, result.calls)
                if partial is not None:
                    result.said += partial
            messages.append({"role": "assistant", "content": reply.said})
            break

        blocks: list[str] = []
        budget = MAX_ROUND_CHARS
        round_results_start = len(result.calls)
        round_read_sigs = []
        for call_index, call in enumerate(reply.calls):
            if _stopped():
                n = len(result.calls)
                result.said = (
                    f"Stopped — {n} tool call(s) already applied."
                    if n
                    else "Stopped before any tool ran."
                )
                break
            entry = {"tool": call.name, "args": _jsonable(call.args), "ok": True}

            # ── circuit breaker ──────────────────────────────────
            # ONE row, then the round stops. Emitting a blocked row per
            # remaining call would still write a wall of ✗ that this
            # exists to prevent.
            signature = _signature(call)
            if call.name == "search_knowledge":
                searches += 1
            too_many = (
                (call.name == "search_knowledge" and searches > MAX_SEARCHES_PER_TURN)
                or (call.name in READ_ONLY and looks_since_change >= MAX_LOOKS_WITHOUT_CHANGE)
                or time.monotonic() - started > MAX_TURN_SECONDS)
            if too_many:
                wrap_up = True
                if time.monotonic() - started > MAX_TURN_SECONDS:
                    hit_time_limit = True
                    tripped_on = call.name
                entry["ok"] = False
                entry["error"] = (
                    "ToolError: enough looking for this turn "
                    f"({searches} searches, {looks_since_change} look-only calls "
                    "since the design last changed). The remaining queued calls "
                    "were dropped. " + WRAP_UP)
                entry["s"] = 0.0
                tlog.event("guard", what="wrap_up", tool=call.name,
                           searches=searches, looks=looks_since_change)
                result.calls.append(entry)
                if on_call is not None:
                    try:
                        on_call(entry)
                    except Exception:  # noqa: BLE001
                        pass
                blocks.append(_evidence_block(entry, budget))
                break
            # ── pattern guards ───────────────────────────────────
            # Exact-duplicate blocking (below) is not enough: the model
            # also LOOPS by varying the arguments. The same read tool
            # name many times with no design change in between, or aimed
            # at the same run over and over, is refused with the ONE
            # tool that should be used instead. (Design-changing tools
            # are exempt: their repeats are legitimate step-by-step
            # work, and their failure spam is the strikes breaker's job.)
            if call.name not in DESIGN_CHANGING_TOOLS:
                tool_counts[call.name] = tool_counts.get(call.name, 0) + 1
                subject = _subject_of(call)
                if subject:
                    skey = (call.name, subject)
                    subject_counts[skey] = subject_counts.get(skey, 0) + 1
                pattern_refusal = _pattern_refusal(call, tool_counts,
                                                   subject_counts)
                if pattern_refusal is not None:
                    tlog.event("guard", what="pattern_loop", tool=call.name,
                               subject=subject, detail=turnlog.cap(pattern_refusal))
                    entry["ok"] = False
                    entry["error"] = pattern_refusal
                    entry["s"] = 0.0
                    result.calls.append(entry)
                    if on_call is not None:
                        try:
                            on_call(entry)
                        except Exception:  # noqa: BLE001
                            pass
                    if budget <= 0:
                        continue
                    blocks.append(_evidence_block(entry, budget))
                    budget -= len(blocks[-1])
                    continue
            if strikes.get(call.name, 0) >= MAX_CONSECUTIVE_TOOL_FAILURES:
                gave_up_on.append(call.name)
                entry["ok"] = False
                entry["error"] = (
                    f"ToolError: {call.name} failed "
                    f"{strikes[call.name]} times in a row, so it is blocked "
                    "for the rest of this turn and the remaining "
                    f"{len(reply.calls) - (call_index + 1)} queued "
                    "call(s) were dropped. Do not call it again. Reply in "
                    "plain text saying what you could not do."
                )
                entry["s"] = 0.0
                result.calls.append(entry)
                # every queued call after this one never runs. The row
                # above names the drop for the MODEL; this count names
                # it for the reply (turn_failure_note), so a half-run
                # turn cannot read as success.
                result.skipped_calls += len(reply.calls) - (call_index + 1)
                if on_call is not None:
                    try:
                        on_call(entry)
                    except Exception:  # noqa: BLE001
                        pass
                blocks.append(_evidence_block(entry, budget))
                break
            if signature in failed_before:
                entry["ok"] = False
                entry["error"] = (
                    f"ToolError: this exact call already failed this turn "
                    f"({call.name} with the same arguments). Repeating it "
                    "cannot work. Look at the design state first, or say "
                    "what you could not do."
                )
                entry["s"] = 0.0
                tlog.event("guard", what="duplicate_failed", tool=call.name)
                strikes[call.name] = strikes.get(call.name, 0) + 1
                result.calls.append(entry)
                if on_call is not None:
                    try:
                        on_call(entry)
                    except Exception:  # noqa: BLE001
                        pass
                blocks.append(_evidence_block(entry, budget))
                continue
            if call.name in READ_ONLY and signature in succeeded_before:
                entry["ok"] = False
                entry["error"] = (
                    "ToolError: You already have this result from earlier in "
                    "this turn; use it, or act on it with a design tool "
                    "(set_params, run_simulation)."
                )
                entry["s"] = 0.0
                tlog.event("guard", what="duplicate_result", tool=call.name)
                # not a strike: the call was not wrong, it was redundant.
                # The look counter still ticks, so a turn that does
                # nothing but re-asking still hits the wrap-up guard.
                looks_since_change += 1
                result.calls.append(entry)
                if on_call is not None:
                    try:
                        on_call(entry)
                    except Exception:  # noqa: BLE001
                        pass
                blocks.append(_evidence_block(entry, budget))
                continue

            _say(f"running {call.name}…")
            if on_tool_start is not None:
                try:
                    on_tool_start(call.name, _jsonable(call.args))
                except Exception:  # noqa: BLE001 — progress must never break a turn
                    pass
            t0 = time.perf_counter()
            try:
                try:
                    out = session.call(call)
                except ConfirmationRequired as ask:
                    # The model must not talk itself into a destructive
                    # action. The question goes to the person.
                    # When the model re-calls the SAME gated action
                    # after the person already approved it (same tool +
                    # same arguments, this turn), the approval is still
                    # given — do not park a second card.
                    sig = call.name + ":" + str(_jsonable(
                        {k: v for k, v in (call.args or {}).items()
                         if k != "confirmed"}))
                    approved = sig in approved_this_turn
                    if not approved and confirm is not None:
                        _say("waiting for your confirmation…")
                        approved = bool(confirm(str(ask), ask.impact))
                        if approved:
                            approved_this_turn.add(sig)
                    if not approved:
                        raise ToolError(
                            f"{ask} — no approval arrived, so nothing "
                            "happened. The person can approve by typing it "
                            "in the chat (for example 'yes, delete it'); "
                            "then call this tool again."
                        ) from ask
                    # confirmed=True is the ONLY way the session's
                    # `confirmed` argument is ever set: session.call
                    # strips the key from every caller's args, and the
                    # runner re-adds it here alone — so a model that
                    # wrote confirmed=true itself still lands on the
                    # gate above.
                    call.args = {**(call.args or {}), "confirmed": True}
                    entry["args"] = _jsonable({**call.args})
                    out = session.call(call)
                entry["result"] = _jsonable(out)
                if call.name not in READ_ONLY:
                    result.changed = True
            except Exception as exc:  # noqa: BLE001 — tool errors are data
                entry["ok"] = False
                entry["error"] = f"{type(exc).__name__}: {exc}"
            if entry["ok"]:
                looks_since_change = looks_since_change + 1 \
                    if call.name in READ_ONLY else 0
                strikes[call.name] = 0
                if call.name in READ_ONLY:
                    succeeded_before.add(signature)
                    round_read_sigs.append(signature)
                if call.name in DESIGN_CHANGING_TOOLS:
                    design_is_stale = True
                if call.name not in READ_ONLY:
                    # The world moved, so neither memo is true of it
                    # any more: a get_run("patch_it3") fails while the
                    # tag is still unrecorded; the model then does the
                    # RIGHT thing — run the simulation, repeat the
                    # read — and the memo blocked it as a pointless
                    # retry. A successful edit equally invalidates an
                    # earlier read's result.
                    failed_before.clear()
                    succeeded_before.clear()
                if call.name in DESIGN_CHANGING_TOOLS:
                    # the read budget is "since the design last
                    # changed"; the per-subject memos are equally stale
                    tool_counts.clear()
                    subject_counts.clear()
            else:
                strikes[call.name] = strikes.get(call.name, 0) + 1
                failed_before.add(signature)
            entry["s"] = round(time.perf_counter() - t0, 1)
            try:
                _res = json.dumps(entry.get("result"), default=str) \
                    if entry.get("ok") else None
                tlog.event(
                    "tool_call", tool=call.name,
                    args=turnlog.cap(json.dumps(entry.get("args") or {},
                                                default=str), 300),
                    ok=bool(entry.get("ok")),
                    error=turnlog.cap(entry.get("error"), 300),
                    seconds=entry["s"],
                    result_size=len(_res) if _res is not None else 0,
                    result_head=turnlog.cap(_res, 300))
            except Exception:  # noqa: BLE001 — logging must never fail a turn
                pass

            # A question is for the PERSON, so the turn stops here and
            # the question becomes the reply. Feeding it back to the
            # model would have it answer its own question, which is the
            # guessing this was built to stop.
            if call.name == "ask_user" and entry.get("ok"):
                asked = entry.get("result") or {}
                if isinstance(asked, dict) and asked.get("awaiting_user"):
                    question = str(asked.get("question") or "").strip()
                    choices = asked.get("choices") or []
                    if question:
                        result.said = question
                        if choices:
                            result.said += "\n\n" + "\n".join(
                                f"- {c}" for c in choices)
                        result.awaiting_user = True
                        result.calls.append(entry)
                        if on_call is not None:
                            try:
                                on_call(entry)
                            except Exception:  # noqa: BLE001
                                pass
                        asked_the_user = True
                        break

            result.calls.append(entry)
            if on_call is not None:
                try:
                    on_call(entry)
                except Exception:  # noqa: BLE001 — progress must never break a turn
                    pass
            _say(f"{call.name} {'done' if entry['ok'] else 'failed'}")
            # The evidence budget bounds what the MODEL reads back, not
            # what the PERSON's design records. It used to BREAK the
            # loop here — a queued call beyond the budget was silently
            # never executed and never recorded. Keep executing every
            # queued call; once the budget is spent, feed back a single
            # note instead of more evidence.
            if budget <= 0:
                if not any(b == "(further results omitted this round — the "
                           "evidence budget is spent; every queued call "
                           "still ran)" for b in blocks):
                    blocks.append("(further results omitted this round — the "
                                  "evidence budget is spent; every queued "
                                  "call still ran)")
                continue
            blocks.append(_evidence_block(entry, budget))
            budget -= len(blocks[-1])

        messages.append(
            {
                "role": "assistant",
                "content": "tool calls: "
                + json.dumps(
                    [{"name": c.name, "arguments": c.args} for c in reply.calls],
                    default=str,
                ),
            }
        )
        if asked_the_user:
            break

        if gave_up_on:
            # The model is not reading its results. Another round is
            # another sweep; end the turn and say so.
            break

        last = round_index == max_rounds - 1
        # Every round can be the one that ends in prose, so the style
        # rule is repeated here rather than left in the system prompt
        # thousands of characters back.
        style = (
            " Write it for someone learning antennas: plain sentences, one "
            "fact per line, no asterisks or backticks, and never paste a "
            "list or dictionary from the results above."
        )
        if wrap_up:
            wrapped = True
        tail = (
            "\n" + WRAP_UP + style
            if wrap_up
            else "\nThis was the last round: reply with plain text summarising "
            "what changed or what was measured." + style
            if last
            else "\nUse these results. Call more tools if the request is not "
            "finished, otherwise reply with plain text summarising exactly "
            "what changed or was measured." + style
        )
        if last_results_idx is not None and prior_result_lines:
            # The PREVIOUS round's full results are cut to one-line
            # summaries before this round's results are appended — the
            # prompt cannot grow without bound
            for sig in compressed_pending:
                succeeded_before.discard(sig)
            compressed_pending = []
            messages[last_results_idx] = {
                "role": "user",
                "content": _compress_results("EARLIER ROUNDS",
                                             prior_result_lines)}
        prior_result_lines.extend(
            _short_lines(result.calls, round_results_start))
        messages.append({"role": "user", "content": "TOOL RESULTS:\n" + "\n".join(blocks) + tail})
        last_results_idx = len(messages) - 1
        # these full results are the LIVE copy; their signatures join the
        # release list for when rolling compression summarizes them away
        compressed_pending = list(round_read_sigs)
    if hit_time_limit:
        # A turn stopped by the 60-minute wall must ALWAYS say so with
        # what it did and how to resume.
        edits = sum(1 for e in result.calls if e.get("ok")
                    and e.get("tool") in DESIGN_CHANGING_TOOLS)
        note = (f"⏱ This turn reached its {MAX_TURN_SECONDS // 60}-minute "
                f"limit. {edits} change(s) reached the design; I was in the "
                f"middle of {tripped_on or 'the next step'}. "
                "Send 'continue' to resume.")
        if not (result.said or "").strip():
            result.said = (
                "Time is up for this turn — I stopped rather than run on. "
                + note[2:])
        else:
            result.said += "\n\n" + note

    if gave_up_on and not (result.said or "").strip():
        # A turn that burns itself out on one tool used to end with
        # "(no reply)" — the single least useful thing it could say.
        names = ", ".join(gave_up_on)
        result.said = (
            f"I stopped part way through. The **{names}** step kept "
            "failing, so I did not keep retrying it.\n\n"
            "Some of the work before that point was applied. Check the "
            "design, and tell me what you want done differently."
        )

    if (result.said or "").strip() in ("", "(no reply)"):
        # A model can run a dozen tools (a sweep, the comparisons, the
        # lookups) and then say nothing. Whatever the model failed to
        # say, the ledger can say it.
        reason = None
        if rounds_used >= max_rounds:
            reason = (f"I used all {max_rounds} rounds of work allowed for one request "
                      "(the effort setting)")
        result.said = _summary_from_ledger(result.calls, reason)

    try:
        session.end_turn()
    except Exception:  # noqa: BLE001 — turn bookkeeping must not fail a turn
        pass
    session.set_progress_cb(None)

    tlog.event("end", seconds=round(time.monotonic() - turn_started, 1),
               said=turnlog.cap(result.said, 1000),
               tool_calls=len(result.calls),
               stopped=bool(result.stopped))
    if result.changed:
        _say("re-rendering the preview…")
        try:
            rendered = session.render()
            result.render_path = str(rendered)
        except Exception as exc:  # noqa: BLE001 — a render slip must not fail a finished turn
            tlog.event("render_error", error=turnlog.cap(str(exc)))
    return result


def _summary_from_ledger(calls: list[dict], reason: str | None = None) -> str:
    """A plain reply built from what the turn actually did.

    Markdown, one line per KIND of change — never a pasted raw result.
    """
    changed = [c for c in calls if c.get("ok") and c.get("tool") not in READ_ONLY]
    failed = [c for c in calls if not c.get("ok")]
    empty_lookups = [c for c in calls
                     if c.get("ok") and c.get("tool") in ("search_knowledge", "get_run")
                     and isinstance(c.get("result"), str) and not c.get("result")]
    lines = [f"I stopped before finishing this request: {reason}."
             if reason else
             "I stopped before finishing this request, without saying why."]
    lines.append("")
    if changed:
        lines.append("What was done to the design:")
        by_tool: dict[str, list[dict]] = {}
        for c in changed:
            by_tool.setdefault(str(c.get("tool")), []).append(c)
        for tool, group in list(by_tool.items())[:10]:
            first = _in_words(group[0])
            more = f" (and {len(group) - 1} more like it)" if len(group) > 1 else ""
            lines.append(f"- {first}{more}")
    else:
        lines.append("Nothing in the design was changed.")
    if failed:
        lines.append("")
        lines.append("What did not work:")
        for c in failed[:4]:
            lines.append(f"- {_in_words(c)}")
    lines.append("")
    lines.append("Say **continue** to carry on from here, or press Undo to go back.")
    return "\n".join(lines)


def _evidence_block(entry: dict, budget: int) -> str:
    """One tool's call and its FULL result (bounded), as the model sees it."""
    args = json.dumps(entry.get("args") or {}, default=str)
    if len(args) > 400:
        args = args[:400] + "…"
    if entry.get("ok"):
        body = json.dumps(entry.get("result"), default=str)
        cap = min(MAX_RESULT_CHARS, max(budget, 200))
        if len(body) > cap:
            body = body[:cap] + f"… (truncated; {len(body)} chars total)"
        # The JSON is what the model PLANS from. The sentence is what it
        # QUOTES from: given only JSON, small models paste fragments of
        # it into the final answer. Handing them a ready phrasing is
        # cheaper than asking them not to.
        return (f"{entry['tool']}({args}) -> OK: {body}"
                f"\n  say it like this: {_in_words(entry)}")
    return (f"{entry['tool']}({args}) -> ERROR: {entry.get('error')}"
            f"\n  say it like this: {_in_words(entry)}")


#: Longest ready-made phrasing handed back to the model per call.
MAX_PHRASING_CHARS = 220


def _in_words(entry: dict) -> str:
    """The same tool result as one plain-English sentence."""
    tool = str(entry.get("tool", ""))
    try:
        call = ToolCall(name=tool, args=entry.get("args") or {})
        if entry.get("ok"):
            text = present.describe(call, entry.get("result"))
        else:
            text = f"{tool} failed: {str(entry.get('error') or '')[:160]}"
    except Exception:  # noqa: BLE001 — a phrasing slip must not cost a round
        return f"{tool} finished."
    return text[:MAX_PHRASING_CHARS]


def _signature(call: ToolCall) -> str:
    """A stable identity for 'this exact call', for repeat detection."""
    try:
        return call.name + "|" + json.dumps(call.args, sort_keys=True, default=str)
    except Exception:  # noqa: BLE001
        return call.name + "|" + repr(call.args)


# ── pattern loop guards, rolling compression, honest stalls ──

#: when a read tool loops on one subject, the ONE tool to use instead
_PATTERN_INSTEAD = {
    "search_knowledge": "suggest_params() — the curated starting points, "
                        "read whole",
    "get_run": "compare_runs() — the ledger comparison, read whole",
    "read_document": "answer now with what the document already gave you",
    "get_design": "answer now — the DESIGN STATE briefing already holds it",
}


def _subject_of(call: ToolCall) -> str | None:
    """The run/document/query a read tool is aimed at, for loop detection."""
    args = call.args or {}
    name = call.name
    if name == "get_run":
        return str(args.get("tag") or "") or None
    if name == "read_document":
        return str(args.get("name") or "") or None
    if name == "search_knowledge":
        q = str(args.get("query") or "").strip().lower()
        return q or None
    if name == "link_budget":
        f = str(args.get("freq_ghz") or "")
        d = str(args.get("distance_km") or "")
        return "+".join(sorted([f, d])) if (f or d) else None
    return None


def _cut_off_by_thinking(said: str | None, thinking_chars: int) -> bool:
    """The truncation signature: the model thought for thousands of
    characters and its answer is a JSON fragment — the thinking spent
    the whole num_predict budget and the tool plan was truncated."""
    if thinking_chars < 3000:
        return False
    text = (said or "").strip()
    if not text or text == "(no reply)":
        return True              # silence after heavy thinking
    if text[0] in "{[":
        try:
            json.loads(text)
        except ValueError:
            return True          # an unterminated fragment
    return False


def _pattern_refusal(call: ToolCall, tool_counts, subject_counts) -> str | None:
    """The refusal message when a LOOP PATTERN fires, else None.

    The no-design-change read budget is 8: a real tuning session
    legitimately needs several list_runs/get_design reads to map its
    runs. The same-SUBJECT rule stays at 2: re-reading the same run
    cannot find more."""
    name = call.name
    if tool_counts.get(name, 0) > 8:
        return (
            f"ToolError: {name} has been called {tool_counts[name]} times "
            "this turn with no design change in between. Stop reading: act "
            "on what you have, or answer in words with what you found.")
    subject = _subject_of(call)
    if subject and subject_counts.get((name, subject), 0) > 2:
        instead = _PATTERN_INSTEAD.get(name)
        tail = f"Use {instead} instead." if instead else \
            "Answer now with what you have."
        return (f"ToolError: {name} has already been called twice for "
                f"{subject!r} this turn. A successful design change "
                f"(set_params, run_simulation, …) resets this guard — a "
                f"re-read after one is legitimate. If the arguments were "
                f"wrong (a run tag that does not exist — the ledger tags "
                f"look like patch_it3), read the ledger with list_runs "
                f"first. {tail}")
    return None


def _short_lines(calls: list[dict], start: int) -> list[str]:
    """One line per tool result — what an old round is compressed to."""
    lines = []
    for entry in calls[start:]:
        if entry.get("ok"):
            lines.append(f"- {entry.get('tool')}: ok ({entry.get('s')}s)")
        else:
            lines.append(f"- {entry.get('tool')}: FAILED — "
                         f"{str(entry.get('error') or '')[:120]}")
    return lines


def _compress_results(label: str, lines: list[str]) -> str:
    header = (f"TOOL RESULTS ({label} — summarised; the full results "
              "were in earlier messages):")
    return header + "\n" + "\n".join(lines[-40:])


def _model_unreachable(calls: list[dict], error: str) -> str:
    """What the turn says when the model never answers — never a bare
    'timed out': the person gets what WAS done and how to resume."""
    done = [f"{c.get('tool')} ok" for c in calls if c.get("ok")]
    done_text = ", ".join(done[:8]) + (f" (+{len(done) - 8} more)" if len(done) > 8 else "")
    lines = ["The model did not answer in time, so I stopped early.",
             f"What was done this turn: {done_text or 'nothing yet'}.",
             error,
             "Send 'continue' to resume from here — nothing was lost."]
    return "\n".join(lines)


def _jsonable(value):
    try:
        json.dumps(value, default=str)
        return value
    except (TypeError, ValueError):
        return str(value)
