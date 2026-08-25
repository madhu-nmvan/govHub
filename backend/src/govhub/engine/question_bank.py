"""
The published question/criteria catalog, read straight from app/seed/*.json.

This stands in for the Admin flow's published S3 Knowledge Base (question
banks + trigger criteria, versioned, published-only). It is deliberately NOT
mirrored into SQL tables: the catalog is immutable reference data for a
submission run, not a record of what happened, and `app/routing_engine.py`
already consumes the raw JSON shapes directly. Copying it into ORM rows would
buy nothing but a second thing to keep in sync.

Two banks live here:

  * the INTAKE bank (`intake_bank()`) — round1_questions.json, the 28
    routing questions the interview picks from, ordered by the engine.
  * the TEAM bank (`team_questions_for()`) — the per-team artifact questions
    carried on each team in teams.json, filtered to the teams that actually
    triggered AND to the request type in play (`appliesToRequestType`).

`BankQuestion` is the shape every AI-provider call takes (see
app/ai_provider.py — extract_prefills / interview_turn), so both banks
convert into it and one agent implementation serves both.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

SEED_DIR = Path(__file__).resolve().parent / "seed"


@dataclass
class BankQuestion:
    """The question shape handed to an AI provider. Intentionally minimal —
    id/text/type/options/hints only, never anything answer-related.

    `rationale`/`help_text` are the exceptions, added for the intake
    conversational agent (app/ai/intake_interview_graph.py) to ground a "why
    am I being asked this" answer in the question's own published copy instead
    of paraphrasing bare text/type/options — the same copy the submitter
    already sees rendered next to the question itself.

    `conversational_text` is carried here for the WIRE, not for the model: it
    is populated and serialised, but deliberately NOT fed to any prompt today.
    The agents reason against `text`, the literal governance wording, because
    that is what the answer is filed against — an agent that judged relevance
    against a friendlier paraphrase would be scoring the answer to a slightly
    different question than the one on record. If a prompt is ever changed to
    SAY the rewrite out loud, it must still be given `text` to check itself
    against; nothing enforces that but the comment you are reading.

    All three are optional and appended last so existing positional/keyword
    construction elsewhere (tests, `to_bank_question` for the team bank, which
    has no `rationale`) is unaffected."""

    question_id: str
    text: str
    type: str
    required: bool
    evidence_hints: list[str] = field(default_factory=list)
    options: list[str] = field(default_factory=list)
    rationale: Optional[str] = None
    help_text: Optional[str] = None
    # The same question written the way a person would ask it. ADDITIVE, never
    # a replacement for `text` — see the note on `render_question` below. The
    # literal governance wording stays in `text` and stays authoritative.
    conversational_text: Optional[str] = None


def _load(name: str) -> Any:
    with open(SEED_DIR / name, "r", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def teams() -> list[dict]:
    """The 23 governance teams with their trigger rules — the `teams`
    argument to every app/routing_engine.py function."""
    return _load("teams.json")


@lru_cache(maxsize=1)
def intake_bank() -> list[dict]:
    """The 28 intake questions — the `bank` argument to next_question /
    pending_questions / skipped_questions."""
    return _load("round1_questions.json")


@lru_cache(maxsize=1)
def lob_bu_assignment_groups() -> dict[str, str]:
    """Every LOB.1a/LOB.1b option, tagged with the Task Force Lead
    assignment group it belongs to (CARELON / COMMERCIAL_GOVERNMENT /
    CATCH_ALL) — read from app/seed/lob_bu_assignment_groups.json, sourced
    from the Governance Task Force Leads Playbook's LOB-BU Assignment
    Mapping.

    This is TFL-01's build note made real: "every LOB/BU option in
    configuration carries an assignment-group tag... the rule reads tags
    only." app/taskforce/service.py's assignment engine looks a value up in
    the dict this returns and reads only the tag it gets back — it never
    compares against a value's name. Keeping the tag table here, alongside
    the question bank it tags, means there is exactly one seed file to
    update when the playbook's mapping changes, not a second hand-copied
    list living inside the taskforce module."""
    raw = _load("lob_bu_assignment_groups.json")
    return {entry["value"]: entry["group"] for entry in raw}


@lru_cache(maxsize=1)
def _intake_by_id() -> dict[str, dict]:
    return {q["questionId"]: q for q in intake_bank()}


@lru_cache(maxsize=1)
def _team_questions_by_id() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for team in teams():
        for q in team.get("questions", []):
            out[q["questionId"]] = {**q, "teamId": team["teamId"]}
    return out


def team_name(team_id: str) -> str:
    for t in teams():
        if t["teamId"] == team_id:
            return t["teamName"]
    return team_id


# ---------------------------------------------------------------------------
# Question lookup / rendering
# ---------------------------------------------------------------------------


def question_text(question_id: str) -> str:
    """Text for any question id in either bank — used to stamp `text` onto a
    stored Answer so the sealed record reads without a second lookup."""
    q = _intake_by_id().get(question_id) or _team_questions_by_id().get(question_id)
    return q["text"] if q else question_id


def question_options(question_id: str) -> list[str]:
    """The published option list for either bank, or [] for a free-text
    question. Empty is meaningful: a `select` with no options never reaches a
    submitter — see the note in scripts/ingest_team_questions.py."""
    q = _intake_by_id().get(question_id) or _team_questions_by_id().get(question_id)
    return list(q.get("options") or []) if q else []


def value_matches_type(value: Any, question_type: str, options: list[str] | None = None) -> bool:
    """Is `value` a legal answer to a question of this declared type?

    THE definition of structurally valid, and deliberately the only one. Both
    paths that write an answer of record consult it: the AI matcher
    (app/ai/matching.py), which has always enforced it, and the submitter's own
    typed answers (services/submission_service.py), which did not — so a value
    the model was forbidden to record ("yo mama" against a ten-option
    multiselect) could be typed straight in, and then inherit that closed
    type's by-construction relevance score precisely because closed types are
    assumed unanswerable off-list. One function, so the two can never drift
    apart again.

    Blankness is NOT decided here — rejecting a prefill legitimately writes a
    blank (routing_engine.is_blank), so callers screen for that first.
    """
    if question_type == "boolean":
        return isinstance(value, bool)
    if question_type == "select":
        return isinstance(value, str) and (not options or value in options)
    if question_type == "multiselect":
        return isinstance(value, list) and bool(value) and (not options or all(v in options for v in value))
    if question_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    # text / date — any non-empty value answers it.
    return value is not None and str(value).strip() != ""


def accepts_value(question_id: str, value: Any) -> bool:
    """`value_matches_type` for a question looked up by id."""
    return value_matches_type(value, question_type(question_id), question_options(question_id))


def question_kind(question_id: str) -> str:
    """"artifact" / "question" / "field" / "conditional" / "note", or
    "question" for an intake question (which is always a real ask)."""
    q = _team_questions_by_id().get(question_id)
    return q.get("kind", "question") if q else "question"


def question_type(question_id: str) -> str:
    """Type for any question id in either bank — the deciding factor for how
    a direct answer gets its relevance score (see app/ai/relevance.py):
    closed types (boolean/select/multiselect/number) are unambiguous by
    construction, only open ones (text/date) are worth a judge call. Falls
    back to "text" (the conservative, judge-it choice) for an unknown id."""
    q = _intake_by_id().get(question_id) or _team_questions_by_id().get(question_id)
    return q.get("type", "text") if q else "text"


def render_question(q: dict) -> dict:
    """Bank question -> the wire `Question` shape (AgentState.currentQuestion)."""
    return {
        "questionId": q["questionId"],
        "text": q["text"],
        "type": q.get("type", "text"),
        "required": bool(q.get("required", True)),
        "options": list(q.get("options") or []),
        "evidenceHints": list(q.get("evidenceHints") or []),
        # Submitter-facing "why am I being asked this".
        "rationale": q.get("rationale"),
        # How to answer it — what the reviewing team is actually looking for.
        # See scripts/enrich_team_questions.py; the intake bank has always had
        # this and the team bank, until recently, had none of it.
        "helpText": q.get("helpText"),
        # The workbook author's note to themselves, carried out of the text so
        # the UI can drop it: "(INCLUDE SELECTIONS)", "ADD THIS QUESTION",
        # "on old form", "NEW". Never something to answer.
        "editorialNote": q.get("editorialNote"),
        # The question rewritten so a person can read it, WITHOUT changing
        # what it asks. Deliberately ADDITIVE: it sits alongside `text`, it
        # never overwrites it, and `text` remains the answer of record's
        # wording (see `question_text` above, which stamps `text` — not this —
        # onto a stored Answer).
        #
        # Why additive and not a replacement: this copy is a rewrite, and a
        # rewrite can drift. "Do you transmit, store, or process PHI outside
        # the continental US?" softened into "Is any of your data hosted
        # abroad?" is a materially easier question, and a submitter answering
        # the easier one honestly still produces a wrong compliance record —
        # with nobody in the loop to notice, because the reviewing team sees
        # only the answer and the governance-sheet wording they wrote. Keeping
        # the literal `text` on the wire means the UI can always reveal (the
        # ⓘ control) exactly which published question is being answered, so a
        # drifted rewrite is visible to the submitter rather than silently
        # substituted for the real ask. Null is fine and common — a question
        # with no rewrite simply shows `text`.
        "conversationalText": q.get("conversationalText"),
        # What to put when the submitter genuinely does not have the value
        # yet. The GOV Number is the case this exists for: it is assigned BY
        # the governance hub, so a required field demanding it up front asked
        # every submitter for something only the reviewer can produce, and
        # they invented one or stalled. Null on nearly every question, and a
        # suggestion rather than a value — nothing is recorded until the
        # submitter accepts it.
        "defaultValue": q.get("defaultValue"),
    }


# ---------------------------------------------------------------------------
# askWhen — a follow-up that only exists because of an earlier answer
# ---------------------------------------------------------------------------

# Same rule as routing_engine._UNANSWERED, inlined to keep this module free of
# app imports. A blank is "not answered", so a gate on it stays shut.
_BLANK = (None, "", [])


def ask_when_satisfied(question: dict, answers: dict[str, Any]) -> bool:
    """Is this question's precondition met?

    Ungated questions are always asked. A gated one waits for the row it hangs
    off — `{"questionId": X, "equals": True}` for a yes/no parent, or
    `{"questionId": X, "answered": True}` where the parent is free text and
    "if you selected …" can only mean "if you said something".

    Gates are DELIBERATELY rare (10 of 527). See the note on `_CONDITIONAL` in
    scripts/ingest_team_questions.py: the workbook expresses the dependency by
    row adjacency alone, so every gate is an inference, and a wrong one hides
    a compliance question. Only rows that explicitly refer back get one.
    """
    gate = question.get("askWhen")
    if not gate:
        return True
    parent = gate.get("questionId")

    if parent not in answers or any(answers[parent] == blank for blank in _BLANK):
        # An unanswered parent means different things for the two kinds of
        # gate, so they say which they are rather than sharing a default.
        #
        # A same-tab conditional ("If you selected yes above, list the OAGC
        # ID") is unanswerable without its parent — suppress, and it returns
        # the moment the parent is answered.
        #
        # An INTAKE trigger ("§ D.9 …? – YES") is a relevance claim about a
        # compliance question that stands on its own. Its parent may never
        # have been asked at all — skipped as unable to change routing, or
        # retired from the bank — and suppressing on that would silently drop
        # a governance question because nobody established the fact. In this
        # product the safe direction is to ask.
        return gate.get("whenParentUnknown") == "ask"

    value = answers[parent]
    if "equals" in gate:
        return value == gate["equals"]
    if "notEquals" in gate:
        # `= Any EXCEPT "No Data Center Deployment Location"`. The answer may
        # be a multiselect, in which case the exclusion applies to a selection
        # of exactly that one thing — picking it alongside anything else still
        # triggers the question.
        excluded = str(gate["notEquals"]).strip().lower()
        chosen = value if isinstance(value, list) else [value]
        chosen = [str(v).strip().lower() for v in chosen]
        return chosen != [excluded]
    return True


def to_bank_question(q: dict) -> BankQuestion:
    return BankQuestion(
        question_id=q["questionId"],
        text=q["text"],
        type=q.get("type", "text"),
        required=bool(q.get("required", True)),
        evidence_hints=list(q.get("evidenceHints") or []),
        options=list(q.get("options") or []),
        rationale=q.get("rationale"),
        help_text=q.get("helpText"),
        # Carried so an AI provider asks the question the way a person would,
        # while still holding the literal published wording in `text` to check
        # its own paraphrase against.
        conversational_text=q.get("conversationalText"),
    )


# ---------------------------------------------------------------------------
# Team questions
# ---------------------------------------------------------------------------


def team_questions_for(
    triggered_team_ids: list[str],
    request_type: Optional[str],
    answers: Optional[dict[str, Any]] = None,
) -> list[dict]:
    """Every question owned by a triggered team that applies to this request
    type AND whose precondition is met, one entry per question with
    `appliesToTeams` naming every triggered team that asks it.

    Question ids are globally unique in teams.json today, but grouping by id
    rather than emitting one row per team means a question shared by two
    teams is asked once and counts for both — the same "answer it once"
    guarantee the old equivalence map provided, without a map to maintain.
    """
    triggered = set(triggered_team_ids)
    answers = answers or {}
    grouped: dict[str, dict] = {}
    order: list[str] = []
    for team in teams():
        if team["teamId"] not in triggered:
            continue
        for q in team.get("questions", []):
            applies_to = q.get("appliesToRequestType")
            if applies_to is not None and applies_to != request_type:
                continue
            # Rows that are not questions — a HIPAA statement, "N/A - Team
            # uses questions on the GOV intake form.", a note about MCID
            # policy. They live in the seed verbatim (nothing from the
            # workbook is discarded) but posing one to a submitter as
            # something to answer is nonsense, so they are never asked.
            if q.get("kind") == "note":
                continue
            # A follow-up whose parent has not been answered that way yet.
            # It reappears the moment the parent changes — `derive` recomputes
            # this list on every pass — so nothing is lost, it is just not
            # asked before it means anything.
            if not ask_when_satisfied(q, answers):
                continue
            qid = q["questionId"]
            if qid not in grouped:
                grouped[qid] = {**q, "appliesToTeams": []}
                order.append(qid)
            grouped[qid]["appliesToTeams"].append(team["teamId"])
    return [grouped[qid] for qid in order]


def team_question_counts(
    triggered_team_ids: list[str],
    request_type: Optional[str],
    answered_ids: set[str],
    answers: Optional[dict[str, Any]] = None,
) -> dict[str, dict]:
    """Three numbers per triggered team, keyed by teamId:

      catalog  — every distinct question in that team's questionnaire, whether
                 or not it applies here. EDOM has 56; exactly one of them
                 applies to Expansion of Data Use and none to Software Vendor
                 Renewals. Without this number the UI can only show "1" and a
                 submitter reasonably concludes questions went missing.
      relevant — of those, the ones this request type actually triggers.
      answered — of the relevant ones, how many are on record.

    Computed here rather than in the UI because `relevant` has to apply the
    same appliesToRequestType filter `team_questions_for` does, and two
    implementations of that filter would drift.
    """
    triggered = set(triggered_team_ids)
    answers = answers or {}
    out: dict[str, dict] = {}
    for team in teams():
        if team["teamId"] not in triggered:
            continue
        relevant = [
            q
            for q in team.get("questions", [])
            if q.get("appliesToRequestType") in (None, request_type)
            and q.get("kind") != "note"
            and ask_when_satisfied(q, answers)
        ]
        out[team["teamId"]] = {
            "catalog": int(team.get("catalogQuestionCount") or len(team.get("questions") or [])),
            "relevant": len(relevant),
            "answered": sum(1 for q in relevant if q["questionId"] in answered_ids),
        }
    return out


# ---------------------------------------------------------------------------
# Equivalence map — the same fact, asked by several teams in their own words
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def equivalence_clusters() -> list[dict]:
    """Canonical-question clusters. See scripts/build_equivalence_map.py.

    NOTHING here suppresses a question. A cluster only means "these teams are
    asking for the same fact", which lets one answer PRE-FILL the rest for
    confirmation. Every team's question stays asked, in that team's wording,
    because dropping a compliance team's question is not a call this codebase
    gets to make.
    """
    try:
        return _load("equivalence_map.json").get("clusters", [])
    except FileNotFoundError:
        return []


@lru_cache(maxsize=1)
def _cluster_by_question() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for c in equivalence_clusters():
        if not c.get("cascades"):
            continue  # "debatable" clusters are recorded but never auto-fill
        for qid in c["questionIds"]:
            out[qid] = c
    return out


def cascade_targets(question_id: str) -> list[str]:
    """Every OTHER question that asks for the same fact as this one.

    Answering one of them fills all of them — as `cascaded`, which the UI
    renders as an unconfirmed prefill the submitter can accept or edit, not
    as something they typed.
    """
    cluster = _cluster_by_question().get(question_id)
    if not cluster:
        return []
    return [q for q in cluster["questionIds"] if q != question_id]


def cluster_fanout(question_id: str) -> int:
    """How many teams one answer to this question would satisfy. Drives ask
    order: a question worth 8 teams should be asked before one worth 1."""
    cluster = _cluster_by_question().get(question_id)
    return len(cluster["teamIds"]) if cluster else 1


# ---------------------------------------------------------------------------
# Intake carry-over — the same fact, already answered before routing settled
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def intake_carryover() -> list[dict]:
    """Intake question -> the team questions it already answers.

    The other half of the equivalence map. A submitter answers all 28 routing
    questions before a single team question exists, and several triggered
    teams then re-ask facts those answers established — what data is in scope,
    whether a vendor is involved, which lines of business, whether AI is used.
    This is the record of which.

    Same discipline as `equivalence_clusters`: nothing is suppressed. The
    team's question is still asked, in that team's own words, with the answer
    already filled in as `cascaded` for the submitter to accept or edit.
    """
    try:
        return _load("intake_carryover.json").get("carryovers", [])
    except FileNotFoundError:
        return []


@lru_cache(maxsize=1)
def _carryover_by_intake() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for entry in intake_carryover():
        out.setdefault(entry["intakeQuestionId"], []).extend(entry["questionIds"])
    return out


def carryover_targets(question_id: str) -> list[str]:
    """Every team question this intake answer also answers. Empty for a team
    question — carry-over is one-directional, intake to team, by construction."""
    return list(_carryover_by_intake().get(question_id, []))


# ---------------------------------------------------------------------------
# Requirements — what a question's declared PARTS are (app/coverage.py)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _requirements_raw() -> dict[str, list[dict]]:
    try:
        return json.loads((SEED_DIR / "requirements.json").read_text())
    except FileNotFoundError:
        return {}


def requirements_for(question_id: str) -> list["Requirement"]:
    """This question's declared parts, or [] if it has not been decomposed yet.

    An empty list is a real, common answer — most of the 511 askable
    questions have not been through the offline decomposition pass (see
    app/ai/decompose.py) and are still asked as a single whole question. `[]`
    means exactly that: no declared parts, not "zero parts required".
    Everything that reads requirements must treat an empty list as "the old
    single-question behaviour applies", never as "this question needs
    nothing".
    """
    from govhub.engine.coverage import Requirement  # local import: coverage.py must not import this module

    rows = _requirements_raw().get(question_id) or []
    return [Requirement(id=r["id"], label=r["label"], shape=r.get("shape")) for r in rows]


@lru_cache(maxsize=1)
def _intake_duplicate_clusters() -> dict[str, list[str]]:
    """questionId -> the other intake questions with IDENTICAL wording.

    The workbook carries the same question under more than one code — PI.6 and
    PI.11 are word for word, as are PI.7/PI.12, MPI.7/MPI.13, MPI.8/MPI.18 and
    PI.2b/PI.4b. Extraction treats each id independently and batches of 25 are
    separate model calls, so nothing makes the model emit the same match twice;
    routinely one twin is answered and the other is left blank. PI.12 came back
    "No" while PI.7, the same sentence under a different code, sat unanswered.

    Derived from the bank rather than a hand-maintained catalog: a duplicate
    added to the workbook tomorrow is picked up without anyone remembering to
    list it. Matched on the question text with its leading code stripped, and
    ONLY on an exact match — near-duplicates are a judgment call and are
    deliberately not clustered here.
    """
    import re as _re

    by_text: dict[str, list[str]] = {}
    for question in intake_bank():
        key = _re.sub(r"^[A-Z]+\.\d+[a-z]?\s*", "", question["text"]).strip().lower()
        by_text.setdefault(key, []).append(question["questionId"])

    clusters: dict[str, list[str]] = {}
    for ids in by_text.values():
        if len(ids) < 2:
            continue
        for qid in ids:
            clusters[qid] = [other for other in ids if other != qid]
    return clusters


def intake_duplicate_targets(question_id: str) -> list[str]:
    """Other intake questions asking this exact question, or []."""
    return list(_intake_duplicate_clusters().get(question_id, []))


# Wording that promises a list to pick from.
_PICKLIST_WORDING = re.compile(r"\b(select|choose|which|pick)\b", re.I)


def promises_a_list_it_does_not_have(text: str, options: list[str] | None) -> bool:
    """A question worded as a picklist that never had one published.

    11 of the 103 intake questions are like this — "Which Business Capability
    should be selected?" is `type: text` with `options: []`, and its own help
    text says to consult internal documentation. The workbook was transcribed
    verbatim, and the list simply never came across with it.

    This matters to the assistant because the honest answer is the OPPOSITE of
    the question's wording: there is nothing to select, so asking them to pick
    one is a dead end and offering an example value is a fabrication. Detected
    from the data rather than from a list of question ids, so it stays true as
    the bank changes and needs no per-deck maintenance.
    """
    return not options and bool(_PICKLIST_WORDING.search(text or ""))


@lru_cache(maxsize=1)
def current_version() -> str:
    """The content address of the bank this process is serving.

    Replaces the hardcoded `config.RULESET_VERSION` ("local-seed-v1"), whose
    own comment said it stood in for a published, versioned rule set. Being
    derived from the seed means it changes exactly when the questions or the
    routing rules change, and never otherwise — so an audit row naming it is
    a real claim about which wording an answer was filed against.

    Cached for the process lifetime, like every other read here. A publish
    that changes the seed is a deploy; a publish through the Admin flow writes
    a QuestionBankVersion row and does not mutate these files.
    """
    from govhub.engine.question_bank_version import version_id

    return version_id(teams(), intake_bank())
