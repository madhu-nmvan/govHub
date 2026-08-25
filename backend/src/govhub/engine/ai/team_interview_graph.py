"""The Round 2 conversational agent — governance TEAM questions, spoken like
someone who actually knows which teams are in the room and why.

This is a SEPARATE graph from app/ai/interview_graph.py (Round 1 intake),
deliberately. Intake decides ROUTING — which teams get engaged at all — and
nothing about that phase changes here. Once routing is settled, every
question left belongs to specific, named, real teams, and the agent that
asks it should sound like it knows that: which team is waiting, what kind of
engagement they have, how many business days their clock runs, how many more
questions they still need, and whether the thing just answered closed out a
team entirely. None of that reached the model before — `BankQuestion` (the
shape interview_graph.py sends) is deliberately id/text/type/options only,
with no team on it at all, so the old agent could not say "that's Compliance
done" even though the app knew it. `team_context` (built by
app.graph.submission_graph._team_context, from data the routing engine
already computed) is what closes that gap. Nothing in it is invented.

Graph shape — four real stages, not one call trying to do everything:

    understand ──> decide ──> compose ──> reflect ──┬─(ok)──> finalize
                                  ▲                  │
                                  └──(needs fixing)───┘  (bounded to ONE loop)

- UNDERSTAND is a single strict-JSON extraction call: scope, intent, and
  every question in the live bank this message gives real evidence for.
  Nothing about phrasing — that is not this step's job, and asking one model
  call to both extract facts precisely AND sound like a person tends to do
  both worse than splitting them does.

- DECIDE is pure Python. Never trust a model's claim about what it captured:
  every match is re-validated against the question's real type/options
  (app.ai.matching, shared with document extraction), and whether the
  CURRENT question counts as answered is computed here, not asserted by the
  model. The one-probe-per-question rule is the same discipline
  interview_graph.py uses, applied independently — this module does not
  import from that one, so intake's behavior cannot be affected by anything
  that happens here.

- COMPOSE is a second, separate model call: given the SITUATION decide just
  worked out, the real team facts for whatever comes next, and a compact
  snapshot of every engaged team's remaining count, write ONE natural
  transition line. It is explicitly forbidden from restating the next
  question — the caller (TeamChat.tsx) always renders the literal question
  text right after this reply, deterministically, so a reply that previewed
  it would say the same thing twice in one turn.

- REFLECT is a real agentic loop, not a fixed pipeline: a small, fast pass
  checks the composed reply for the three ways a chat reply actually goes
  wrong (invents a team fact it was not given, restates the question anyway,
  or is a near-duplicate of what was just said) and can send ONE turn back
  to COMPOSE with the specific problem named. Bounded to a single retry —
  see interview_graph.py's own "ONE PROBE PER QUESTION, EVER" for why an
  agent that corrects itself forever is not more careful, it is stuck.

Degrades the same way everywhere else in this app does: any node's model
call failing falls back to a plain, honest, deterministic line rather than
crashing the turn, and the whole graph is wrapped again at the
AIProvider.team_interview_turn call site for the same reason.
"""
from __future__ import annotations

import contextvars
import json
from typing import Any, Callable, Optional, TypedDict

from langgraph.graph import StateGraph, END

from govhub.engine.question_bank import BankQuestion
from govhub.engine.ai.drafting import is_draft_eligible
from govhub.engine.ai.llm import chat_completion
from govhub.engine.ai.matching import question_bank_json, validate_matches
from govhub.engine.coverage import judge_coverage, outstanding_requirements, shape_verdict, should_keep_asking

_MAX_HISTORY_TURNS = 10

# Same numeric budget as interview_graph.py, same reasoning — defined again
# rather than imported so this module has no dependency on that one at all.
_DIGRESSION_BUDGET = 2

_STEERING_INTENTS = {"confused", "back", "why", "dont_know", "same_as_before"}

# How many times the assistant will genuinely try to help before it accepts a
# weak answer at face value. The old rule was ONE probe, which is what made
# "i didn't get" get a polite paragraph and then silently advance. Two real
# attempts to explain, then the submitter's own words are taken as-is with
# their low score attached — because a third re-ask is a loop, and the loop is
# the thing a submitter cannot leave. The skip chip is the deliberate exit and
# is available from the first turn.
_CLARIFY_BEFORE_ACCEPT = 2

# The rung of the ladder where the assistant stops rephrasing and starts
# proposing — either a draft answer, or (for anything app.ai.drafting refuses
# to guess at) one narrowing question.
_CLARIFY_RESOLVE_AT = 3


class TeamInterviewState(TypedDict, total=False):
    user_message: str
    history: list[dict[str, str]]
    pending_bank: list[BankQuestion]
    current_question_id: Optional[str]
    probed_question_ids: list[str]
    digressions: int
    answered_summary: list[dict[str, Any]]
    # {questionId: how many times we have tried to explain THIS question}.
    # Deliberately separate from `digressions`: being confused about the
    # question is engagement, drifting off it is not, and one must never spend
    # the other's budget.
    clarify_rounds: dict[str, int]
    # {"byQuestion": {questionId: [teamBrief, ...]}, "teams": [teamBrief, ...]}
    # teamBrief = {teamId, teamName, engagement, slaHours, riskTier, remaining}
    team_context: dict[str, Any]

    # The current question's declared parts (app/ai/decompose.py,
    # `qb.requirements_for`) — [] for the ~465 questions never decomposed,
    # in which case nothing below this changes and the graph behaves exactly
    # as it always has. `current_answer` is whatever is already on record for
    # it (e.g. a partial doc-extraction result) — {}/None when nothing is.
    current_requirements: list[Any]
    current_answer: Optional[dict[str, Any]]
    # {questionId: {requirementId: [raw attempt, ...]}} — the real attempt
    # history `should_keep_asking` (app/coverage.py) reasons over, scoped
    # per question so returning to one later starts its own persistence
    # judgment fresh. See app/graph/state.py's `attempt_history` field doc
    # for why this lives here and not on the Answer/coverage record.
    attempt_history: dict[str, dict[str, list[str]]]
    # {requirementId: grounded reason} from judge_coverage's own reasoning —
    # populated whenever a genuine on-topic answer attempt was judged this
    # turn, even if it satisfied nothing new. Lets compose acknowledge
    # SPECIFICALLY what was said ("you mentioned redaction but not whether
    # it covers unstructured stores too") instead of the generic clarify
    # ladder's "you didn't answer" framing, which reads as ignoring them.
    attempt_notes: dict[str, str]

    raw_understand_json: str
    matches: list[dict[str, Any]]
    current_answered: bool
    off_topic_current: bool
    intent: str
    scope: str

    situation: str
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

_UNDERSTAND_SYSTEM_PROMPT = """You are reading ONE chat message from a submitter mid-way through a
governance intake. Routing is already settled; every question you are shown belongs to a real,
named governance team that is waiting on it. You will be given the question currently on
screen, the FULL list of every question still outstanding across every engaged team (id/text/
type/allowed values), what this submitter has already confirmed, a little recent conversation,
and their newest message.

Extract, precisely — do not phrase anything, that is a separate step:

1. scope: "on_task" (engages a pending question, or asks about one directly), "adjacent" (about
   the review PROCESS — who's looking at this, how long, why a team is involved), or "off_topic"
   (anything else).
2. intent, exactly one of:
   - "answer": gives real information about any pending question.
   - "confused": does not understand the question. "what do you mean", "i didn't get", "huh?",
     "can you rephrase", "which one is that" — or an attempt that shows they read it to mean
     something other than what it asks.
   - "dont_know": understands the question perfectly well but does not have the fact.
   - "back": wants to change an earlier answer.
   - "why": asking why something is being asked.
   - "same_as_before": says it matches something already answered.
   - "other": none of the above.
   There is deliberately NO "skip" intent and you must never invent one. Skipping is a button in
   the interface, not something you decide. If they ask to pass, move on, or literally type "skip",
   classify by WHY they said it: "confused" if they did not understand it, "dont_know" if they
   understood it but lack the fact, "other" if neither fits.
3. matches: EVERY pending question (not just the current one) this message gives real, specific,
   unambiguous evidence for. Never guess, never infer from silence, never pad. Each value valid
   for that question's type — boolean: true/false; select: exactly one listed option, verbatim;
   multiselect: a JSON array of listed options, verbatim; text/number/date: a plain value taken
   from the message. For "same_as_before", resolve against what is already confirmed and emit the
   real value — never the literal words "same as before".

Respond with STRICT JSON only, no prose outside it, exactly this shape:
{"scope": "on_task"|"adjacent"|"off_topic", "intent": "answer"|"confused"|"dont_know"|"back"|"why"|"same_as_before"|"other", "matches": [{"questionId": "...", "value": <...>, "confidence": 0.0, "evidence": "..."}]}
"""


def _build_understand_prompt(state: TeamInterviewState) -> str:
    bank = state["pending_bank"]
    current = next((q for q in bank if q.question_id == state.get("current_question_id")), None)
    history_lines = "\n".join(
        f"{h['role']}: {h['content']}" for h in state.get("history", [])[-_MAX_HISTORY_TURNS:]
    )
    confirmed = state.get("answered_summary") or []
    confirmed_lines = (
        "\n".join(f"- {a['text']}: {a['value']}" for a in confirmed[:40]) or "(nothing yet)"
    )
    # STATIC-FIRST, VOLATILE-LAST. The ordering is a latency decision, not a
    # stylistic one, and the content is byte-identical either way.
    #
    # The pending-question bank is ~8,000 of this prompt's ~10,800 characters
    # and is the same text on every turn until a question is actually answered.
    # Providers cache a prompt's longest unchanged PREFIX, so with the bank in
    # the middle — after the current question and the confirmed list, both of
    # which move every turn — almost nothing was cacheable. Leading with it
    # makes the bulk of the prompt a stable prefix, which matters most in
    # exactly the case that feels slowest: several clarify turns in a row on
    # one question, where the bank does not change at all.
    #
    # Putting the submitter's message last is also the better prompt: the thing
    # being reasoned about sits closest to the instruction to reason about it.
    return (
        "ALL PENDING TEAM QUESTIONS:\n"
        + json.dumps(question_bank_json(bank), indent=2)
        + "\n\nCURRENT QUESTION: "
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
        + "\n\nALREADY CONFIRMED:\n"
        + confirmed_lines
        + "\n\nRECENT CONVERSATION:\n"
        + (history_lines or "(start of conversation)")
        + "\n\nSUBMITTER'S NEW MESSAGE:\n"
        + state["user_message"]
    )


def _node_understand(state: TeamInterviewState) -> TeamInterviewState:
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


def _node_decide(state: TeamInterviewState) -> TeamInterviewState:
    _report("checking")
    bank = state["pending_bank"]
    bank_by_id = {q.question_id: q for q in bank}
    try:
        parsed = json.loads(state.get("raw_understand_json") or "{}")
    except json.JSONDecodeError:
        parsed = {}

    current_id = state.get("current_question_id")
    current_requirements = state.get("current_requirements") or []

    raw_matches = parsed.get("matches", []) if isinstance(parsed.get("matches"), list) else []
    if current_requirements:
        # A decomposed question's fate is decided by coverage, never by this
        # raw match — the coverage merge below strips and rebuilds it
        # unconditionally regardless of what `understand` proposed. Dropping
        # it here, BEFORE `validate_matches`, means that rebuild is not the
        # only thing discarding it: `judge_batch` (one more model call,
        # inside `validate_matches`, for every text/date match with no score
        # yet) never scores it in the first place. On a turn where this was
        # the only thing needing judgment, that is a whole call removed, not
        # just wasted work thrown away after the fact.
        raw_matches = [m for m in raw_matches if not (isinstance(m, dict) and m.get("questionId") == current_id)]
    matches = validate_matches(raw_matches, bank_by_id)
    intent = parsed.get("intent")
    if intent not in ({"answer", "other"} | _STEERING_INTENTS):
        intent = "other"
    scope = parsed.get("scope") if parsed.get("scope") in ("on_task", "adjacent", "off_topic") else "on_task"

    # Computed BEFORE the coverage merge below, because the merge needs to
    # know how many times this question has already been pushed back on —
    # see `forced_accept` there for why.
    clarify_rounds = dict(state.get("clarify_rounds") or {})
    prior_rounds = int(clarify_rounds.get(current_id, 0)) if current_id else 0

    # --- coverage-aware merge for a decomposed current question -----------
    # A question with declared parts (app/ai/decompose.py) is never let a
    # raw top-level match decide it is "answered" — that binary check is
    # exactly what banked "Rachel Torres, Operations Manager" as a complete
    # answer to an EMAIL field (see app/coverage.py's module docstring).
    # Coverage is the only thing allowed to close it out.
    covered_this_turn = False
    # Populated whenever judge_coverage actually ran, regardless of whether
    # anything ended up met — this is the grounded, per-part "here is
    # specifically what's still missing, in reference to what you just said"
    # reasoning (see app/coverage.py's judge system prompt). Kept separate
    # from persisted coverage: a genuine attempt that satisfies nothing yet
    # still deserves an acknowledging, specific reply, but does not deserve
    # to be recorded as an answer of record with nothing in it.
    attempt_notes: dict[str, str] = {}
    # Set when the ladder ran out and the answer was taken at face value
    # despite unmet parts — see the `elif` below. Distinct from
    # `covered_this_turn` because it must NOT hold the question open.
    forced_accept = False
    # Set only when this question's attempt log actually gets recomputed
    # this turn (see `attempts` below) — `None` means "leave whatever is
    # already in state.attempt_history for this question alone".
    attempt_history_update: Optional[dict[str, list[str]]] = None
    if current_id and current_requirements:
        matches = [m for m in matches if m["questionId"] != current_id]
        # THE COVERAGE JUDGE IS THE ARBITER, NOT THE CLASSIFIER.
        #
        # This used to be gated on `intent == "answer" and scope ==
        # "on_task"`, and that gate silently threw real answers away. The
        # `understand` call above is one prompt doing four jobs at once
        # (scope, intent, and matches across a fifty-question bank), and on a
        # terse reply — "redacting it", three words, no sentence — it
        # regularly guesses `off_topic`. When it did, the submitter's answer
        # was dropped before `judge_coverage` ever saw it, and the turn
        # replied "let's refocus on what's needed" TO A CORRECT ANSWER.
        #
        # The gate was then narrowed to "anything but a STEERING intent", on
        # the theory that "I don't understand" / "go back" / "why are you
        # asking" are unmistakable and never actual answer attempts. That
        # theory was wrong: a genuine but WRONG attempt — "donald trump" for
        # an email address — gets read by the same classifier as `confused`
        # just as often as a real "huh?" does, because the classifier is
        # judging whether the reply looks like a coherent answer, not
        # whether the submitter is actually asking for help. When it guessed
        # `confused`, this whole block was skipped: no judge_coverage call,
        # no attempt recorded, no should_keep_asking — the one thing this
        # graph exists to do, on the exact turn it most needed to happen.
        #
        # So the classifier no longer gates this at all. `judge_coverage` is
        # cheap to run on a non-answer — its own prompt is strict about
        # substance, so "what do you mean?" or "go back" correctly comes back
        # with nothing met and nothing recorded, and the turn falls through
        # to the same steering/clarify situations as before. Intent is still
        # used below, but only to pick a SITUATION once coverage has had its
        # say, never to decide whether coverage gets a look at all.
        if state["user_message"].strip():
            current_answer_in = state.get("current_answer") or {}
            prior_coverage = current_answer_in.get("coverage") or {}
            outstanding = outstanding_requirements(current_requirements, set(), own_coverage=prior_coverage)
            if outstanding:
                current_bq = bank_by_id.get(current_id)
                judged = judge_coverage(
                    current_bq.text if current_bq else "",
                    outstanding,
                    state["user_message"],
                    chat_completion=chat_completion,
                )
                attempt_notes = dict(judged.notes)
                prior_met = set(prior_coverage.get("met") or [])
                # {requirementId: [prior attempt, prior attempt, ...]} — the
                # real history `should_keep_asking` reasons over, threaded in
                # via `state["attempt_history"]` (see that field's own doc)
                # rather than living on the coverage record itself. Only
                # parts that are STILL outstanding after this turn ever
                # accumulate one; a part that gets satisfied has its history
                # dropped, since nothing will ever ask about it again.
                prior_attempts: dict[str, list[str]] = {
                    k: list(v) for k, v in ((state.get("attempt_history") or {}).get(current_id) or {}).items()
                }
                merged_met = prior_met | set(judged.met)
                covered_this_turn = bool(judged.met)
                unmet_ids = [r.id for r in current_requirements if r.id not in merged_met]

                # Whichever ids are STILL unmet after this turn's judging —
                # not "the whole question" — go through should_keep_asking,
                # one AI call per id, because "should we keep pursuing an
                # email" and "should we keep pursuing a technical
                # description" are different questions that can have
                # different honest answers. A part just freshly satisfied is
                # never in this set; a part that has never been tried once
                # is (should_keep_asking's own single-attempt floor handles
                # that — it always says keep asking on one data point,
                # without spending a call to say so).
                attempts: dict[str, list[str]] = {rid: list(v) for rid, v in prior_attempts.items() if rid in unmet_ids}
                for rid in unmet_ids:
                    attempts.setdefault(rid, []).append(state["user_message"].strip())
                attempt_history_update = attempts

                req_by_id = {r.id: r for r in current_requirements}
                given_up_ids = {
                    rid
                    for rid in unmet_ids
                    if rid in req_by_id
                    and not should_keep_asking(req_by_id[rid].label, attempts[rid], chat_completion=chat_completion)
                }
                if given_up_ids:
                    forced_accept = True

                notes = dict(prior_coverage.get("notes") or {})
                notes.update({rid: "answered in chat" for rid in judged.met})
                # The still-outstanding parts keep judge_coverage's own
                # grounded reasoning ("you mentioned redaction but not
                # whether it covers unstructured stores too"), not a bare
                # restatement of the requirement's label — that reasoning is
                # what lets the follow-up reference what was actually said
                # instead of reading as a repeat of the question.
                notes.update({rid: reason for rid, reason in judged.notes.items() if rid in unmet_ids})
                for rid in given_up_ids:
                    # AI decided further asking is unproductive — but a
                    # shape requirement (email/date/number/boolean) is a
                    # FACT, not a judgment call (see app/coverage.py), so
                    # giving up on one must never write the wrong-shaped
                    # text into the record as if it were a real answer:
                    # "donald trump" is not an email whether the AI decides
                    # to keep asking about it or not. The gap stays visible
                    # in `unmet`/`givenUp` and the note names exactly what
                    # was offered instead, for whoever follows up directly.
                    req = req_by_id.get(rid)
                    label = req.label if req else rid
                    notes[rid] = f'They offered "{attempts[rid][-1]}", which does not answer {label} — needs direct follow-up.'

                # The raw sentence, appended to whatever was already on
                # record — but ONLY once it is actually going into the
                # record as met or accepted-with-gaps. While still just
                # tracking another failed attempt (nothing met, nothing
                # given up on yet), the visible VALUE stays exactly what was
                # already validly established — every raw attempt is still
                # tracked, in `coverage.attempts`, not smeared into the
                # answer as a growing string of rejected guesses. And never
                # appended when what was just given up on demonstrably
                # fails a hard shape check (see above) — honestly
                # incomplete beats plausibly wrong.
                prior_value = str(current_answer_in.get("value") or "").strip()
                message_is_shape_reject = any(
                    rid in given_up_ids and req_by_id[rid].shape
                    and shape_verdict(state["user_message"], req_by_id[rid].shape) is False
                    for rid in given_up_ids
                )
                if covered_this_turn or (given_up_ids and not message_is_shape_reject):
                    merged_value = "; ".join(v for v in (prior_value, state["user_message"].strip()) if v)
                else:
                    merged_value = prior_value

                # ALWAYS persist once judge_coverage has run — even a turn
                # that neither met nor gave up anything. This is the fix for
                # a real bug: gating this on "something changed" meant a
                # repeated wrong answer ("donald trump" for an email, three
                # times) never got recorded anywhere, so `attempts` reset to
                # one entry every single turn and `should_keep_asking` could
                # never see the pattern it exists to recognize — the
                # question asked forever no matter how many times the exact
                # same answer came back. `value` only changes when there is
                # something real to show (above); a still-empty `value` is
                # skipped entirely so an unanswered field never grows a
                # misleading relevance badge next to a blank box.
                if merged_value or given_up_ids or merged_met:
                    matches.append({
                        "questionId": current_id,
                        "value": merged_value,
                        "onTopic": True,
                        # A live chat turn skips the separate adversarial
                        # verify pass document extraction gets (that is a
                        # background sweep with a very different latency
                        # budget) — one point lower than doc_extract's
                        # ceiling to reflect one fewer check, still well
                        # above the old flat 0.9 every extraction used to
                        # get regardless of whether it was right. A part
                        # given up on scores lower still — it is genuinely
                        # incomplete, not just unverified.
                        "relevanceScore": 0.4 if given_up_ids else (0.85 if not unmet_ids else 0.5),
                        "coverage": {
                            "met": [r.id for r in current_requirements if r.id in merged_met],
                            "unmet": unmet_ids,
                            "notes": notes,
                            # ids AI has decided to stop pursuing — `unmet`
                            # keeps them for the reviewer, but `needs_more`
                            # (app/graph/state.py) treats a fully-covered-or-
                            # given-up question as settled so the graph
                            # actually stops asking about them.
                            "givenUp": sorted(given_up_ids | set(prior_coverage.get("givenUp") or [])),
                        },
                    })

    current_match = next((m for m in matches if m["questionId"] == current_id), None) if current_id else None

    # Ground truth, computed here — never the model's claim about itself.
    #
    # An answer that does not actually address the question is not recorded on
    # the first two passes; it climbs the ladder instead. On the third it IS
    # recorded, exactly as it was written, with its own low relevance score
    # attached — that score is what tells a reviewer to look closely, and it is
    # a far more honest outcome than an assistant that keeps asking until the
    # submitter gives up and closes the tab.
    off_topic_current = bool(current_match) and current_match.get("onTopic") is False
    still_partial = False
    if off_topic_current and prior_rounds < _CLARIFY_BEFORE_ACCEPT:
        matches = [m for m in matches if m["questionId"] != current_id]
        current_answered = False
    else:
        # A decomposed question that still has something ACTIVELY OPEN after
        # this merge stays "current" — captured (coverage travels with it,
        # so nothing the submitter just said is lost) but not advanced past,
        # so the ladder keeps engaging on it, specifically about what is
        # left, instead of moving on as though it were done.
        #
        # "Actively open" is unmet MINUS given-up — a part AI has decided to
        # stop pursuing (see `should_keep_asking`, app/coverage.py) must not
        # keep holding the question current, or the give-up would record an
        # answer and then immediately re-ask the very thing it just gave up
        # on. `unmet` itself stays honest for the reviewer either way.
        current_coverage = (current_match or {}).get("coverage", {})
        actively_open = set(current_coverage.get("unmet") or []) - set(current_coverage.get("givenUp") or [])
        still_partial = current_match is not None and bool(actively_open)
        current_answered = current_match is not None and not still_partial
        off_topic_current = False

    probed = list(state.get("probed_question_ids") or [])
    if off_topic_current and current_id and current_id not in probed:
        probed.append(current_id)

    spent = int(state.get("digressions") or 0)
    captured_ids = {m["questionId"] for m in matches}

    # `needs_clarify` is the catch-all for "this turn did not answer the
    # question on screen and is not steering elsewhere". Confusion, a missing
    # fact, an unusable attempt and a bare "skip" all land here — the ladder
    # differentiates them by ROUND, not by intent, which is what makes it
    # impossible to talk your way past a question without answering it.
    needs_clarify = False
    situation = "direct"

    if current_answered:
        remaining_after = [q for q in bank if q.question_id not in captured_ids]
        situation = "progress_done" if not remaining_after else "progress_more"
        # Answered — the ladder for this question is spent and must not be
        # inherited by whatever gets asked next.
        clarify_rounds.pop(current_id, None)
    elif still_partial:
        # Real engagement, genuinely captured (see the coverage merge
        # above) — just not everything the question needs yet. This is
        # deliberately its own situation, not `needs_clarify`: the
        # submitter DID answer, and telling them they didn't would be
        # false and would ignore what they just said. The ladder resets
        # for the same reason `current_answered` resets it — they are not
        # stuck, they are partway through.
        situation = "progress_partial"
        clarify_rounds.pop(current_id, None)
    elif intent == "back":
        situation = "steering_back"
    elif intent in ("why", "same_as_before"):
        situation = "steering_why"
    elif scope == "off_topic" and intent not in ("confused", "dont_know") and not off_topic_current:
        # Genuine drift — someone talking about something else entirely. This
        # keeps its own gentler, separate exit: "no way past a question except
        # by answering or skipping it" is about ENGAGING with the question,
        # never about chat that was never trying to.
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

    # There is no "skip" action any more — the model cannot produce one, and
    # nothing here synthesises one. A skip reaches the graph as a deterministic
    # quick action in app.graph.submission_graph that never calls this module
    # at all, which is the only way a skip can be guaranteed to mean what the
    # submitter pressed rather than what a model inferred.
    action, action_question_id = "none", None
    if situation == "steering_back":
        action, action_question_id = "reopen", None

    attempt_history = dict(state.get("attempt_history") or {})
    if attempt_history_update is not None:
        attempt_history[current_id] = attempt_history_update

    return {
        "matches": matches,
        "current_answered": current_answered,
        "off_topic_current": off_topic_current,
        "intent": intent,
        "scope": scope,
        "probed_question_ids": probed,
        "clarify_rounds": clarify_rounds,
        "attempt_history": attempt_history,
        "attempt_notes": attempt_notes,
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
        "If the JUST CAPTURED section shows this closed out every question a team had, say so — "
        "a team finishing is worth naming plainly. If NEXT QUESTION belongs to a different team "
        "than what was just answered, a brief natural mention that you're moving to them is fine. "
        "Do not recite every team's SLA or engagement type unless it genuinely helps what you're "
        "saying."
    ),
    "progress_done": (
        "They just answered the LAST outstanding question across every engaged team. Say so "
        "warmly and plainly. Nothing else is coming after this."
    ),
    "progress_partial": (
        "They answered part of it. Say back what you got, then ask for the one thing still "
        "missing — nothing else."
    ),
    "clarify_explain": (
        "They have not given you the fact yet. If a \"DOES NOT YET FULLY ANSWER\" note is below, "
        "they DID say something real — name what you got and what is still open. Otherwise ask "
        "the question again in plainer words than it is written. Keep it short."
    ),
    "clarify_example": (
        "Second try — do not repeat your last message. Show what a good answer looks like in one "
        "short example, and mention once, by name, that the 'Skip this one' chip above the "
        "message box will park it if they'd rather come back."
    ),
    "clarify_resolve_draft": (
        "THIRD attempt. You have been given a DRAFT ANSWER built from what they already told "
        "you, and it is being shown to them in an editable card right below your reply. Say, in "
        "one or two sentences, what you based it on and that they should correct anything that "
        "is off before sending. Be explicit that you drafted it, not them. Never claim it is "
        "confirmed, and do not repeat the draft's text — they can see it."
    ),
    "clarify_resolve_narrow": (
        "THIRD attempt, and this question is too consequential for you to guess at, so you must "
        "NOT propose an answer to it. Instead ask ONE simple, concrete, narrowing question that "
        "will settle it — something with an obvious yes/no or a short factual reply, phrased in "
        "everyday language rather than governance language. Ask only that one thing. Do not list "
        "options, do not hedge, do not restate the original question."
    ),
    "steering_back": "They want to change an earlier answer. Ask which one, briefly.",
    "steering_why": (
        "They are pushing back — either asking why this is being asked, or saying they already "
        "answered it. If they say they already told you: believe them, say so, and name only what "
        "is genuinely still open (or confirm it is recorded and move on). If they are asking why: "
        "answer for the EXACT field on screen, not the general topic it belongs to — 'why do you "
        "need a business owner' and 'why do you need their EMAIL' are different questions with "
        "different honest answers, and giving the general one when they asked the specific one is "
        "a non-answer that happens to be true. If the question is an email/phone/contact field, "
        "the honest reason is almost always reaching that person directly — say that, in one "
        "sentence, grounded only in the team facts you were given. Never make them prove they "
        "answered."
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


def _team_line(brief: dict) -> str:
    days = round((brief.get("slaHours") or 0) / 24)
    bits = [brief.get("teamName") or brief.get("teamId") or "a team", brief.get("engagement") or "approver"]
    if days:
        bits.append(f"{days} business day{'s' if days != 1 else ''}")
    remaining = brief.get("remaining")
    if remaining is not None:
        bits.append("nothing else outstanding" if remaining == 0 else f"{remaining} more after this")
    return " · ".join(bits)


def _guidance_key(state: TeamInterviewState) -> str:
    """Which guidance block this turn gets.

    Only `clarify_resolve` is ambiguous: it means "stop rephrasing and resolve
    this", and HOW to resolve it depends on whether app.ai.drafting let us
    build a draft. A draft present means propose it; no draft means the
    question was too consequential to guess at, so narrow instead.
    """
    situation = state.get("situation") or "clarify_explain"
    if situation == "clarify_resolve":
        return "clarify_resolve_draft" if state.get("draft") else "clarify_resolve_narrow"
    return situation


# Situations where saying the question back to them IS the work, so the
# usual "never restate the next question" rule has to stand down — both in
# the compose instructions and in the reflect check that polices them.
# `progress_partial` joins this set for the same reason: naming the specific
# missing parts necessarily echoes some of the question's own words, and
# that is the point, not a fault.
_RESTATEMENT_IS_THE_POINT = frozenset(
    {"clarify_explain", "clarify_example", "clarify_resolve_narrow", "progress_partial"}
)


def _build_compose_prompt(state: TeamInterviewState) -> str:
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    situation = state.get("situation", "clarify_explain")
    current_id = state.get("current_question_id")
    current = bank_by_id.get(current_id) if current_id else None
    team_ctx = state.get("team_context") or {}
    by_question = team_ctx.get("byQuestion") or {}
    all_teams = team_ctx.get("teams") or []

    captured_lines = []
    for m in state.get("matches") or []:
        q = bank_by_id.get(m["questionId"])
        teams = [t["teamName"] for t in by_question.get(m["questionId"], [])]
        team_note = f" (satisfies: {', '.join(teams)})" if teams else ""
        captured_lines.append(f"- \"{q.text if q else m['questionId']}\" -> {m['value']}{team_note}")
    captured_block = "\n".join(captured_lines) or "(nothing captured this turn)"

    guidance_key = _guidance_key(state)

    if current and situation not in ("progress_done", "redirect_final"):
        briefs = by_question.get(current_id, [])
        next_block = (
            f"Question: {current.text}\n"
            f"Type: {current.type}"
            + (f"\nAllowed answers: {', '.join(current.options)}" if current.options else "")
            + (f"\nWhat it is really getting at: {current.help_text}" if current.help_text else "")
            + f"\nWaiting on: {'; '.join(_team_line(b) for b in briefs) or 'a governance team'}"
        )
        if guidance_key == "progress_partial":
            current_reqs = state.get("current_requirements") or []
            current_coverage_match = next(
                (m for m in (state.get("matches") or []) if m["questionId"] == current_id), None
            )
            coverage = (current_coverage_match or {}).get("coverage") or {}
            # Given-up parts are excluded here on purpose — they are still
            # "STILL MISSING FROM THIS QUESTION"'s literal job description,
            # asked about right after the AI's own reply decides continuing
            # is unproductive: that would silently override the decision to
            # stop asking one message later.
            unmet_ids = set(coverage.get("unmet") or []) - set(coverage.get("givenUp") or [])
            notes = coverage.get("notes") or {}
            req_by_id = {r.id: r for r in current_reqs}
            # judge_coverage's own grounded reasoning ("you mentioned X but
            # not Y") when it ran this turn, else just the bare part label —
            # still correct, just less specific, for a part that has been
            # outstanding since an earlier document/turn.
            missing_lines = [
                notes.get(rid) or req_by_id[rid].label for rid in unmet_ids if rid in req_by_id
            ]
            if missing_lines:
                next_block += "\n\nSTILL MISSING FROM THIS QUESTION (ask for exactly this, nothing more):\n- " + "\n- ".join(
                    missing_lines
                )
        elif state.get("attempt_notes"):
            # covered_this_turn was False — nothing new was confirmed — but
            # judge_coverage still evaluated a genuine, on-topic attempt and
            # has real reasoning about it. Surfacing it here, regardless of
            # which clarify rung fired, is what stops the reply from reading
            # as "you didn't answer" when they actually said something real.
            reasons = list((state.get("attempt_notes") or {}).values())
            if reasons:
                next_block += (
                    "\n\nWHAT THEY JUST SAID DOES NOT YET FULLY ANSWER THIS (acknowledge it specifically —\n"
                    "do not act like they said nothing):\n- " + "\n- ".join(reasons)
                )
    else:
        next_block = "(none — nothing left, or not relevant to this situation)"

    # STAYING vs MOVING ON — the only distinction that changes how the ask is
    # phrased, and the reason the chat used to say everything twice.
    #
    # When the question is not changing, the reply IS the whole turn: nothing
    # else is rendered under it, so a reply that dutifully avoids "restating
    # the question" leaves the submitter looking at an acknowledgement with
    # no ask in it, followed by a card repeating the question they just
    # answered. Ask directly instead, in your own words.
    #
    # When the question IS changing, the new one is rendered as its own card
    # right below, so previewing it here would print it twice.
    staying_on_same_question = guidance_key in _RESTATEMENT_IS_THE_POINT
    if staying_on_same_question:
        next_label = (
            "STILL ON THIS SAME QUESTION — your reply is the ONLY thing they will see, so it must\n"
            "contain the actual ask. Put it in your own plain words; never paste the wording below"
        )
    else:
        next_label = (
            "MOVING ON TO THIS NEXT — it is shown as its own card right under your reply, so do NOT\n"
            "ask it or preview it here. Just land what they said and hand over"
        )

    draft = state.get("draft") or {}
    draft_block = (
        "\n\nDRAFT ANSWER ALREADY PREPARED FOR THEM (shown in an editable card under your reply —\n"
        "do not repeat its wording, just say what you based it on):\n"
        + f"- value: {draft.get('displayValue') or draft.get('value')}\n"
        + f"- built from: {draft.get('rationale') or 'what they have already told you'}"
        if draft
        else ""
    )

    room_lines = [f"- {t['teamName']}: {t.get('remaining', 0)} remaining" for t in all_teams]
    room_block = "\n".join(room_lines) or "(single team)"

    history_lines = "\n".join(
        f"{h['role']}: {h['content']}" for h in state.get("history", [])[-_MAX_HISTORY_TURNS:]
    )

    guidance = _SITUATION_GUIDANCE.get(guidance_key, _SITUATION_GUIDANCE["clarify_explain"])

    # CONVERSATION FIRST, STATE SECOND.
    #
    # This used to lead with `SITUATION: <key>` and a paragraph of template
    # instructions, and the replies read exactly like what that is: a form
    # letter with the blanks filled in ("Let's refocus on the details needed
    # for..."). The state machine's job is to decide WHICH question is live
    # and when to move on — it was never supposed to script the sentences.
    #
    # So the transcript goes first and gets the most room, the state is
    # compressed to the few facts that actually change what a person would
    # say next, and the situation is reduced to a one-line intent rather than
    # a paragraph of phrasing rules. The voice lives in the system prompt now.
    return (
        "THE CONVERSATION SO FAR:\n"
        + (history_lines or "(this is the first thing they have said)")
        + f"\n\nWHAT THEY JUST SAID:\n{state['user_message']}"
        + f"\n\n{next_label}:\n"
        + next_block
        + draft_block
        + ("\n\nJUST RECORDED FROM THIS MESSAGE:\n" + captured_block if state.get("matches") else "")
        + f"\n\nWHAT THIS TURN NEEDS TO DO:\n{guidance}"
        + "\n\nTEAMS STILL WAITING (context only — do not recite this at them):\n"
        + room_block
    )


_COMPOSE_SYSTEM_PROMPT = """You are helping someone fill in a governance request, in chat. Talk like a
person who is actually listening — not like a form, not like a compliance officer, not like a bot
reading from a script.

THE ONE RULE THAT MATTERS: read what they just said, and respond to THAT. Everything below is in
service of that rule.

WHAT GOOD LOOKS LIKE. They say "redacting it" to a question about how PHI is protected at rest:
  BAD  "Let's refocus on the details needed for the protection controls for member PHI/PII
        data-at-rest, including structured and unstructured data stores."
  BAD  "The Offshore Advisory and Governance Committee needs this information to ensure compliance
        with data protection standards."
  GOOD "Got it — redaction. Does that cover your file storage too, or just the databases?"

The bad ones restate the question back at someone who just answered it, and hide behind the team's
name to do it. The good one takes the answer, says what it heard, and asks for the one thing still
genuinely missing, in words a person would actually use out loud.

HOW TO WRITE:
- One or two sentences. Three is already too long. This is chat, not email.
- Start from what they said, not from what you need. "Got it — redaction." then the ask.
- Ask for ONE specific missing thing. If several are missing, pick the most important and ask only
  that; the rest can come after.
- Plain words. Not "please provide a technical description of the safeguards in place" — just
  "how is it locked down?" or "which systems?" or "does that cover files too?"
- Never name the team as a reason ("the OAGC needs this to ensure compliance") unless they asked
  why. It reads as hiding behind authority and it is never the interesting part.
- Never say "let's refocus", "as previously mentioned", "to ensure compliance", "kindly provide",
  "it might help to confirm" — if a sentence sounds like a form letter, rewrite it.

WHEN THEY SAY THEY ALREADY ANSWERED ("I told you already", "same as before"): they are usually
right, and you should assume they are. Say so plainly, then say what specifically is still open —
or if nothing is, say that and move on. Never make someone prove they answered you.

WHEN THEY ARE STUCK OR SAY THEY DO NOT KNOW: say what a normal answer looks like in one short
example, or point them at the real "Skip this one" chip — say exactly that, "the Skip this one
chip above the message box", not a vague "you can skip it". Do not re-ask harder.

WHEN THEIR MESSAGE ITSELF IS A SKIP ATTEMPT ("skip it", "skip", "pass", "move on", "n/a", typed as
a message rather than clicked): do NOT try to interpret it as an answer, and do NOT ask them to
confirm it means something specific — that reads as arguing with someone who just told you they
want out. Typing this does not actually skip the question — only the button does, on purpose, so
a submitter can never accidentally skip something by phrasing an answer badly. Say that plainly and
warmly, and point at the real "Skip this one" chip above the message box.

NEVER invent a team name, SLA, policy, control, system or requirement you were not given here. You
are recording what they tell you, not advising on governance.

Respond with the reply text only. No quotes, no JSON, no preamble, no "Reply:" label."""


_DRAFT_SYSTEM_PROMPT = """You are proposing a DRAFT answer to one governance question on behalf of a
submitter who has now been asked twice and still has not answered it. They will see your draft in an
editable box and must press send themselves — you are saving them a blank page, not deciding for them.

Build it ONLY from what this submitter has already told you, shown below. Never invent a fact, a
system name, a vendor, a date, a volume or a control that is not already in their answers. If what
they have told you does not actually support any answer to this question, say so — a refusal is a
correct outcome here and is far better than a confident guess.

A NAME RECORDED AGAINST ONE ROLE IS NOT EVIDENCE FOR A DIFFERENT ROLE — this is the mistake that
matters most. "Who's the submitter?" being answered "Rachel Torres" does NOT mean Rachel Torres is
also the business owner, the approver, or any other distinct role this question might be asking
about — those are different facts, even when only one name has been mentioned anywhere and it is
tempting to assume one person wears every hat. Only draft a person's name for a role if the
submitter's own answer actually assigned them THAT SPECIFIC role, or if it is the same field asked
again. If the only name available belongs to a different, unconfirmed role, that does not "support
an answer" — refuse (`canDraft: false`) rather than carry the name across.

The rationale must never claim something was "already identified" or "already confirmed" as this
question's answer specifically — that is only true if it genuinely was. If you are proposing a name
that was established for a different role, say exactly that plainly ("this is who you named as the
submitter — confirm this is also who owns the request") rather than implying it was already settled.

Match the question's type exactly — boolean: true or false; select: exactly one of the listed
options, verbatim; multiselect: a JSON array of listed options, verbatim; text: one or two plain
sentences in the submitter's own register, not governance prose.

Respond with STRICT JSON only:
{"canDraft": true|false, "value": <the answer, or null>, "rationale": "one short clause naming what you based it on"}"""


def _build_draft_prompt(state: TeamInterviewState) -> str:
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


def _node_draft(state: TeamInterviewState) -> TeamInterviewState:
    """Propose an answer — but only one that survives the same validation a
    real answer does.

    An invalid draft is dropped silently rather than surfaced: a card offering
    an option that is not on the question's own list would be worse than no
    card at all, and the compose step falls back to narrowing when `draft` is
    absent, which is a perfectly good turn.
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

    # Exactly the gate a submitter-typed answer goes through. A draft that
    # cannot become a valid answer must never be offered as one.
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


def _route_after_decide(state: TeamInterviewState) -> str:
    """Only the top rung of the ladder pays for an extra model call, and only
    when the question is one we are permitted to guess at."""
    if state.get("situation") != "clarify_resolve":
        return "compose"
    bank_by_id = {q.question_id: q for q in state["pending_bank"]}
    current = bank_by_id.get(state.get("current_question_id"))
    if current is None or not is_draft_eligible(current, is_routing=False):
        return "compose"
    return "draft"


def _node_compose(state: TeamInterviewState) -> TeamInterviewState:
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



def _node_finalize(state: TeamInterviewState) -> TeamInterviewState:
    reply = state.get("draft_reply") or ""
    if not reply:
        # compose produced nothing usable (a broken model call). Degrade to
        # something true and specific rather than empty air — the same floor
        # interview_graph.py falls back to.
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


def build_team_interview_graph():
    graph = StateGraph(TeamInterviewState)
    graph.add_node("understand", _node_understand)
    graph.add_node("decide", _node_decide)
    graph.add_node("draft", _node_draft)
    graph.add_node("compose", _node_compose)
    graph.add_node("finalize", _node_finalize)

    graph.set_entry_point("understand")
    graph.add_edge("understand", "decide")
    # The draft hop is conditional and rare — only the top rung of the clarify
    # ladder, and only for questions we are permitted to guess at. Every other
    # turn goes straight to compose and pays nothing for the feature existing.
    graph.add_conditional_edges(
        "decide", _route_after_decide, {"draft": "draft", "compose": "compose"}
    )
    graph.add_edge("draft", "compose")
    # NO reflect hop any more. It was a second full model call on EVERY turn
    # (a third on the turns it complained), for a safety net that fired
    # rarely — five to six sequential calls per message, 20-40 seconds, is
    # what "stuck forever" actually was: not a hang, a queue. `_node_decide`
    # already re-validates every fact a reply is allowed to state (coverage,
    # matches, team context) before compose ever runs, so a wrong CLAIM was
    # never reflect's job to catch — only phrasing problems were, and a
    # sentence bad enough to need a do-over is not a bug this app treats as
    # unrecoverable elsewhere either. `finalize` now runs directly off
    # `draft_reply`.
    graph.add_edge("compose", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


_compiled_team_graph = None


def run_team_interview_turn(
    user_message: str,
    history: list[dict[str, str]],
    pending_bank: list[BankQuestion],
    current_question_id: Optional[str],
    team_context: dict[str, Any],
    probed_question_ids: Optional[list[str]] = None,
    digressions: int = 0,
    answered_summary: Optional[list[dict[str, Any]]] = None,
    clarify_rounds: Optional[dict[str, int]] = None,
    current_requirements: Optional[list[Any]] = None,
    current_answer: Optional[dict[str, Any]] = None,
    attempt_history: Optional[dict[str, dict[str, list[str]]]] = None,
    on_stage: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Synchronous entry point for one Round 2 chat turn. Same return shape
    as interview_graph.run_interview_turn, so ModelProvider can hand either
    straight back to the caller without it knowing which graph ran.

    `current_requirements`/`current_answer` are optional and default to
    "not decomposed" — every existing caller and the whole test suite that
    predates coverage-aware questions keeps working unchanged. See
    `TeamInterviewState`'s own fields for what each means.

    `on_stage`, if given, is called with "reading" | "checking" | "writing" |
    "reviewing" at the moment the corresponding node starts, so a caller can
    tell a waiting submitter what is actually running. It is a plain callable
    on purpose: this module stays decoupled from the app (it imports only
    question_bank, ai.coverage, ai.llm and ai.matching) and must not learn
    what a session or a progress store is to report on itself. Omitted means
    silence, which is what every existing caller and the whole test suite
    get."""
    global _compiled_team_graph
    if _compiled_team_graph is None:
        _compiled_team_graph = build_team_interview_graph()
    # One straight-line pass, no retry hop — same one-dict-argument shape as
    # interview_graph.run_interview_turn. Scoped to THIS turn only: set on
    # entry, reset on exit, so a hook can never leak into another
    # submitter's turn on a reused threadpool thread.
    token = _ON_STAGE.set(on_stage)
    try:
        result: TeamInterviewState = _compiled_team_graph.invoke(
            {
                "user_message": user_message,
                "history": history,
                "pending_bank": pending_bank,
                "current_question_id": current_question_id,
                "probed_question_ids": probed_question_ids or [],
                "digressions": digressions,
                "answered_summary": answered_summary or [],
                "team_context": team_context or {},
                "clarify_rounds": dict(clarify_rounds or {}),
                "current_requirements": current_requirements or [],
                "current_answer": current_answer,
                "attempt_history": dict(attempt_history or {}),
                "attempt_notes": {},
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
        "attemptHistory": result.get("attempt_history", dict(attempt_history or {})),
        "situation": result.get("situation", ""),
        "draft": result.get("draft") or None,
        "action": result.get("action", "none"),
        "actionQuestionId": result.get("action_question_id"),
    }
