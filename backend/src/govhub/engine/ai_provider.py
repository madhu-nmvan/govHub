"""
Pluggable interface for every AI-derived behavior in the Submitter flow:
extraction pre-fill, relevance scoring, and clarification framing.

This build is LOCAL ONLY — no managed AI gateway, no cloud model runtime.
Two real providers are supported and either can serve every model path:

  * `azure_openai` — Chat Completions on an Azure OpenAI deployment
  * `gemini`       — Google's Generative Language API

plus `stub`, which makes zero network calls and is what the test suite always
runs against. Choose and configure a provider from the in-app settings panel
(the avatar, top right) or in `backend/.env`. In the deployed system this
seam is where an organisation's own sanctioned model gateway would be
implemented, as a third `AIProvider`.

Every AI-derived behavior goes through `AIProvider` so the phases that use it
(document extraction and the live chat interview — both LangGraph nodes in
app/graph/submission_graph.py — plus relevance scoring and clarification
framing) are written against a stable interface regardless of what actually
answers it. Every caller imports `get_ai_provider()`, never a concrete class,
so switching provider switches every caller at once.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

from govhub.engine import config
from govhub.engine.question_bank import BankQuestion


class AIProvider(ABC):
    @abstractmethod
    def score_relevance(self, answer_value: Any, question_text: str = "", question_type: str = "text") -> float:
        """Return a 0..1 relevance score for a candidate/derived answer.
        `question_type` decides whether this is even a judgment call: closed
        types (boolean/select/multiselect/number) are unambiguous by
        construction and get a fixed score with no model call; only text/date
        genuinely need one. See app/ai/relevance.py."""
        raise NotImplementedError

    def score_relevance_batch(self, items: list[dict[str, Any]]) -> dict[str, float]:
        """Score a whole block of answers at once: `{ref: score}`.

        Each item is `{ref, value, questionText, questionType, evidence}`.
        `evidence` is the document text an answer was read from, when there is
        one — the difference between "is this answer vague?" and "does the
        quote it came from actually say this?", and the second is the question
        worth asking of a machine-filled answer.

        Batched because a form block saves eleven answers in one submit, and
        eleven sequential judge calls would be eleven times the latency for a
        single screen. Not abstract: this default is correct for any provider
        without a batch endpoint, and one that has one overrides it.
        """
        return {
            it["ref"]: self.score_relevance(
                it.get("value"), it.get("questionText", ""), it.get("questionType", "text")
            )
            for it in items
        }

    def suggest_request_title(self, document_text: str, filename: str = "") -> Optional[str]:
        """A short (<=4 word) name for this request, read from its documents.

        None means "no opinion" — every provider without a real model, and any
        failure. The caller keeps the name the request already had.
        """
        return None

    def judge_document_relevance(self, document_text: str, filename: str) -> Optional[dict[str, Any]]:
        """Is this upload plausibly part of a governance request?

        `{"relevant": bool, "reason": str}`, or None for "not assessed" —
        which is what every provider without a real model returns, because a
        verdict nobody actually made is worse than no verdict. Advisory only:
        nothing downstream blocks, deletes or re-routes on it.
        """
        return None

    @abstractmethod
    def extract_prefills(
        self,
        file_path: str,
        doc_type: str,
        question_bank: list[BankQuestion],
        document_text: str = "",
        filename: str = "",
        on_batch: Callable[[], None] | None = None,
    ) -> list[dict]:
        """
        Return a list of prefill dicts shaped like
        {"questionId": str, "value": Any, "relevanceScore": float,
        "provenance": str} extracted from the given document, restricted to
        questions actually present in `question_bank`. May return [].

        `on_batch` is an optional progress callback fired once per completed
        model call. It is part of the interface rather than a detail of the
        Azure implementation because "how far through is this" is a property
        of the operation, not of who performs it — any provider batches
        the same way and owes the caller the same signal. Implementations
        that make a single call (or none) may fire it once or not at all;
        callers must treat it as advisory and never rely on a total.
        """
        raise NotImplementedError

    @abstractmethod
    def match_artifacts(self, requirements: list[dict], documents: list[dict]) -> list[dict]:
        """Decide which ALREADY-UPLOADED documents satisfy which team artifact
        requirement. Returns [{questionId, documentIds, value, confidence,
        satisfied, reason}]. A separate call from `extract_prefills` because
        it answers a different question — "do you have this document?" rather
        than "what does this document say?". See app/ai/artifact_graph.py."""
        raise NotImplementedError

    @abstractmethod
    def extract_document_coverage(
        self,
        items: list[tuple[dict, list]],
        document_text: str,
    ) -> dict:
        """Two-pass, coverage-aware extraction over ONE document's full text,
        for questions that have been through the offline decomposition pass
        (app/ai/decompose.py, app/question_bank.py `requirements_for`).

        `items` is `[(question_dict, [Requirement, ...]), ...]` — a question
        paired with only the parts still worth asking about. Returns
        `{questionId: QuestionResult}` (see app/ai/doc_extract.py), always one
        entry per question passed in, never a partial/missing dict.

        A deliberately separate method from `extract_prefills`, not a flag on
        it: this path answers per-PART, not per-question, runs a genuinely
        independent adversarial verification pass before anything is trusted
        (app/ai/doc_extract.py `verify_coverage`), and is the fix for the bug
        where one generic rule pasted the same sentence into three different
        fields — see app/coverage.py's module docstring for the full account.
        """
        raise NotImplementedError

    @abstractmethod
    def frame_clarification(self, question_text: str) -> str:
        """Return submitter-facing phrasing for a reviewer's clarification ask."""
        raise NotImplementedError

    @abstractmethod
    def evaluate_rubric(self, items: list[dict], context: dict) -> list[dict]:
        """Judge one config-driven checklist (Quality-of-submission or Risk —
        see app/seed/*_rubric.json) against a submission.

        `items` is that rubric's own item list, `[{id, text, weight, ...}]`.
        `context` is `{"answersById": dict, "progress": dict, "hasDocuments":
        bool}`.

        Returns one `{id, credit, rationale}` per item, `credit` one of
        "yes"/"no" (binary items) or "full"/"partial"/"none" (graded items) —
        the caller (app/services/scoring_service.py) does the weighting and
        normalisation; this only judges."""
        raise NotImplementedError

    @abstractmethod
    def summarize_submission(self, context: dict, request_type: str) -> str:
        """One plain-language sentence: what this request is actually about.
        For the submission-summary card's collapsed state. `context` is the
        same shape evaluate_rubric takes — answers, progress, documents."""
        raise NotImplementedError

    @abstractmethod
    def interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        memory: dict | None = None,
    ) -> dict:
        """
        The RETIRED single-call Round 1 agent (app/ai/interview_graph.py).
        Kept on the interface and fully implemented — it is a real, tested,
        working agent — but no live call site invokes it any more; Round 1
        traffic goes through `intake_interview_turn` instead (see that
        method's docstring for why). Left in place rather than deleted so
        its architecture and tests remain available for reference. Returns
        the same shape `intake_interview_turn` does.
        """
        raise NotImplementedError

    @abstractmethod
    def intake_interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        routing_context: dict,
        memory: dict | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict:
        """One live chat turn during Round 1 — governance INTAKE, before
        routing has settled. Returns
        {"matches": [{"questionId","value","relevanceScore","onTopic","provenance"}, ...],
         "currentAnswered": bool, "reply": str, "scope": str, "intent": str,
         "probedQuestionIds": [...], "action": "none"|"skip"|"reopen",
         "actionQuestionId": str|None}. `matches` may include ANY question in
        `pending_bank`, not just `current_question_id` — a submitter's message
        can answer more than the one on screen.

        `routing_context` is real (never invented) facts about which
        UNDECIDED governance teams each pending question could still resolve,
        built by app.graph.submission_graph._routing_context from data the
        routing engine already computed: {"byQuestion": {questionId:
        [{teamId, teamName}, ...]}, "undecidedCount": int, "teamsDecided":
        int, "teamsTotal": int}. This is what lets a "why am I being asked
        this" answer name real teams instead of paraphrasing the question's
        own static rationale text.

        `memory` is the cross-turn state the CALLER persists:
        {"probedQuestionIds": [...], "digressions": int, "answeredSummary": [...]}.
        It lives outside the provider because a per-question probe cap held in
        here would reset on every message and therefore cap nothing. Same
        contract as `team_interview_turn`'s `memory` — the two Round-2/Round-1
        agents are siblings; see app/ai/intake_interview_graph.py's module
        docstring for why intake is not simply `team_interview_turn` with an
        empty `team_context`.

        `on_stage` is an optional progress hook, called with "reading" |
        "checking" | "writing" | "reviewing" the moment the corresponding
        piece of work STARTS. It belongs on the interface for the same reason
        `extract_prefills.on_batch` does: "what is happening right now" is a
        property of the operation, not of who performs it. It is advisory in
        one direction only — a caller may never infer that a stage will
        arrive, or in what order, or at all (a provider that answers without
        staged work, like the stub, honestly reports nothing), but a stage
        that DOES arrive means that work is genuinely in flight. Never a
        canned sequence, never on a timer. Implementations must ensure a
        raising callback cannot cost the submitter their turn."""
        raise NotImplementedError

    @abstractmethod
    def team_interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        team_context: dict,
        memory: dict | None = None,
        current_requirements: list | None = None,
        current_answer: dict | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict:
        """One live chat turn during Round 2 — governance TEAM questions,
        after routing has settled. Same return shape and same `memory`
        contract as `interview_turn`; the one addition is `team_context`,
        real (never invented) facts about which named teams are waiting on
        what, built by app.graph.submission_graph._team_context from data
        the routing engine already computed:
        {"byQuestion": {questionId: [{teamId, teamName, engagement,
        slaHours, riskTier, remaining}, ...]}, "teams": [...]}.

        A separate method rather than an optional argument on
        `interview_turn` on purpose — Round 1 (intake, this same interface's
        other call site) decides ROUTING and has no per-team facts to hand
        over yet; giving it a parameter it can never populate would be a
        lie about what the interface offers at that phase.

        `current_requirements`/`current_answer` are the CURRENT question's
        declared parts (app/question_bank.py `requirements_for`, [] if it has
        never been decomposed) and whatever is already on record for it (e.g.
        a partial doc-extraction result, or None). Both optional and default
        to "not decomposed" so every existing caller keeps working unchanged.
        When present, a returned match for the current question may carry a
        `coverage` field ({met, unmet, notes}) — see app/coverage.py — which
        the caller should thread onto `make_answer(..., coverage=...)` so a
        partial answer's status survives into the stored record.

        `on_stage` is the same optional progress hook `intake_interview_turn`
        takes, with the same contract — see that method's docstring."""
        raise NotImplementedError


class StubAIProvider(AIProvider):
    """
    Fully deterministic. Zero network calls. Zero external dependencies.
    Default provider (AI_PROVIDER=stub, or unset) — always what the test
    suite runs against (tests/conftest.py pins this regardless of a
    developer's local .env), so tests stay hermetic and free.

    - extract_prefills: always returns [] — no document is actually parsed,
      so every Round 1 / Round 2 question becomes a gap and is asked
      directly of the Submitter.
    - score_relevance: closed types (boolean/select/multiselect/number) get
      the same fixed, deterministic scores the real provider uses — no
      judgment call needed for either, so the stub and the real thing agree
      exactly there. Only text/date fall through to a heuristic: longer,
      more specific free text scores higher, boosted by keyword overlap
      with the question text.
    - frame_clarification: echoes the underlying question verbatim — no
      rewriting, no summarization.
    """

    def score_relevance(self, answer_value: Any, question_text: str = "", question_type: str = "text") -> float:
        from govhub.engine.ai.relevance import DETERMINISTIC_SCORE_BY_TYPE

        if answer_value is None:
            return 0.0
        fixed = DETERMINISTIC_SCORE_BY_TYPE.get(question_type)
        if fixed is not None:
            return fixed
        text = ", ".join(str(v) for v in answer_value) if isinstance(answer_value, list) else str(answer_value).strip()
        if not text:
            return 0.0
        length_score = min(len(text) / 80.0, 1.0)
        keyword_overlap = 0.0
        if question_text:
            q_words = {w.strip(".,?").lower() for w in question_text.split() if len(w) > 3}
            a_words = {w.strip(".,?").lower() for w in text.split() if len(w) > 3}
            if q_words:
                keyword_overlap = len(q_words & a_words) / len(q_words)
        score = 0.7 * length_score + 0.3 * keyword_overlap
        return round(min(max(score, 0.0), 1.0), 4)

    def extract_prefills(
        self,
        file_path: str,
        doc_type: str,
        question_bank: list[BankQuestion],
        document_text: str = "",
        filename: str = "",
        on_batch: Callable[[], None] | None = None,
    ) -> list[dict]:
        return []

    def match_artifacts(self, requirements: list[dict], documents: list[dict]) -> list[dict]:
        # Judging whether a deck IS the artifact a team asked for is not
        # something a heuristic can fake — filename keyword matching would
        # confidently mark a governance package complete on the strength of a
        # coincidence. Returning nothing means every artifact question is
        # asked directly, which is correct, just not clever.
        return []

    def extract_document_coverage(self, items: list[tuple[dict, list]], document_text: str) -> dict:
        # Same discipline as extract_prefills: no document is actually read,
        # so every part stays unmet and falls through to being asked
        # directly. The caller's merge loop already treats a missing entry
        # exactly like "found nothing this round" — returning {} needs no
        # special-casing anywhere downstream.
        return {}

    def frame_clarification(self, question_text: str) -> str:
        return question_text

    def evaluate_rubric(self, items: list[dict], context: dict) -> list[dict]:
        from govhub.engine.ai.rubric_stub import apply_stub_rule

        return [apply_stub_rule(item, context) for item in items]

    def summarize_submission(self, context: dict, request_type: str) -> str:
        answers_by_id = context.get("answersById") or {}
        if not answers_by_id:
            return "Nothing on record yet — connect an AI provider in Settings for a written analysis once there is."
        return (
            f"{request_type or 'This request'} — {len(answers_by_id)} field(s) on record. "
            "Connect an AI provider in Settings for a written analysis; the stub provider doesn't read free text."
        )

    def interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        memory: dict | None = None,
    ) -> dict:
        # No free-text understanding without a real model -- honest about
        # the limitation rather than silently doing nothing. The direct
        # chip/text-box answer path (unaffected by this) still works.
        return {
            "matches": [],
            "currentAnswered": False,
            "reply": "I can't read free text without a connected AI provider — please answer using the field below.",
            "scope": "on_task",
            "intent": "other",
            "probedQuestionIds": list((memory or {}).get("probedQuestionIds") or []),
            "clarifyRounds": dict((memory or {}).get("clarifyRounds") or {}),
            "situation": "",
            "draft": None,
            "action": "none",
            "actionQuestionId": None,
        }

    def intake_interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        routing_context: dict,
        memory: dict | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict:
        # `on_stage` is accepted and deliberately never called. There is no
        # reading, checking, writing or reviewing here — this answers from a
        # constant — and reporting stages for work that is not happening is
        # exactly the lie the whole progress feature exists to avoid.
        return {
            "matches": [],
            "currentAnswered": False,
            "reply": "I can't read free text without a connected AI provider — please answer using the field below.",
            "scope": "on_task",
            "intent": "other",
            "probedQuestionIds": list((memory or {}).get("probedQuestionIds") or []),
            "clarifyRounds": dict((memory or {}).get("clarifyRounds") or {}),
            "situation": "",
            "draft": None,
            "action": "none",
            "actionQuestionId": None,
        }

    def team_interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        team_context: dict,
        memory: dict | None = None,
        current_requirements: list | None = None,
        current_answer: dict | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict:
        # Accepted and never called — see intake_interview_turn just above.
        return {
            "matches": [],
            "currentAnswered": False,
            "reply": "I can't read free text without a connected AI provider — please answer using the field below.",
            "scope": "on_task",
            "intent": "other",
            "probedQuestionIds": list((memory or {}).get("probedQuestionIds") or []),
            "clarifyRounds": dict((memory or {}).get("clarifyRounds") or {}),
            "situation": "",
            "draft": None,
            "action": "none",
            "actionQuestionId": None,
        }


class ModelProvider(AIProvider):
    """Real model calls, through whichever provider is currently selected.

    One class rather than one per vendor: the transport differences live in
    `app/ai/llm.py`, and everything above that line — the prompts, the
    batching, the graphs, the fallbacks — is identical whoever answers.

    Every method degrades gracefully to the same deterministic behaviour the
    stub would give, on a network failure, a missing key or a refusal. A bad
    extraction run means "ask the submitter directly", never a crash.
    """

    def score_relevance(self, answer_value: Any, question_text: str = "", question_type: str = "text") -> float:
        from govhub.engine.ai.relevance import score_relevance_via_model

        try:
            return score_relevance_via_model(answer_value, question_text, question_type)
        except Exception:
            return StubAIProvider().score_relevance(answer_value, question_text, question_type)

    def suggest_request_title(self, document_text: str, filename: str = "") -> Optional[str]:
        from govhub.engine.ai.naming import suggest_request_title as suggest

        try:
            return suggest(document_text, filename)
        except Exception:
            return None

    def judge_document_relevance(self, document_text: str, filename: str) -> Optional[dict[str, Any]]:
        from govhub.engine.ai.doc_relevance import judge_document_relevance as judge

        try:
            return judge(document_text, filename)
        except Exception:
            # Same contract as the rest of this layer: a failure here means we
            # learned nothing about the document, never that it is wrong.
            return None

    def score_relevance_batch(self, items: list[dict[str, Any]]) -> dict[str, float]:
        """One judge call for the whole block, evidence included.

        The split below is the honest one. An answer that came WITH evidence is
        judged against that evidence whatever its type — a boolean read out of
        a document can be read wrong, and that is precisely what a reviewer
        needs the number to tell them. An answer with NO evidence and a closed
        type has nothing to measure: the submitter picked one of the published
        options deliberately, there is no vaguer or more specific way to have
        picked it, and inventing a number would be fabricating a signal rather
        than reporting one. Those keep their by-construction score.
        """
        from govhub.engine.ai.relevance import DETERMINISTIC_SCORE_BY_TYPE, _answer_text
        from govhub.engine.ai.relevance_graph import judge_batch

        scores: dict[str, float] = {}
        judged: list[dict[str, Any]] = []
        for it in items:
            has_evidence = bool((it.get("evidence") or "").strip())
            fixed = DETERMINISTIC_SCORE_BY_TYPE.get(it.get("questionType") or "text")
            if not has_evidence and fixed is not None:
                scores[it["ref"]] = fixed
            else:
                judged.append(it)

        if judged:
            try:
                verdicts = judge_batch(
                    [
                        {
                            "ref": it["ref"],
                            "question": it.get("questionText", ""),
                            "answer": _answer_text(it.get("value")),
                            "evidence": it.get("evidence") or "",
                        }
                        for it in judged
                    ]
                )
                scores.update({ref: verdict["score"] for ref, verdict in verdicts.items()})
            except Exception:
                # Same contract as everywhere else in this layer: a model
                # failure degrades to the deterministic answer, never a crash.
                stub = StubAIProvider()
                for it in judged:
                    scores[it["ref"]] = stub.score_relevance(
                        it.get("value"), it.get("questionText", ""), it.get("questionType", "text")
                    )
        return scores

    def extract_prefills(
        self,
        file_path: str,
        doc_type: str,
        question_bank: list[BankQuestion],
        document_text: str = "",
        filename: str = "",
        on_batch: Callable[[], None] | None = None,
    ) -> list[dict]:
        from pathlib import Path

        from govhub.engine.ai.extraction_graph import run_extraction

        if not question_bank:
            return []
        return run_extraction(
            file_path,
            doc_type,
            filename or Path(file_path).name,
            question_bank,
            document_text,
            on_batch=on_batch,
        )

    def match_artifacts(self, requirements: list[dict], documents: list[dict]) -> list[dict]:
        from govhub.engine.ai.artifact_graph import run_artifact_matching

        try:
            return run_artifact_matching(requirements, documents)
        except Exception:
            return []

    def extract_document_coverage(self, items: list[tuple[dict, list]], document_text: str) -> dict:
        from govhub.engine.ai import doc_extract
        from govhub.engine.ai.llm import chat_completion

        if not items:
            return {}
        try:
            found = doc_extract.extract_with_coverage(document_text, items, chat_completion=chat_completion)
            return doc_extract.verify_coverage(found, items, chat_completion=chat_completion)
        except Exception:
            # Same degrade-to-stub shape as team_interview_turn above: a
            # broken call must never surface as "everything is answered" —
            # it surfaces as "nothing new this round", which just means the
            # question keeps waiting rather than getting a wrong value.
            return StubAIProvider().extract_document_coverage(items, document_text)

    def frame_clarification(self, question_text: str) -> str:
        from govhub.engine.ai.relevance import frame_clarification_via_model

        try:
            return frame_clarification_via_model(question_text)
        except Exception:
            return question_text

    def evaluate_rubric(self, items: list[dict], context: dict) -> list[dict]:
        from govhub.engine.ai.scoring import evaluate_rubric_via_model

        try:
            return evaluate_rubric_via_model(items, context)
        except Exception:
            return StubAIProvider().evaluate_rubric(items, context)

    def summarize_submission(self, context: dict, request_type: str) -> str:
        from govhub.engine.ai.scoring import summarize_submission_via_model

        try:
            summary = summarize_submission_via_model(context, request_type)
            return summary or StubAIProvider().summarize_submission(context, request_type)
        except Exception:
            return StubAIProvider().summarize_submission(context, request_type)

    def interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        memory: dict | None = None,
    ) -> dict:
        from govhub.engine.ai.interview_graph import run_interview_turn

        mem = memory or {}
        if not pending_bank:
            return {
                "matches": [],
                "currentAnswered": False,
                "reply": "",
                "scope": "on_task",
                "intent": "other",
                "probedQuestionIds": list(mem.get("probedQuestionIds") or []),
                "clarifyRounds": dict(mem.get("clarifyRounds") or {}),
                "situation": "",
                "draft": None,
                "action": "none",
                "actionQuestionId": None,
            }
        try:
            return run_interview_turn(
                message,
                history,
                pending_bank,
                current_question_id,
                probed_question_ids=list(mem.get("probedQuestionIds") or []),
                digressions=int(mem.get("digressions") or 0),
                answered_summary=list(mem.get("answeredSummary") or []),
            )
        except Exception:
            return StubAIProvider().interview_turn(
                message, history, pending_bank, current_question_id, memory
            )

    def intake_interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        routing_context: dict,
        memory: dict | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict:
        from govhub.engine.ai.intake_interview_graph import run_intake_interview_turn

        mem = memory or {}
        if not pending_bank:
            # Nothing outstanding, so no graph runs and no stage is reported.
            # Silence is the honest answer here: there is no reading or
            # writing to watch, and a submitter shown one would be watching a
            # progress line for work that never started.
            return {
                "matches": [],
                "currentAnswered": False,
                "reply": "",
                "scope": "on_task",
                "intent": "other",
                "probedQuestionIds": list(mem.get("probedQuestionIds") or []),
                "clarifyRounds": dict(mem.get("clarifyRounds") or {}),
                "situation": "",
                "draft": None,
                "action": "none",
                "actionQuestionId": None,
            }
        try:
            return run_intake_interview_turn(
                message,
                history,
                pending_bank,
                current_question_id,
                routing_context,
                probed_question_ids=list(mem.get("probedQuestionIds") or []),
                digressions=int(mem.get("digressions") or 0),
                answered_summary=list(mem.get("answeredSummary") or []),
                clarify_rounds=dict(mem.get("clarifyRounds") or {}),
                on_stage=on_stage,
            )
        except Exception:
            # The degraded reply is not staged work, so the stub is handed the
            # hook and reports nothing with it. Whatever stage the failed run
            # last announced is stale from this moment; clearing it is the
            # caller's job (app.graph.submission_graph.node_chat_turn ends the
            # turn in a `finally`), because only the caller knows the turn is
            # over rather than merely degraded.
            return StubAIProvider().intake_interview_turn(
                message,
                history,
                pending_bank,
                current_question_id,
                routing_context,
                memory,
                on_stage=on_stage,
            )

    def team_interview_turn(
        self,
        message: str,
        history: list[dict[str, str]],
        pending_bank: list[BankQuestion],
        current_question_id: str | None,
        team_context: dict,
        memory: dict | None = None,
        current_requirements: list | None = None,
        current_answer: dict | None = None,
        on_stage: Callable[[str], None] | None = None,
    ) -> dict:
        from govhub.engine.ai.team_interview_graph import run_team_interview_turn

        mem = memory or {}
        if not pending_bank:
            # No graph runs, so no stage is reported — see the same
            # short-circuit in intake_interview_turn above.
            return {
                "matches": [],
                "currentAnswered": False,
                "reply": "",
                "scope": "on_task",
                "intent": "other",
                "probedQuestionIds": list(mem.get("probedQuestionIds") or []),
                "clarifyRounds": dict(mem.get("clarifyRounds") or {}),
                "situation": "",
                "draft": None,
                "action": "none",
                "actionQuestionId": None,
            }
        try:
            return run_team_interview_turn(
                message,
                history,
                pending_bank,
                current_question_id,
                team_context,
                probed_question_ids=list(mem.get("probedQuestionIds") or []),
                digressions=int(mem.get("digressions") or 0),
                answered_summary=list(mem.get("answeredSummary") or []),
                clarify_rounds=dict(mem.get("clarifyRounds") or {}),
                current_requirements=current_requirements,
                current_answer=current_answer,
                attempt_history=dict(mem.get("attemptHistory") or {}),
                on_stage=on_stage,
            )
        except Exception:
            # Degrading is not staged work — see intake_interview_turn above
            # for why clearing the stale stage belongs to the caller.
            return StubAIProvider().team_interview_turn(
                message,
                history,
                pending_bank,
                current_question_id,
                team_context,
                memory,
                on_stage=on_stage,
            )


_STUB = StubAIProvider()
_MODEL = ModelProvider()


def get_ai_provider() -> AIProvider:
    """Single seam every caller uses.

    Resolved per call rather than cached at import, because the settings panel
    can change provider mid-session — a provider fixed at startup would keep
    serving the old one until a restart, which is exactly the confusion a
    settings panel is supposed to remove.

    A selected-but-unconfigured provider falls back to the stub rather than
    raising. Losing extraction is a degraded interview; a 500 on every request
    is a dead app, and the settings panel that would fix it is unreachable.
    """
    from govhub.engine.ai import settings as ai_settings

    provider = ai_settings.current().provider
    if provider == "stub" or not ai_settings.is_configured(provider):
        return _STUB
    return _MODEL
