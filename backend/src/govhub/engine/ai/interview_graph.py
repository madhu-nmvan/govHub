"""The real interview agent: a LangGraph StateGraph that turns ONE free-text
chat turn into (a) every question in the current pending bank it can validly
answer — not just the one on screen — and (b) a reply that sounds like a
person who was listening.

Graph shape:

    call_model → validate_and_decide → route ┬→ respond_progress   (captured it)
                                             ├→ respond_probe      (answered, but not this question)
                                             ├→ respond_steering   (skip / back / why / don't know)
                                             ├→ respond_redirect   (wandered off the task)
                                             └→ respond_direct     (asked us something, fairly)

Design choices, and why:

- ONE model call per turn. Intent, scope, every extractable match and a
  candidate reply all come back together, so latency is one round trip no
  matter which branch fires. The only other call is the relevance judge, and
  that one is batched across the whole turn (app/ai/matching.py).

- "Was the currently-asked question answered" is NEVER taken on the model's
  word. `_node_validate_and_decide` computes it from the POST-VALIDATION
  match list — the same type/options check the document extractor uses. A
  claimed answer that doesn't survive validation is not an answer.

- Multi-capture is unscoped: one message can answer the current question,
  none, or five others from anywhere in the pending bank. Every side-capture
  clears the same bar as the current question; there is no looser standard
  for "bonus" answers.

- ON TOPIC IS NOT A QUALITY BAR. The judge returns two independent verdicts
  (app/ai/relevance_graph.py): `score` for how complete an answer is, and
  `onTopic` for whether it addressed the question at all. Only `onTopic` can
  send someone back round. "Deloitte" is a complete answer to "who is the
  vendor?" and must never be re-asked for being short — routing on `score`
  would turn the assistant into a pedant about writing style.

- ONE PROBE PER QUESTION, EVER. `probed_question_ids` carries across turns.
  A second off-topic answer to the same question is accepted and flagged for
  the reviewer instead of asked again. An assistant that asks twice is
  thorough; one that asks three times is broken, and the submitter is the
  one who pays for the difference.

- The conversation is bounded on purpose. `_DIGRESSION_BUDGET` counts
  consecutive turns that captured nothing. Past it, elaboration stops and
  the question is simply re-asked — this is an intake form with a legal
  record at the end of it, not an open chat, and a session that never
  converges is a session that never dispatches.
"""
from __future__ import annotations

import json
from typing import Any, Optional, TypedDict

from langgraph.graph import StateGraph, END

from govhub.engine.question_bank import BankQuestion
from govhub.engine.ai.llm import chat_completion
from govhub.engine.ai.matching import question_bank_json, validate_matches

_MAX_HISTORY_TURNS = 10

# Consecutive non-capturing turns before the assistant stops offering to
# elaborate and just re-asks. Two is enough for a genuine question plus one
# follow-up; a third is a conversation that has stopped being about the form.
_DIGRESSION_BUDGET = 2

_STEERING_INTENTS = {"skip", "back", "why", "dont_know", "same_as_before"}


class InterviewState(TypedDict, total=False):
    user_message: str
    history: list[dict[str, str]]  # [{role: "ai"|"user", content: str}], most recent last
    pending_bank: list[BankQuestion]
    current_question_id: Optional[str]
    # Carried across turns by the caller so the caps actually cap.
    probed_question_ids: list[str]
    digressions: int
    answered_summary: list[dict[str, Any]]  # [{questionId, text, value}]
    raw_model_json: str
    matches: list[dict[str, Any]]
    current_answered: bool
    off_topic_current: bool
    reply: str
    intent: str
    scope: str
    action: str  # what the caller must DO: none | skip | reopen
    action_question_id: Optional[str]


_SYSTEM_PROMPT = """You are a governance-intake interview assistant having a live chat with a
submitter. You will be given: the question currently being asked, the FULL list of every
question still unanswered in this round (id/text/type/allowed values), what they have already
confirmed, a little recent conversation history, and their newest message.

Your job, in one pass:

1. scope: how this message relates to the intake.
   - "on_task": engages with a pending question, or is a direct question about one.
   - "adjacent": about the PROCESS — who reviews this, how long it takes, why a team is
     involved, what happens after dispatch. Legitimate, answer briefly, then get back to work.
   - "off_topic": anything else. Chit-chat, unrelated technical questions, general questions
     about the company, requests for advice outside this intake.

2. intent, one of:
   - "answer": gives real information about any pending question.
   - "skip": wants to pass on the current question ("skip", "next", "come back to it").
   - "back": wants to change an earlier answer ("go back", "I got that wrong").
   - "why": asking why this question is being asked or who needs it.
   - "dont_know": genuinely does not know the answer.
   - "same_as_before": says it matches something already answered.
   - "other": none of the above.

3. matches: EVERY pending question (not just the current one) this message gives real,
   specific, unambiguous evidence for. Never guess, never infer from silence, never pad.
   Each value must be valid for that question's type:
   - boolean -> true/false (JSON booleans)
   - select -> exactly one listed option, verbatim
   - multiselect -> a JSON array of listed options, verbatim
   - text/number/date -> a plain value taken from the message
   For "same_as_before", resolve it against what they already confirmed and emit the real
   value as a normal match — never the words "same as before".

4. reply: ONE short, warm, human turn. Never repeat a question verbatim; react to what they
   actually said. Specifically:
   - scope "adjacent": answer the process question in one sentence, then return to the
     pending question in the same breath.
   - scope "off_topic": do NOT engage with the subject. One friendly line that steers back,
     without lecturing them and without being cold about it.
   - intent "why": say plainly what the question is for, grounded ONLY in the question text,
     type and options you were given. Never invent policy, thresholds, or team names you
     were not given. If you cannot answer from what you have, say so and suggest their
     governance contact.
   - intent "answer" where the current question is now covered: leave reply "" — the system
     composes that acknowledgment itself from verified data.

Some confirmed answers carry `[from ...]` — the document and passage they were read out of.
When one is relevant to what you are asking, SAY SO and confirm rather than asking cold:
"your deck says Deloitte — still right?" rather than "who is the vendor?". Cite only what
that marker actually says; never claim a document said something it does not.

Never state a policy, control, threshold or requirement that was not given to you. You are
recording answers, not advising on governance.

Respond with STRICT JSON only, no prose outside it, exactly this shape:
{"scope": "on_task"|"adjacent"|"off_topic", "intent": "answer"|"skip"|"back"|"why"|"dont_know"|"same_as_before"|"other", "matches": [{"questionId": "...", "value": <...>, "confidence": 0.0, "evidence": "..."}], "reply": "..."}
"""


def _build_user_prompt(state: InterviewState) -> str:
    current = next(
        (q for q in state["pending_bank"] if q.question_id == state.get("current_question_id")), None
    )
    history_lines = "\n".join(
        f"{h['role']}: {h['content']}" for h in state.get("history", [])[-_MAX_HISTORY_TURNS:]
    )
    # A compact view of what is already settled. This is what lets the agent
    # resolve "same as before", avoid re-asking something the document already
    # answered, and reason across answers instead of treating each in isolation.
    confirmed = state.get("answered_summary") or []
    confirmed_lines = (
        "\n".join(
            f"- {a['text']}: {a['value']}" + (f"  [from {a['source']}]" if a.get("source") else "")
            for a in confirmed[:40]
        )
        or "(nothing yet)"
    )
    return (
        "CURRENT QUESTION: "
        + json.dumps(
            {
                "questionId": current.question_id,
                "text": current.text,
                "type": current.type,
                "options": current.options or None,
            }
            if current
            else None
        )
        + "\n\nALREADY CONFIRMED BY THIS SUBMITTER:\n"
        + confirmed_lines
        + "\n\nALL PENDING QUESTIONS THIS ROUND:\n"
        + json.dumps(question_bank_json(state["pending_bank"]), indent=2)
        + "\n\nRECENT CONVERSATION:\n"
        + (history_lines or "(start of conversation)")
        + "\n\nSUBMITTER'S NEW MESSAGE:\n"
        + state["user_message"]
    )


def _node_call_model(state: InterviewState) -> InterviewState:
    try:
        raw = chat_completion(_SYSTEM_PROMPT, _build_user_prompt(state), json_mode=True, max_tokens=1200)
    except Exception:
        # Degrade to "didn't catch that" rather than crash the turn — the
        # deterministic chip/text-box fallback in the UI still works even if
        # this call fails outright.
        raw = '{"scope": "on_task", "intent": "other", "matches": [], "reply": ""}'
    return {"raw_model_json": raw}


def _node_validate_and_decide(state: InterviewState) -> InterviewState:
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    try:
        parsed = json.loads(state.get("raw_model_json") or "{}")
    except json.JSONDecodeError:
        parsed = {}

    matches = validate_matches(
        parsed.get("matches", []) if isinstance(parsed.get("matches"), list) else [], bank_by_id
    )
    intent = parsed.get("intent")
    if intent not in ({"answer", "other"} | _STEERING_INTENTS):
        intent = "other"
    scope = parsed.get("scope") if parsed.get("scope") in ("on_task", "adjacent", "off_topic") else "on_task"
    model_reply = (parsed.get("reply") or "").strip()

    current_id = state.get("current_question_id")

    # Ground truth, computed here — never the model's claim about itself.
    # An off-topic answer is NOT a capture: it stays out of the record, so a
    # submitter is never shown as having answered something they didn't.
    current_match = next((m for m in matches if m["questionId"] == current_id), None) if current_id else None
    already_probed = current_id in set(state.get("probed_question_ids") or [])

    off_topic_current = bool(current_match) and current_match.get("onTopic") is False
    if off_topic_current and not already_probed:
        # First miss: drop it and ask once. Nothing is recorded.
        matches = [m for m in matches if m["questionId"] != current_id]
        current_answered = False
    else:
        # On topic, or a second attempt. A second attempt is KEPT — see the
        # one-probe rule in the module docstring. It stays flagged by its own
        # relevance score, which the reviewer sees, so accepting it is not
        # the same as pretending it was good.
        current_answered = current_match is not None
        off_topic_current = False

    return {
        "matches": matches,
        "current_answered": current_answered,
        "off_topic_current": off_topic_current,
        "intent": intent,
        "scope": scope,
        "reply": model_reply,
    }


def _route(state: InterviewState) -> str:
    if state.get("current_answered"):
        return "respond_progress"
    if state.get("off_topic_current"):
        return "respond_probe"
    if state.get("intent") in _STEERING_INTENTS:
        return "respond_steering"
    if state.get("scope") == "off_topic":
        return "respond_redirect"
    if state.get("intent") == "other" and not state.get("matches"):
        return "respond_direct"
    return "respond_probe"


def _side_capture_note(state: InterviewState) -> str:
    others = [m for m in state["matches"] if m["questionId"] != state.get("current_question_id")]
    if len(others) == 1:
        return " That covered one more below, too."
    if others:
        return f" That covered {len(others)} more below, too."
    return ""


def _node_respond_progress(state: InterviewState) -> InterviewState:
    """Acknowledge what was actually heard.

    The model's own reply is used when it produced one, because "Vendor-hosted,
    got it." is worth a great deal more than the same four characters on all
    156 questions. The side-capture COUNT is appended deterministically —
    that part is a factual claim about the record and is not left to prose.
    """
    ack = (state.get("reply") or "").strip()
    if not ack:
        ack = "Got that."
    return {"reply": ack.rstrip() + _side_capture_note(state)}


def _node_respond_probe(state: InterviewState) -> InterviewState:
    """The current question is still open. Ask once more, then never again.

    Marks the question as probed so the next pass through
    `_node_validate_and_decide` accepts whatever comes back.
    """
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current_id = state.get("current_question_id")
    current = bank_by_id.get(current_id) if current_id else None

    reply = state.get("reply") or ""
    if not reply and current:
        reply = current.text  # last-resort: the question as written
    reply = (reply.rstrip() + _side_capture_note(state)).strip()

    probed = list(state.get("probed_question_ids") or [])
    if current_id and current_id not in probed:
        probed.append(current_id)
    return {"reply": reply, "probed_question_ids": probed}


def _node_respond_steering(state: InterviewState) -> InterviewState:
    """Skip, go back, why, or don't know — the things people say mid-form.

    `action` is the instruction to the caller: this node does not mutate the
    record itself, it reports what the submitter asked for so the graph node
    that owns the answers can carry it out.
    """
    intent = state.get("intent")
    current_id = state.get("current_question_id")
    reply = (state.get("reply") or "").strip()

    if intent == "skip":
        return {
            "reply": reply or "No problem — skipping that one. You can come back to it any time.",
            "action": "skip",
            "action_question_id": current_id,
        }
    if intent == "dont_know":
        return {
            "reply": reply
            or "That's fine — I'll mark it as not known so it doesn't hold you up, and the reviewer can ask if they need it.",
            "action": "skip",
            "action_question_id": current_id,
        }
    if intent == "back":
        return {
            "reply": reply or "Of course — which one would you like to change?",
            "action": "reopen",
            "action_question_id": None,
        }
    # "why" and "same_as_before" that produced no usable match: the model's
    # grounded explanation is the whole response.
    return {"reply": reply or "Let me put that another way."}


def _node_respond_redirect(state: InterviewState) -> InterviewState:
    """Wandered off the intake. Steer back without being a bouncer about it.

    Past the digression budget the assistant stops offering conversation and
    simply asks the question again. Warmth is finite and this is a form.
    """
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current_id = state.get("current_question_id")
    current = bank_by_id.get(current_id) if current_id else None
    spent = int(state.get("digressions") or 0)

    if spent >= _DIGRESSION_BUDGET:
        asked = current.text if current else "the question above"
        # A third attempt is not someone being chatty — it is someone who
        # genuinely needs something this interview cannot give them. Repeating
        # the redirect a third time is stonewalling; naming the real route out
        # is the only answer that actually helps, and it is the honest one:
        # this agent records answers, it does not advise on governance.
        if spent > _DIGRESSION_BUDGET:
            return {
                "reply": (
                    "That one is really for your governance contact rather than me — "
                    f"I can only record answers on this request. Whenever you're ready: {asked}"
                )
            }
        return {"reply": f"Let's come back to that another time. For now — {asked}"}

    reply = (state.get("reply") or "").strip()
    if not reply:
        tail = f" Right now I still need: {current.text}" if current else ""
        reply = f"Happy to pick that up another time.{tail}"
    return {"reply": reply}


def _node_respond_direct(state: InterviewState) -> InterviewState:
    current_id = state.get("current_question_id")
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current = bank_by_id.get(current_id) if current_id else None
    reply = state.get("reply") or (current.text if current else "Could you tell me more?")
    return {"reply": reply}


def build_interview_graph():
    graph = StateGraph(InterviewState)
    graph.add_node("call_model", _node_call_model)
    graph.add_node("validate_and_decide", _node_validate_and_decide)
    graph.add_node("respond_progress", _node_respond_progress)
    graph.add_node("respond_probe", _node_respond_probe)
    graph.add_node("respond_steering", _node_respond_steering)
    graph.add_node("respond_redirect", _node_respond_redirect)
    graph.add_node("respond_direct", _node_respond_direct)

    graph.set_entry_point("call_model")
    graph.add_edge("call_model", "validate_and_decide")
    graph.add_conditional_edges(
        "validate_and_decide",
        _route,
        {
            "respond_progress": "respond_progress",
            "respond_probe": "respond_probe",
            "respond_steering": "respond_steering",
            "respond_redirect": "respond_redirect",
            "respond_direct": "respond_direct",
        },
    )
    for node in (
        "respond_progress",
        "respond_probe",
        "respond_steering",
        "respond_redirect",
        "respond_direct",
    ):
        graph.add_edge(node, END)
    return graph.compile()


_compiled_graph = None


def run_interview_turn(
    user_message: str,
    history: list[dict[str, str]],
    pending_bank: list[BankQuestion],
    current_question_id: Optional[str],
    probed_question_ids: Optional[list[str]] = None,
    digressions: int = 0,
    answered_summary: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Synchronous entry point for one chat turn.

    The three trailing arguments are conversation memory the CALLER owns and
    persists — this graph is stateless between turns, so a cap that lived only
    in here would reset on every message and cap nothing.
    """
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_interview_graph()
    result: InterviewState = _compiled_graph.invoke(
        {
            "user_message": user_message,
            "history": history,
            "pending_bank": pending_bank,
            "current_question_id": current_question_id,
            "probed_question_ids": probed_question_ids or [],
            "digressions": digressions,
            "answered_summary": answered_summary or [],
        }
    )
    return {
        "matches": result.get("matches", []),
        "currentAnswered": result.get("current_answered", False),
        "reply": result.get("reply", ""),
        "scope": result.get("scope", "on_task"),
        "intent": result.get("intent", "other"),
        "probedQuestionIds": result.get("probed_question_ids", probed_question_ids or []),
        "action": result.get("action", "none"),
        "actionQuestionId": result.get("action_question_id"),
    }
