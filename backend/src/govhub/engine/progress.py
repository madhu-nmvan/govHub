"""
Live progress for the two operations in this product long enough to need it:
a document ingest (top of the file) and a chat turn (bottom of the file).

The two keep separate stores with separate records, because a turn has no
files, no passes and no characters and an upload has no stages of thought.
What they share is the discipline, and it is worth stating once: one
module-level lock around every read and every write, snapshots handed out as
copies, a bounded dict, and NOTHING that advances on a timer. A stage or a
counter is published because that work is genuinely happening, so a stall
visibly stalls instead of animating toward a completion that is not coming.

An upload is a single blocking `POST /sessions/{id}/documents` that can run
for the better part of a minute: text has to be parsed out of every file,
then the question bank is swept in batched model calls, then (once routing
has settled) every retained document is matched against the artifact and
assessment questions the triggered teams ask. Until now the only thing on
screen for that whole minute was the word "Reading…" — a label, not progress.
It never changed, so a 40-second wait and a hung request looked identical.

This module is what makes that wait legible. The ingest path publishes each
real transition as it happens; `GET /sessions/{id}/ingest-progress` reads the
latest snapshot. Every number here is observed, never interpolated: a pass
counter ticks when a batch future actually resolves, and a character count is
the length of text genuinely extracted. Nothing advances on a timer, so a
stalled stage visibly stalls instead of animating reassuringly toward a
completion that is not coming.

Deliberately in memory, and deliberately not on the checkpoint. Progress is
worthless a second after it is read and re-reading it must never contend with
the graph's SQLite writer — the whole point is to answer while that writer is
busy. The reader and the writer are different threads of one process, which
holds because FastAPI runs these `def` endpoints in a threadpool. In the
deployed architecture (AgentCore, several Lambdas, no shared memory) this
becomes a streamed progress channel; the shape of the record is what carries
over, not the storage.
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Literal, Optional

__all__ = [
    "begin",
    "start_file",
    "text_read",
    "extraction_planned",
    "pass_done",
    "file_done",
    "start_matching",
    "matching_document_done",
    "finish",
    "snapshot_for_session",
    "forget_session",
    "turn_begin",
    "turn_stage",
    "turn_end",
    "turn_snapshot",
]

# submission_id -> record
_RUNS: dict[str, dict] = {}
# session_id -> submission_id, so a poll costs no database round trip. The
# poll happens WHILE the upload request holds a database session, and making
# the cheap read wait on the expensive write is the exact failure this whole
# module exists to avoid.
_SESSIONS: dict[str, str] = {}

_LOCK = threading.Lock()

# Enough that no realistic dev session evicts a live run, small enough that a
# long-lived process cannot grow without bound. Finished runs are kept (not
# deleted on completion) so the last poll of a flight still sees "done"
# rather than a null that the client would have to guess the meaning of.
_MAX_RUNS = 64

Stage = Literal["reading_text", "extracting", "matching", "done"]
FileStage = Literal["queued", "reading_text", "extracting", "done", "failed"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _evict_if_needed() -> None:
    """Caller holds the lock."""
    if len(_RUNS) <= _MAX_RUNS:
        return
    # Oldest-started first. Never evict something still running.
    finished = [(r["startedAt"], sid) for sid, r in _RUNS.items() if not r["active"]]
    finished.sort()
    for _, sid in finished[: len(_RUNS) - _MAX_RUNS]:
        _RUNS.pop(sid, None)
    for session_id, submission_id in list(_SESSIONS.items()):
        if submission_id not in _RUNS:
            _SESSIONS.pop(session_id, None)


def begin(submission_id: str, session_id: str, files: list[dict]) -> None:
    """Called by the service the moment the files are on disk, BEFORE the
    graph is resumed — so the very first poll a client makes already names
    the files rather than returning nothing for a second."""
    with _LOCK:
        _RUNS[submission_id] = {
            "active": True,
            "stage": "reading_text",
            "startedAt": _now(),
            "fileIndex": 0,
            "fileCount": len(files),
            "captured": 0,
            "matching": None,
            "files": [
                {
                    "filename": f.get("filename") or "",
                    "docType": f.get("docType") or "",
                    "stage": "queued",
                    "characters": None,
                    "passesDone": 0,
                    "passesTotal": None,
                    "captured": 0,
                }
                for f in files
            ],
        }
        _SESSIONS[session_id] = submission_id
        _evict_if_needed()


def _run(submission_id: str) -> Optional[dict]:
    """Caller holds the lock."""
    run = _RUNS.get(submission_id)
    return run if run and run["active"] else None


def _file(run: dict, index: int) -> Optional[dict]:
    files = run["files"]
    return files[index] if 0 <= index < len(files) else None


def start_file(submission_id: str, index: int) -> None:
    with _LOCK:
        run = _run(submission_id)
        if not run:
            return
        run["stage"] = "reading_text"
        run["fileIndex"] = index
        f = _file(run, index)
        if f:
            f["stage"] = "reading_text"


def text_read(submission_id: str, index: int, characters: int) -> None:
    """Text parsing finished for one file. `characters` is the real length of
    what came out — zero is a meaningful answer here (a scanned PDF with no
    text layer), and showing it is how a submitter learns why nothing was
    pre-filled from a file they expected to work."""
    with _LOCK:
        run = _run(submission_id)
        if not run:
            return
        f = _file(run, index)
        if f:
            f["characters"] = characters


def extraction_planned(submission_id: str, index: int, passes: int) -> None:
    """The bank for this file has been sized into batches, so the denominator
    is now known and the bar can become determinate."""
    with _LOCK:
        run = _run(submission_id)
        if not run:
            return
        run["stage"] = "extracting"
        f = _file(run, index)
        if f:
            f["stage"] = "extracting"
            f["passesTotal"] = passes


def pass_done(submission_id: str, index: int) -> None:
    """One batched model call resolved. Called from the `as_completed` loop,
    which yields on the caller's thread, so this is never a race between
    extraction workers."""
    with _LOCK:
        run = _run(submission_id)
        if not run:
            return
        f = _file(run, index)
        if f:
            f["passesDone"] += 1


def file_done(submission_id: str, index: int, captured: int, failed: bool = False) -> None:
    with _LOCK:
        run = _run(submission_id)
        if not run:
            return
        f = _file(run, index)
        if f:
            f["stage"] = "failed" if failed else "done"
            f["captured"] = captured
            # A failed file's bar should not sit at a partial fraction
            # forever — it is finished, just with nothing to show.
            if f["passesTotal"] is not None:
                f["passesDone"] = f["passesTotal"]
        run["captured"] = sum(x["captured"] for x in run["files"])


def start_matching(submission_id: str, documents: int, questions: int) -> None:
    """The cross-document sweep, which belongs to the same wait even though it
    runs in a different graph node: `route` reaches it before the POST that
    started all this returns.

    Its denominator is every RETAINED document, not the files just uploaded —
    a deck from ten minutes ago is re-examined against questions that did not
    exist when it landed — so it is counted separately from `files` rather
    than folded into it."""
    with _LOCK:
        run = _run(submission_id)
        if not run:
            return
        run["stage"] = "matching"
        run["matching"] = {
            "documents": documents,
            "documentsDone": 0,
            "questions": questions,
        }


def matching_document_done(submission_id: str) -> None:
    with _LOCK:
        run = _run(submission_id)
        if not run or not run["matching"]:
            return
        run["matching"]["documentsDone"] += 1


def finish(submission_id: str) -> None:
    with _LOCK:
        run = _RUNS.get(submission_id)
        if not run:
            return
        run["stage"] = "done"
        run["active"] = False
        for f in run["files"]:
            if f["stage"] in ("queued", "reading_text", "extracting"):
                f["stage"] = "done"


def snapshot_for_session(session_id: str) -> Optional[dict]:
    """What the poll endpoint returns. A copy, so a caller serialising it can
    never observe a half-applied update from the ingest thread."""
    with _LOCK:
        submission_id = _SESSIONS.get(session_id)
        run = _RUNS.get(submission_id) if submission_id else None
        if not run:
            return None
        snap: dict[str, Any] = {k: v for k, v in run.items() if k != "files"}
        snap["files"] = [dict(f) for f in run["files"]]
        snap["matching"] = dict(run["matching"]) if run["matching"] else None
        return snap


def forget_session(session_id: str) -> None:
    with _LOCK:
        submission_id = _SESSIONS.pop(session_id, None)
        if submission_id:
            _RUNS.pop(submission_id, None)


# ---------------------------------------------------------------------------
# Chat-turn progress
#
# A sibling of everything above, not an extension of it. A chat turn has no
# files, no passes and no character counts, so reusing the ingest run record
# would mean a shape where most fields are permanently null and a reader has
# to know which half applies to which operation. Same discipline (see the
# module docstring), different record.
#
# A turn is short — a handful of seconds — but it is four DIFFERENT jobs, and
# which one is running is the only thing worth saying about the wait:
#
#   reading    the understand call is in flight, pulling answers out of what
#              the submitter just wrote
#   checking   validation + the relevance judge — pure Python, plus a possible
#              batched judge call
#   writing    the compose call is in flight, writing the prose reply
#   reviewing  the reflect call is in flight, or a recompose retry is running
#
# The rule that makes this feature worth having: a stage is published ONLY
# while that work is genuinely happening. There is no canned sequence and no
# timer here to run one on — the store cannot advance itself, only a caller
# standing next to the real call can advance it. "reviewing" appears when
# reflect actually runs and not otherwise, and when the turn is over the
# record is gone rather than left showing its last stage. A progress line that
# lies is worse than the spinner it replaces: it teaches the submitter that
# the app's status text means nothing, and that lesson is not un-taught.
#
# Keyed by SESSION id, with no alias table. The ingest store needs one because
# its writer works in submission terms while the poll only has a session id; a
# turn is published and polled in session terms at both ends, so the
# indirection would buy nothing and cost a second dict to keep consistent.
#
# Every record here is live by construction: `turn_end` deletes rather than
# marking done, because "no turn in flight" is a real and frequent answer that
# `null` states exactly. That makes `turn_end` a `finally`, not a step on the
# happy path — a caller that only ends the turn when it succeeds leaves a
# stage on screen for a turn that has already failed.
# ---------------------------------------------------------------------------

TurnStage = Literal["reading", "checking", "writing", "reviewing"]

# The submitter-facing line for each stage, authored server-side so the
# wording lives with the thing it describes. The client renders whatever it is
# handed and invents nothing: a stage the client has never heard of still
# arrives with a sentence a person can read, and re-wording a stage — or
# adding one — is a change here rather than a change in every client that
# polls. Plain present tense, no promises about what comes next, no numbers
# that would have to be invented to be shown.
#
# Written the way a person would describe what they are doing, in the first
# person, because the assistant is the one doing it. "Reading your message" is
# narration ABOUT the assistant; "Reading what you wrote…" is the assistant
# talking. The difference is small on the page and large in the ear, and this
# text sits on screen for several seconds every single turn.
#
# Trailing ellipses on purpose: these are unfinished actions, and a full stop
# would read as a completed step in a checklist, which is exactly the
# progress-bar-theatre feel worth avoiding.
_TURN_LABELS: dict[str, str] = {
    "reading": "Reading what you wrote…",
    "checking": "Checking how well it answers the question…",
    "writing": "Working out what to say…",
    "reviewing": "Just double-checking my reply…",
    # The answer path, which reports nothing before these existed. Saving the
    # last intake answer is the longest wait in the whole flow — routing
    # settles, every triggered team's questionnaire appears, and the uploaded
    # documents are swept against it — and the chat sat silent through all of
    # it, which reads as a hang rather than as work.
    "saving": "Processing your request…",
    "routing": "Working out which teams need to review this…",
    "matching": "Checking your documents against what each team asks for…",
}

# session_id -> {"stage", "label", "startedAt"}
_TURNS: dict[str, dict] = {}

# Its own lock, not the ingest one. The two stores share no state, and a chat
# poll has no business queueing behind an upload's bookkeeping.
_TURN_LOCK = threading.Lock()

# A ceiling, not a working limit: entries are removed when their turn ends, so
# this only ever reclaims records whose caller died between `turn_begin` and
# `turn_end`. Far more than the concurrent turns any single process will see.
_MAX_TURNS = 64


def _evict_turns_if_needed() -> None:
    """Caller holds `_TURN_LOCK`.

    Oldest-begun first, same intent as `_evict_if_needed` above, but it cannot
    use that one's "never evict something still running" rule: every turn here
    claims to be running, so a leaked record would be immortal and the dict
    would be unbounded. Insertion order IS begin order, and stays that way:
    assigning an existing key (what `turn_stage` does) leaves its position
    alone, and `turn_begin` deletes before inserting so a new turn goes to the
    back. The front of the dict is therefore the longest-running turn, which is
    the one most likely to be a leak rather than a live call.
    """
    while len(_TURNS) > _MAX_TURNS:
        _TURNS.pop(next(iter(_TURNS)))


def turn_begin(session_id: str) -> None:
    """A turn has started; the understand call is about to go out.

    Clears anything left over for this session first, so a previous turn that
    never reached `turn_end` cannot bleed its last stage into this one. The
    re-insert (rather than an in-place overwrite) is what keeps dict order
    equal to begin order for eviction.
    """
    with _TURN_LOCK:
        _TURNS.pop(session_id, None)
        _TURNS[session_id] = {
            "stage": "reading",
            "label": _TURN_LABELS["reading"],
            "startedAt": _now(),
        }
        _evict_turns_if_needed()


def turn_stage(session_id: str, stage: TurnStage) -> None:
    """Advance to `stage` and stamp the moment it began.

    Call this immediately before the work it names, never after — the stamp is
    read as "this has been running since", and a stage published on completion
    would date the next wait to the end of the last one.

    A no-op when no turn is in flight for this session. That is not defensive
    padding: `turn_end` runs in a `finally`, so a late or duplicated call from
    an unwinding caller is ordinary, and it must not resurrect a record the
    poll has correctly stopped returning.

    Re-declaring the stage that is already showing restamps it, because the
    only reason to call this twice is a second piece of work of the same kind
    — a recompose retry going back through `reviewing` is exactly that, and it
    is a fresh wait, not a continuation of the first one.
    """
    with _TURN_LOCK:
        if session_id not in _TURNS:
            return
        label = _TURN_LABELS.get(stage)
        if label is None:
            # An unpublishable stage is a bug in the caller, and this is not
            # the place to raise over it — a progress label must never take
            # down a chat turn. Drop the record instead of leaving the last
            # stage showing: when the store cannot say what is running, saying
            # nothing is the only honest option left.
            _TURNS.pop(session_id, None)
            return
        _TURNS[session_id] = {"stage": stage, "label": label, "startedAt": _now()}


def turn_end(session_id: str) -> None:
    """The turn is over — succeeded, failed, or raised. Nothing is in flight,
    so the poll goes back to `null` rather than holding the last stage on
    screen over work that has already stopped.

    Safe for a session with no turn in flight, which is what lets it sit in a
    `finally` without the caller tracking whether `turn_begin` was reached.
    """
    with _TURN_LOCK:
        _TURNS.pop(session_id, None)


def turn_snapshot(session_id: str) -> Optional[dict]:
    """What the poll endpoint returns: the current stage, or None when no turn
    is in flight. A fresh dict, so a caller serialising it can never observe a
    half-applied update from the turn's thread."""
    with _TURN_LOCK:
        turn = _TURNS.get(session_id)
        if not turn:
            return None
        return {
            "stage": turn["stage"],
            "label": turn["label"],
            "startedAt": turn["startedAt"],
        }
