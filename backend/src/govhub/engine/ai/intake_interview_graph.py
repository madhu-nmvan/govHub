"""The Round 1 conversational agent — governance INTAKE, spoken like someone
who can actually see which teams are still on the fence and why a given
question matters to this specific submission.

This is a SEPARATE graph from app/ai/interview_graph.py (the original,
single-call intake agent) and a sibling to app/ai/team_interview_graph.py
(the Round 2 equivalent, built first — read that module's docstring for the
full case for four stages over one). Both siblings share the same shape for
the same reason: extraction and phrasing are different jobs, and one model
call trying to do both tends to do both worse than splitting them does.

What makes intake different from Round 2, and why this is its own module
rather than team_interview_graph.py with a flag:

- Round 2 is a known-teams, known-needs game: routing has already settled,
  every question belongs to a real named team, and the agent says so. Round
  1 is the opposite — it is HOW the team list gets decided, and every
  question it asks is judged by one thing only: does this still change the
  outcome (app/routing_engine.py's whole reason for existing). The old
  interview_graph.py's "why am I being asked this" answer had nothing to
  ground itself in beyond the bare question text — `BankQuestion` never
  carried a rationale, so the model could only paraphrase what was already
  on screen. `routing_context` (built by
  app.graph.submission_graph._routing_context, from data the routing engine
  already computed) closes that gap: which UNDECIDED teams, by name, this
  specific question could still resolve, and how many of the whole set
  remain open. Nothing in it is invented, and nothing in it duplicates the
  question's own published rationale/helpText, which `BankQuestion` now also
  carries (see app/question_bank.py) — compose is told to lead with the
  concrete, per-submission fact (team names, a live count) rather than
  repeat copy the submitter can already see under the question.

- Skipping is not offered here the way it is in Round 2. A Round 1 question
  is one of the few still capable of changing which teams get engaged at
  all; app/graph/submission_graph.py declines the skip outright for intake,
  independent of anything this graph decides — see its own docstring. This
  graph still has to recognise the intent correctly (so the caller knows
  which override message applies to "skip" versus "don't know" — they are
  not the same thing and should not read as one), it just never gets to act
  on it unilaterally.

Graph shape — identical stages to team_interview_graph.py, deliberately, so
the two read as one family rather than two designs that happened to agree:

    understand ──> decide ──> compose ──> reflect ──┬─(ok)──> finalize
                                  ▲                  │
                                  └──(needs fixing)───┘  (bounded to ONE loop)

- UNDERSTAND: one strict-JSON extraction call — scope, intent, every
  question in the live bank this message gives real evidence for. No
  phrasing.

- DECIDE: pure Python. Every match is re-validated against the question's
  real type/options (app.ai.matching, shared with document extraction and
  Round 2). Whether the CURRENT question counts as answered is computed
  here, never asserted by the model. The one-probe-per-question rule is
  reimplemented independently, same as team_interview_graph.py — this
  module does not import from either sibling, so a change here cannot
  silently reach into Round 2's behavior or the retired single-call agent's.

- COMPOSE: a second, separate model call: given the SITUATION decide worked
  out, the real routing facts for whatever comes next, and the question's
  own published rationale/helpText, write ONE natural transition line. Never
  restates the next question — TeamChat.tsx's sibling, IntakeChat.tsx,
  deterministically renders the literal question text right after this
  reply whenever one is pending, so a reply that previewed it would say the
  same thing twice in the same turn.

- REFLECT: a small, bounded self-correction pass — catches an invented team
  fact, a restated/previewed question, or a near-duplicate of the previous
  turn, and can send ONE turn back to COMPOSE with the specific problem
  named. Never blocks a good reply if the reflect call itself errors.

Degrades the same way as every real-AI path in this app: any node's model
call failing falls back to a plain, honest, deterministic line rather than
crashing the turn, and the whole graph is wrapped again at the
AIProvider.intake_interview_turn call site for the same reason.
"""
from __future__ import annotations

import contextvars
import json
from typing import Any, Callable, Optional, TypedDict

from langgraph.graph import StateGraph, END

from govhub.engine.question_bank import BankQuestion, promises_a_list_it_does_not_have
from govhub.engine.ai.drafting import is_draft_eligible
from govhub.engine.ai.llm import chat_completion
from govhub.engine.ai.matching import question_bank_json, validate_matches

_MAX_HISTORY_TURNS = 10

# Same numeric budget as the two sibling graphs, same reasoning — defined
# again rather than imported so this module has no dependency on either.
_DIGRESSION_BUDGET = 2

_STEERING_INTENTS = {"confused", "back", "why", "dont_know", "same_as_before"}

# Round 1 gets MORE patience than Round 2, not less. A team question that never
# gets a good answer becomes a follow-up; a routing question that never gets a
# good answer means a governance team is never engaged at all and nobody ever
# finds out. There is also no skip chip here to fall back on, so the ladder is
# the only mechanism — it can afford an extra rung before giving up and taking
# the submitter's words at face value.
_CLARIFY_BEFORE_ACCEPT = 3

# Where rephrasing stops and resolving starts. One rung later than Round 2 for
# the same reason.
_CLARIFY_RESOLVE_AT = 3


class IntakeInterviewState(TypedDict, total=False):
    user_message: str
    history: list[dict[str, str]]
    pending_bank: list[BankQuestion]
    current_question_id: Optional[str]
    probed_question_ids: list[str]
    digressions: int
    answered_summary: list[dict[str, Any]]
    # {"byQuestion": {questionId: [{teamId, teamName}, ...]}, "undecidedCount":
    #  int, "teamsDecided": int, "teamsTotal": int}
    routing_context: dict[str, Any]
    # {questionId: how many times we have tried to explain THIS question}.
    # Deliberately separate from `digressions` — confusion about the question
    # is engagement, drifting off it is not, and neither may spend the other's
    # budget.
    clarify_rounds: dict[str, int]

    raw_understand_json: str
    matches: list[dict[str, Any]]
    current_answered: bool
    off_topic_current: bool
    intent: str
    scope: str

    situation: str
    critique: str
    recompose_attempted: bool
    draft_reply: str
    reply: str

    # A proposed ANSWER (not a proposed reply) the submitter can edit or send.
    # {"questionId", "value", "displayValue", "rationale"} or absent.
    draft: dict[str, Any]

    action: str
    action_question_id: Optional[str]



# The progress hook lives in a ContextVar, NOT in graph state.
#
# It was in state, which cost every real turn: LangGraph serialises state with
# msgpack, a function is not serialisable, so the invoke raised
# `TypeError: Type is not msgpack serializable: function` — and because the
# provider wraps this call in a degrade-to-stub `except Exception`, the failure
# was completely silent. Every submitter got "I can't read free text without a
# connected AI provider" while the provider was configured and working.
#
# A ContextVar keeps the same property that made state attractive (the graph
# still takes no dependency on the app — the caller supplies the hook, this
# module only calls it) without ever putting a callable somewhere it will be
# serialised. It is also correct under the threadpool FastAPI runs sync
# endpoints in: each turn sets it for its own context only.
_ON_STAGE: contextvars.ContextVar[Optional[Callable[[str], None]]] = contextvars.ContextVar(
    "interview_on_stage", default=None
)


def _report(stage: str) -> None:
    """Announce the node that is STARTING, if anyone asked to be told.

    Called at the top of a node rather than around the graph, because that is
    the only placement that cannot lie: the stage on screen is whatever node
    is actually executing, so a slow model call visibly sits on its own stage
    instead of animating onward, and a node that does not run this turn (the
    conditional draft hop, compose's retry when reflect was happy) never
    reports one. Nothing here is on a timer.

    Every call is wrapped, without exception. Progress reporting is
    decoration; this graph's job is to answer the submitter. A caller whose
    callback raises must lose their progress line, never their turn.
    """
    on_stage = _ON_STAGE.get()
    if on_stage is None:
        return
    try:
        on_stage(stage)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# understand — extraction only, no phrasing
# ---------------------------------------------------------------------------

_UNDERSTAND_SYSTEM_PROMPT = """You are reading ONE chat message from a submitter at the start of a
governance request — Round 1, the intake interview that decides WHICH governance teams need to see
this request at all. Nothing is routed yet. You will be given the question currently on screen, the
FULL list of every question still outstanding in this round (id/text/type/allowed values), what this
submitter has already confirmed, a little recent conversation, and their newest message.

Extract, precisely — do not phrase anything, that is a separate step:

1. scope: "on_task" (engages a pending question, or asks about one directly), "adjacent" (about the
   PROCESS — who reviews this, how long, why a question is even being asked), or "off_topic"
   (anything else).
2. intent, exactly one of:
   - "answer": gives real information about any pending question.
   - "confused": does not understand the question. "what do you mean", "i didn't get", "huh?",
     "can you rephrase" — or an attempt that shows they read it to mean something other than what
     it asks.
   - "dont_know": understands the question perfectly well but does not have the fact. Someone who
     does not know may still want help working it out, so this is never the end of the exchange.
   - "back": wants to change an earlier answer.
   - "why": asking why something is being asked.
   - "same_as_before": says it matches something already answered.
   - "greeting": a bare hello with nothing else in it — "hi", "hello hello", "hey there",
     "good morning". Only when the message carries NO other content; a greeting followed by a
     real answer is an "answer".
   - "other": none of the above.
   There is deliberately NO "skip" intent and you must never invent one. These questions decide
   which governance teams ever see this request, so not one of them can be passed on — there is no
   skip button here and nothing you can classify will produce one. If they ask to pass, move on, or
   literally type "skip", classify by WHY: "confused" if they did not understand it, "dont_know" if
   they understood it but lack the fact, "other" if neither fits.
3. matches: EVERY pending question (not just the current one) this message gives real, specific,
   unambiguous evidence for. Never guess, never infer from silence, never pad. A rich first message
   ("this is a vendor renewal, Deloitte, cloud-hosted") can answer several questions at once — pull
   out all of them, not only the one on screen. Each value valid for that question's type — boolean:
   true/false; select: exactly one listed option, verbatim; multiselect: a JSON array of listed
   options, verbatim; text/number/date: a plain value taken from the message. For "same_as_before",
   resolve against what is already confirmed and emit the real value — never the literal words
   "same as before".

Respond with STRICT JSON only, no prose outside it, exactly this shape:
{"scope": "on_task"|"adjacent"|"off_topic", "intent": "answer"|"confused"|"dont_know"|"back"|"why"|"same_as_before"|"greeting"|"other", "matches": [{"questionId": "...", "value": <...>, "confidence": 0.0, "evidence": "..."}]}
"""


def _current_question_json(bank: list[BankQuestion], current_question_id: Optional[str]) -> Optional[dict]:
    current = next((q for q in bank if q.question_id == current_question_id), None)
    if not current:
        return None
    return {
        "questionId": current.question_id,
        "text": current.text,
        "type": current.type,
        "options": current.options or None,
        "rationale": current.rationale,
        "helpText": current.help_text,
    }


def _build_understand_prompt(state: IntakeInterviewState) -> str:
    bank = state["pending_bank"]
    history_lines = "\n".join(
        f"{h['role']}: {h['content']}" for h in state.get("history", [])[-_MAX_HISTORY_TURNS:]
    )
    confirmed = state.get("answered_summary") or []
    confirmed_lines = (
        "\n".join(f"- {a['text']}: {a['value']}" for a in confirmed[:40]) or "(nothing yet)"
    )
    # Static-first, volatile-last — same latency reasoning as the Round 2
    # graph's builder, see the comment there. The bank is the biggest and most
    # stable part of this prompt, so it leads and becomes a cacheable prefix;
    # everything that changes per turn follows it, with the submitter's own
    # message last. Identical content, identical behaviour.
    return (
        "ALL PENDING INTAKE QUESTIONS:\n"
        + json.dumps(question_bank_json(bank), indent=2)
        + "\n\nCURRENT QUESTION: "
        + json.dumps(_current_question_json(bank, state.get("current_question_id")))
        + "\n\nALREADY CONFIRMED:\n"
        + confirmed_lines
        + "\n\nRECENT CONVERSATION:\n"
        + (history_lines or "(start of conversation)")
        + "\n\nSUBMITTER'S NEW MESSAGE:\n"
        + state["user_message"]
    )


def _node_understand(state: IntakeInterviewState) -> IntakeInterviewState:
    _report("reading")
    try:
        raw = chat_completion(
            _UNDERSTAND_SYSTEM_PROMPT, _build_understand_prompt(state), json_mode=True, max_tokens=900
        )
    except Exception:
        raw = '{"scope": "on_task", "intent": "other", "matches": []}'
    return {"raw_understand_json": raw}


# ---------------------------------------------------------------------------
# decide — pure Python: validate what was extracted, work out the situation
# ---------------------------------------------------------------------------


def _node_decide(state: IntakeInterviewState) -> IntakeInterviewState:
    _report("checking")
    bank = state["pending_bank"]
    bank_by_id = {q.question_id: q for q in bank}
    try:
        parsed = json.loads(state.get("raw_understand_json") or "{}")
    except json.JSONDecodeError:
        parsed = {}

    matches = validate_matches(
        parsed.get("matches", []) if isinstance(parsed.get("matches"), list) else [], bank_by_id
    )
    intent = parsed.get("intent")
    if intent not in ({"answer", "other", "greeting"} | _STEERING_INTENTS):
        intent = "other"
    scope = parsed.get("scope") if parsed.get("scope") in ("on_task", "adjacent", "off_topic") else "on_task"

    current_id = state.get("current_question_id")
    current_match = next((m for m in matches if m["questionId"] == current_id), None) if current_id else None

    clarify_rounds = dict(state.get("clarify_rounds") or {})
    prior_rounds = int(clarify_rounds.get(current_id, 0)) if current_id else 0

    # Ground truth, computed here — never the model's claim about itself.
    #
    # An answer that does not address the question is not recorded while the
    # ladder still has rungs left; it is dropped and the question is explained
    # again. Once the ladder is spent the answer IS taken, exactly as written,
    # with its own low relevance score attached — that score is what tells a
    # reviewer to look closely, and it beats an assistant that asks forever.
    off_topic_current = bool(current_match) and current_match.get("onTopic") is False
    if off_topic_current and prior_rounds < _CLARIFY_BEFORE_ACCEPT:
        matches = [m for m in matches if m["questionId"] != current_id]
        current_answered = False
    else:
        current_answered = current_match is not None
        off_topic_current = False

    probed = list(state.get("probed_question_ids") or [])
    if off_topic_current and current_id and current_id not in probed:
        probed.append(current_id)

    spent = int(state.get("digressions") or 0)
    captured_ids = {m["questionId"] for m in matches}

    # Confusion, a missing fact, an unusable attempt and a bare "skip" all land
    # in the ladder, which differentiates them by ROUND rather than by intent.
    # That is what makes it impossible to talk past a routing question — and
    # unlike Round 2 there is no chip here, so the ladder is the whole story.
    needs_clarify = False
    situation = "direct"

    if current_answered:
        remaining_after = [q for q in bank if q.question_id not in captured_ids]
        situation = "progress_done" if not remaining_after else "progress_more"
        clarify_rounds.pop(current_id, None)
    elif intent == "back":
        situation = "steering_back"
    elif intent in ("why", "same_as_before"):
        situation = "steering_why"
    elif intent == "greeting":
        # Deliberately ABOVE the drift branch, so saying hello never spends a
        # digression and never advances the clarify ladder. Someone opening
        # with "hi" has not drifted off the task; they have not started it.
        situation = "greeting"
    elif scope == "off_topic" and intent not in ("confused", "dont_know", "greeting") and not off_topic_current:
        situation = "redirect_final" if spent > _DIGRESSION_BUDGET else (
            "redirect_budget" if spent >= _DIGRESSION_BUDGET else "redirect"
        )
    elif current_id:
        needs_clarify = True
    else:
        situation = "direct"

    if needs_clarify:
        rounds = prior_rounds + 1
        clarify_rounds[current_id] = rounds
        if rounds >= _CLARIFY_RESOLVE_AT:
            situation = "clarify_resolve"
        elif rounds == 2:
            situation = "clarify_example"
        else:
            situation = "clarify_explain"

    # `action` tells the CALLER what to do — this graph never mutates the
    # record itself. There is no "skip" action here any more and there never
    # can be: the model cannot emit the intent, and nothing below synthesises
    # one. A routing question genuinely has no way out except answering it,
    # which is the whole point of Round 1.
    action, action_question_id = "none", None
    if situation == "steering_back":
        action, action_question_id = "reopen", None

    return {
        "matches": matches,
        "current_answered": current_answered,
        "off_topic_current": off_topic_current,
        "intent": intent,
        "scope": scope,
        "probed_question_ids": probed,
        "clarify_rounds": clarify_rounds,
        "situation": situation,
        "action": action,
        "action_question_id": action_question_id,
    }


# ---------------------------------------------------------------------------
# compose — the natural-language transition line
# ---------------------------------------------------------------------------

_SITUATION_GUIDANCE = {
    "progress_more": (
        "They just answered something and it held up. Acknowledge specifically what they said. "
        "If the JUST CAPTURED section shows this ruled a team in or out, say so plainly — that is "
        "the whole point of this interview and is worth naming. Do not recite every undecided "
        "team's name unless it genuinely helps what you're saying."
    ),
    "progress_done": (
        "Everything you were tracking this round now looks captured. If that means routing is "
        "settled, say so warmly and plainly — which governance teams are engaged is about to be "
        "clear. Do not overclaim certainty you were not given; if you are not sure this was the "
        "very last thing, a simple warm acknowledgment is enough."
    ),
    "clarify_explain": (
        "FIRST attempt to help. They did not answer the question on screen — confused by it, "
        "missing the fact, or replying about something else. Do TWO things in two or three "
        "sentences: say the question again IN COMPLETELY DIFFERENT, PLAINER WORDS (here restating "
        "IS the job — the literal text still appears separately, so make yours the human version, "
        "never a copy), and name from COULD STILL DECIDE below which governance teams this exact "
        "question is still deciding, so the ask does not feel arbitrary. Invite their best answer. "
        "Never suggest it can be left blank or come back later — it cannot."
    ),
    "clarify_example": (
        "SECOND attempt, so DO NOT repeat yourself — read your previous turn and go somewhere new. "
        "Give a CONCRETE EXAMPLE of what a good answer looks like here, ideally built from what "
        "THIS submitter has already told you. If the question has fixed options, walk through what "
        "actually distinguishes them in practice. If its help text names a document, system or "
        "colleague who would know, point at that. Still no suggestion that it can be skipped."
    ),
    "clarify_resolve_draft": (
        "THIRD attempt. You have been given a DRAFT ANSWER built from what they already told you, "
        "shown in an editable card right below your reply. In one or two sentences say what you "
        "based it on and that they should correct anything off before sending. Be explicit that "
        "YOU drafted it. Never claim it is confirmed and do not repeat its wording."
    ),
    "clarify_resolve_narrow": (
        "THIRD attempt, and this question decides which governance teams see the request, so you "
        "must NOT put an answer in their mouth. Instead ask ONE simple, concrete, narrowing "
        "question that will settle it — something with an obvious yes/no or a short factual reply, "
        "in everyday language, not governance language. For example, rather than asking again "
        "whether protected data is in scope, ask whether the system ever displays member names, "
        "claim numbers or health records, even just on screen. Ask only that one thing."
    ),
    "steering_back": "They want to change an earlier answer. Ask which one, briefly.",
    "steering_why": (
        "They are asking why this is being asked. Lead with the SPECIFIC, real fact you were given "
        "below — which named governance teams this exact question could still rule in or out, and "
        "how many are still undecided overall — rather than repeating the question's own rationale "
        "text verbatim, since that is already visible on screen right next to the question. If no "
        "specific teams were given for this question, explain plainly that it is a general routing "
        "fact (it shapes how the request is classified) rather than inventing a team or a policy "
        "you were not given."
    ),
    "greeting": (
        "They said hello and nothing else. Say hello back the way a colleague would when they "
        "are already mid-task together — a few words, warm, then straight on. ONE short sentence "
        "at most.\n"
        "Do NOT say 'Got it' or thank them: nothing has been given to you yet.\n"
        "Do NOT ask what they need or offer to help — 'How can I assist you today?' is exactly "
        "wrong here. The question is already on screen directly below your reply; they can see "
        "what to do next, so pointing at it is the only move.\n"
        "Do not restate the question either."
    ),
    "redirect": "They have drifted off the task. One warm line back to it. No lecture.",
    "redirect_budget": (
        "Second drift in a row. Shorter than last time, still warm, but do not offer to keep "
        "talking about it — just note you need to keep moving."
    ),
    "redirect_final": (
        "Third or later drift. Say plainly this is really something for their governance contact, "
        "not you — you only record answers on this request. Do not restate the question; it "
        "follows separately, on its own."
    ),
    "direct": (
        "They asked something else, fairly and directly. Answer briefly if you can ground it in "
        "what you were given below; otherwise say plainly you do not have that and point them to "
        "their governance contact."
    ),
}


def _routing_line(briefs: list[dict], undecided_count: int) -> str:
    names = ", ".join(b.get("teamName") or b.get("teamId") or "a team" for b in briefs)
    if not names:
        return f"({undecided_count} team{'s' if undecided_count != 1 else ''} still undecided overall)"
    return f"could still decide: {names} ({undecided_count} team{'s' if undecided_count != 1 else ''} still undecided overall)"


def _guidance_key(state: IntakeInterviewState) -> str:
    """Which guidance block this turn gets.

    Only `clarify_resolve` is ambiguous: it means "stop rephrasing and resolve
    this", and how depends on whether app.ai.drafting let us build a draft.
    Most Round 1 questions are choice-type and therefore never draft-eligible,
    so the narrowing branch is the common one here — which is exactly right for
    questions that decide who reviews the request.
    """
    situation = state.get("situation") or "clarify_explain"
    if situation == "clarify_resolve":
        return "clarify_resolve_draft" if state.get("draft") else "clarify_resolve_narrow"
    return situation


# Situations where saying the question back to them IS the work, so the usual
# "never restate the next question" rule stands down — in the compose
# instructions and in the reflect check that polices them.
_RESTATEMENT_IS_THE_POINT = frozenset(
    {"clarify_explain", "clarify_example", "clarify_resolve_narrow"}
)


def _build_compose_prompt(state: IntakeInterviewState) -> str:
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    situation = state.get("situation", "clarify_explain")
    current_id = state.get("current_question_id")
    current = bank_by_id.get(current_id) if current_id else None
    routing_ctx = state.get("routing_context") or {}
    by_question = routing_ctx.get("byQuestion") or {}
    undecided_count = int(routing_ctx.get("undecidedCount") or 0)

    captured_lines = []
    for m in state.get("matches") or []:
        q = bank_by_id.get(m["questionId"])
        briefs = by_question.get(m["questionId"], [])
        note = f" ({_routing_line(briefs, undecided_count)})" if briefs else ""
        captured_lines.append(f"- \"{q.text if q else m['questionId']}\" -> {m['value']}{note}")
    captured_block = "\n".join(captured_lines) or "(nothing captured this turn)"

    if current and situation not in ("progress_done", "redirect_final"):
        briefs = by_question.get(current_id, [])
        next_block = (
            f"Question: {current.text}\n"
            f"Type: {current.type}"
            + (f"\nAllowed answers: {', '.join(current.options)}" if current.options else "")
            + (
                "\nNO LIST EXISTS FOR THIS ONE. Its wording says select/which, but no options were "
                "ever published for it — it is a free-text field. Say that plainly: there is no "
                "fixed list, so they should describe it in their own words and the reviewing team "
                "will tidy it up. Do NOT ask them to pick one, and NEVER offer an example value — "
                "with nothing to draw on, any example you name is invented."
                if promises_a_list_it_does_not_have(current.text, current.options)
                else ""
            )
            + (f"\nWhat it is really getting at: {current.help_text}" if current.help_text else "")
            + f"\nRationale (already visible to them on screen): {current.rationale or '(none published)'}\n"
            + f"COULD STILL DECIDE: {_routing_line(briefs, undecided_count)}"
        )
    else:
        next_block = "(none — nothing left, or not relevant to this situation)"

    guidance_key = _guidance_key(state)
    if guidance_key in _RESTATEMENT_IS_THE_POINT:
        next_label = (
            "THE QUESTION THEY ARE STUCK ON (say it back in your OWN plainer words — the literal\n"
            "text below is shown separately underneath your reply, so do not copy it verbatim)"
        )
    else:
        next_label = "NEXT QUESTION (do NOT restate or preview its text — it is asked separately)"

    draft = state.get("draft") or {}
    draft_block = (
        "\n\nDRAFT ANSWER ALREADY PREPARED FOR THEM (shown in an editable card under your reply —\n"
        "do not repeat its wording, just say what you based it on):\n"
        + f"- value: {draft.get('displayValue') or draft.get('value')}\n"
        + f"- built from: {draft.get('rationale') or 'what they have already told you'}"
        if draft
        else ""
    )

    routing_summary = (
        f"{routing_ctx.get('teamsDecided', 0)} of {routing_ctx.get('teamsTotal', 0)} governance "
        f"teams decided so far; {undecided_count} still open."
    )

    history_lines = "\n".join(
        f"{h['role']}: {h['content']}" for h in state.get("history", [])[-_MAX_HISTORY_TURNS:]
    )

    guidance = _SITUATION_GUIDANCE.get(guidance_key, _SITUATION_GUIDANCE["clarify_explain"])
    critique = state.get("critique") or ""
    critique_block = f"\n\nYOUR LAST ATTEMPT HAD A PROBLEM: {critique}\nFix that specifically this time.\n" if critique else ""

    return (
        f"SITUATION: {guidance_key}\n{guidance}{critique_block}"
        + "\n\nJUST CAPTURED THIS TURN:\n"
        + captured_block
        + f"\n\n{next_label}:\n"
        + next_block
        + draft_block
        + "\n\nROUTING STATE, RIGHT NOW:\n"
        + routing_summary
        + "\n\nRECENT CONVERSATION:\n"
        + (history_lines or "(start of conversation)")
        + "\n\nSUBMITTER'S MESSAGE:\n"
        + state["user_message"]
    )


_COMPOSE_SYSTEM_PROMPT = """You are a governance-intake assistant, live in chat with a submitter, working
out which named governance teams need to review this request at all — nothing is routed yet. Write ONE
short, warm, human turn reacting to the situation you are given below — never more than two or three
sentences. Never repeat a question verbatim. Never invent a team name, a count, a policy, a control or a
requirement that was not given to you in this prompt — you are helping decide real routing for a real
request, not advising on governance. If you were told not to restate the next question, do not — it is
asked separately, right after your reply.

Respond with the reply text only. No quotes, no JSON, no preamble, no "Reply:" label."""


_DRAFT_SYSTEM_PROMPT = """You are proposing a DRAFT answer to one governance intake question on behalf
of a submitter who has now been asked several times and still has not answered it. They will see your
draft in an editable box and must press send themselves — you are saving them a blank page, not
deciding for them.

Build it ONLY from what this submitter has already told you, shown below. Never invent a fact, a
system name, a vendor, a date, a volume or a control that is not already in their answers. If what
they have told you does not actually support any answer, say so — a refusal is a correct outcome and
is far better than a confident guess, because these answers decide which governance teams review the
request at all.

Match the question's type exactly — boolean: true or false; select: exactly one of the listed options,
verbatim; multiselect: a JSON array of listed options, verbatim; text: one or two plain sentences in
the submitter's own register.

Respond with STRICT JSON only:
{"canDraft": true|false, "value": <the answer, or null>, "rationale": "one short clause naming what you based it on"}"""


def _build_draft_prompt(state: IntakeInterviewState) -> str:
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current = bank_by_id.get(state.get("current_question_id"))
    confirmed = state.get("answered_summary") or []
    confirmed_lines = "\n".join(f"- {a['text']}: {a['value']}" for a in confirmed[:40]) or "(nothing yet)"
    history_lines = "\n".join(
        f"{h['role']}: {h['content']}" for h in state.get("history", [])[-_MAX_HISTORY_TURNS:]
    )
    return (
        "THE QUESTION:\n"
        + json.dumps(
            {
                "questionId": current.question_id,
                "text": current.text,
                "type": current.type,
                "options": current.options or None,
                "helpText": current.help_text,
                "rationale": current.rationale,
            }
            if current
            else None,
            indent=2,
        )
        + "\n\nEVERYTHING THIS SUBMITTER HAS ALREADY TOLD YOU:\n"
        + confirmed_lines
        + "\n\nRECENT CONVERSATION:\n"
        + (history_lines or "(start of conversation)")
    )


def _node_draft(state: IntakeInterviewState) -> IntakeInterviewState:
    """Propose an answer that survives the same validation a real one does.

    An invalid draft is dropped silently: a card offering an option not on the
    question's own list is worse than no card, and compose falls back to
    narrowing when `draft` is absent, which is a perfectly good turn.
    """
    # "writing" and not a stage of its own: this node is composing a proposed
    # ANSWER for the submitter to edit, which is writing by any description a
    # submitter would recognise, and inventing a fourth word for it would say
    # more about the graph's shape than about what they are waiting on.
    _report("writing")
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current_id = state.get("current_question_id")
    current = bank_by_id.get(current_id)
    if current is None:
        return {}

    try:
        raw = chat_completion(
            _DRAFT_SYSTEM_PROMPT, _build_draft_prompt(state), json_mode=True, temperature=0.2, max_tokens=400
        )
        parsed = json.loads(raw)
    except Exception:
        return {}

    if not parsed.get("canDraft") or parsed.get("value") is None:
        return {}

    validated = validate_matches(
        [{"questionId": current_id, "value": parsed.get("value"), "confidence": 0.5, "evidence": "ai draft"}],
        bank_by_id,
    )
    if not validated:
        return {}

    value = validated[0]["value"]
    display = ", ".join(str(v) for v in value) if isinstance(value, list) else str(value)
    return {
        "draft": {
            "questionId": current_id,
            "value": value,
            "displayValue": display,
            "rationale": str(parsed.get("rationale") or "").strip(),
        }
    }


def _route_after_decide(state: IntakeInterviewState) -> str:
    """Only the top rung pays for an extra model call, and only for questions
    app.ai.drafting permits guessing at. In Round 1 that is the free-text
    minority — every boolean/select routing question narrows instead, because
    a drafted routing answer is a drafted decision about who reviews this."""
    if state.get("situation") != "clarify_resolve":
        return "compose"
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current = bank_by_id.get(state.get("current_question_id"))
    if current is None or not is_draft_eligible(current, is_routing=True):
        return "compose"
    return "draft"


def _node_compose(state: IntakeInterviewState) -> IntakeInterviewState:
    # Reported here rather than once per turn, so the recompose loop re-enters
    # this node and honestly says "writing" a second time — it IS writing
    # again, and a submitter watching a retry should see that rather than a
    # stage frozen on the attempt that was thrown away.
    _report("writing")
    try:
        text = chat_completion(
            _COMPOSE_SYSTEM_PROMPT,
            _build_compose_prompt(state),
            json_mode=False,
            temperature=0.5,
            max_tokens=220,
        )
    except Exception:
        text = ""
    return {"draft_reply": text.strip().strip('"')}


# ---------------------------------------------------------------------------
# reflect — a real, bounded self-correction loop
# ---------------------------------------------------------------------------

_REFLECT_SYSTEM_PROMPT = """You are checking ONE draft chat reply from a governance-intake assistant
before it is shown to a submitter. You will be given the reply, the real facts it was allowed to
reference (team names it could name, a live undecided-team count), the literal text of the question
that will be shown separately right after this reply (if any), and the assistant's own previous turn
in the conversation.

Flag the reply if it does ANY of:
- states a team name, count, policy or control that is NOT among the facts it was given
- restates, previews or closely paraphrases the next-question text (that text is shown
  separately — the reply must not pre-empt it), UNLESS the MODE line below says rephrasing is
  the point, in which case saying it back in plainer words is exactly right and only a
  near-VERBATIM copy of the question should be flagged
- is empty, or is a near-duplicate of the assistant's previous turn — this matters most when the
  assistant is on its second or third attempt to explain the same thing: if it has not genuinely
  moved to a new angle, example or wording, flag it
- runs noticeably longer than a short chat turn (more than about three sentences)

Respond with STRICT JSON only: {"ok": true|false, "issue": "one short sentence, empty if ok"}"""


def _build_reflect_prompt(state: IntakeInterviewState) -> str:
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current_id = state.get("current_question_id")
    current = bank_by_id.get(current_id) if current_id else None
    routing_ctx = state.get("routing_context") or {}
    briefs = (routing_ctx.get("byQuestion") or {}).get(current_id, [])
    undecided_count = int(routing_ctx.get("undecidedCount") or 0)
    allowed_facts = _routing_line(briefs, undecided_count)
    prev_ai = next(
        (h["content"] for h in reversed(state.get("history") or []) if h.get("role") == "ai"), ""
    )
    guidance_key = _guidance_key(state)
    if guidance_key in _RESTATEMENT_IS_THE_POINT:
        mode = (
            "MODE: the assistant is trying to UNSTICK someone on this question, so rephrasing it "
            "in plainer words is required, not a fault. Flag it only if it copies the question "
            "near-verbatim instead of translating it."
        )
    else:
        mode = "MODE: normal — the question is asked separately, so the reply must not preview it."
    return (
        "DRAFT REPLY:\n"
        + (state.get("draft_reply") or "")
        + "\n\n"
        + mode
        + "\n\nFACTS IT WAS ALLOWED TO USE:\n"
        + (allowed_facts or "(none given)")
        + "\n\nTHE QUESTION'S LITERAL TEXT:\n"
        + (current.text if current else "(none)")
        + "\n\nASSISTANT'S PREVIOUS TURN (must not be near-duplicated):\n"
        + (prev_ai or "(start of conversation)")
    )


def _node_reflect(state: IntakeInterviewState) -> IntakeInterviewState:
    _report("reviewing")
    draft = (state.get("draft_reply") or "").strip()
    prev_ai = next(
        (h["content"] for h in reversed(state.get("history") or []) if h.get("role") == "ai"), ""
    )
    if not draft:
        return {}  # no `reply` set — routes to recompose, then the hard fallback in finalize
    if draft.lower() == prev_ai.strip().lower():
        return {"critique": "that is word-for-word what you just said — say it differently or move on"}

    try:
        raw = chat_completion(
            _REFLECT_SYSTEM_PROMPT, _build_reflect_prompt(state), json_mode=True, temperature=0.0, max_tokens=120
        )
        parsed = json.loads(raw)
        ok = bool(parsed.get("ok", True))
        issue = str(parsed.get("issue") or "").strip()
    except Exception:
        # A broken reflect pass must never block a perfectly good reply — the
        # whole point of this step is a safety net, not a second point of
        # failure.
        ok, issue = True, ""

    if ok:
        return {"reply": draft, "critique": ""}
    return {"critique": issue or "reads as off — try again, plainer and shorter"}


def _route_after_reflect(state: IntakeInterviewState) -> str:
    if state.get("reply"):
        return "finalize"
    if state.get("recompose_attempted"):
        return "finalize_with_draft"
    return "recompose"


def _node_mark_recompose(state: IntakeInterviewState) -> IntakeInterviewState:
    return {"recompose_attempted": True}


def _node_finalize(state: IntakeInterviewState) -> IntakeInterviewState:
    # See team_interview_graph.py's own _node_finalize for why the
    # `draft_reply` fallback has to come before the hard floor: the
    # bounded-retry-exhausted route leaves `reply` unset even when the second
    # compose attempt produced something perfectly sendable.
    reply = state.get("reply") or state.get("draft_reply") or ""
    if not reply:
        bank_by_id = {q.question_id: q for q in state["pending_bank"]}
        current = bank_by_id.get(state.get("current_question_id"))
        situation = state.get("situation")
        if situation in ("progress_more", "progress_done"):
            reply = "Got that."
        elif current:
            reply = current.text
        else:
            reply = "Let's keep going."
    return {"reply": reply}


def build_intake_interview_graph():
    graph = StateGraph(IntakeInterviewState)
    graph.add_node("understand", _node_understand)
    graph.add_node("decide", _node_decide)
    graph.add_node("draft", _node_draft)
    graph.add_node("compose", _node_compose)
    graph.add_node("reflect", _node_reflect)
    graph.add_node("mark_recompose", _node_mark_recompose)
    graph.add_node("finalize", _node_finalize)

    graph.set_entry_point("understand")
    graph.add_edge("understand", "decide")
    # The draft hop is conditional and rare — top rung of the ladder only, and
    # only for questions we are permitted to guess at. Every other turn goes
    # straight to compose and pays nothing for the feature existing.
    graph.add_conditional_edges(
        "decide", _route_after_decide, {"draft": "draft", "compose": "compose"}
    )
    graph.add_edge("draft", "compose")
    graph.add_edge("compose", "reflect")
    graph.add_conditional_edges(
        "reflect",
        _route_after_reflect,
        {
            "finalize": "finalize",
            "finalize_with_draft": "finalize",
            "recompose": "mark_recompose",
        },
    )
    graph.add_edge("mark_recompose", "compose")
    graph.add_edge("finalize", END)
    return graph.compile()


_compiled_intake_graph = None


def run_intake_interview_turn(
    user_message: str,
    history: list[dict[str, str]],
    pending_bank: list[BankQuestion],
    current_question_id: Optional[str],
    routing_context: dict[str, Any],
    probed_question_ids: Optional[list[str]] = None,
    digressions: int = 0,
    answered_summary: Optional[list[dict[str, Any]]] = None,
    clarify_rounds: Optional[dict[str, int]] = None,
    on_stage: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Synchronous entry point for one Round 1 chat turn. Same return shape
    as the two sibling graphs, so ModelProvider can hand any of the three
    straight back to the caller without it knowing which one ran.

    `on_stage`, if given, is called with "reading" | "checking" | "writing" |
    "reviewing" at the moment the corresponding node starts, so a caller can
    tell a waiting submitter what is actually running. It is a plain callable
    on purpose: this module stays decoupled from the app (it imports only
    question_bank, ai.llm and ai.matching) and must not learn what a session
    or a progress store is to report on itself. Omitted means silence, which
    is what every existing caller and the whole test suite get."""
    global _compiled_intake_graph
    if _compiled_intake_graph is None:
        _compiled_intake_graph = build_intake_interview_graph()
    # Scoped to THIS turn only: set on entry, reset on exit, so a hook can
    # never leak into another submitter's turn on a reused threadpool thread.
    token = _ON_STAGE.set(on_stage)
    try:
        result: IntakeInterviewState = _compiled_intake_graph.invoke(
            {
                "user_message": user_message,
                "history": history,
                "pending_bank": pending_bank,
                "current_question_id": current_question_id,
                "probed_question_ids": probed_question_ids or [],
                "digressions": digressions,
                "answered_summary": answered_summary or [],
                "routing_context": routing_context or {},
                "clarify_rounds": dict(clarify_rounds or {}),
                "recompose_attempted": False,
                "critique": "",
            }
        )
    finally:
        _ON_STAGE.reset(token)
    return {
        "matches": result.get("matches", []),
        "currentAnswered": result.get("current_answered", False),
        "reply": result.get("reply", ""),
        "scope": result.get("scope", "on_task"),
        "intent": result.get("intent", "other"),
        "probedQuestionIds": result.get("probed_question_ids", probed_question_ids or []),
        "clarifyRounds": result.get("clarify_rounds", dict(clarify_rounds or {})),
        "situation": result.get("situation", ""),
        "draft": result.get("draft") or None,
        "action": result.get("action", "none"),
        "actionQuestionId": result.get("action_question_id"),
    }
