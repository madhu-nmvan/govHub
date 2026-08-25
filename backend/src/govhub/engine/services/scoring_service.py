"""Quality-of-Submission and Risk dials.

Two config-driven rubrics (app/seed/quality_rubric.json,
app/seed/risk_rubric.json — 10 items each, editable without touching this
file) evaluated against a submission's answers, then turned into a 0-100
score by fixed, auditable arithmetic that NEVER lives in the model prompt:

    points_possible = sum(weight_points[item.weight] for item in items)
    points_earned   = sum(credit_fraction(item.credit) * weight_points[item.weight])
    score           = 100 * points_earned / points_possible

`credit_fraction` is 1.0/0.0 for a binary item's yes/no, and 1.0/0.5/0.0 for
a graded item's full/partial/none. The model (or the stub) only ever
supplies the per-item credit and a rationale — see AIProvider.evaluate_rubric.

Risk score maps to a band from app/seed/scoring_config.json's `riskBands`,
UNLESS a `forcesHighIfYes` item scored "yes" — the four items the rubric
itself flags as an override (PII, PHI, human harm, consequential decisions)
force the High band regardless of the aggregate, exactly as specified: a
9/100 score dragged down by nine "no"s is still High if the tenth question
was PII = Yes.

Cached in memory per submission, keyed to a digest of the answers that fed
it — so re-opening the summary card doesn't re-spend a model call on
unchanged data, and a real edit invalidates it automatically. This is a
process-memory cache, not persisted; it resets on a backend restart. Good
enough for a demo; a real deployment would want this in the submissions
table instead.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from govhub.engine import schemas
from govhub.engine.ai_provider import get_ai_provider

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"
_QUALITY_RUBRIC: list[dict] = json.loads((SEED_DIR / "quality_rubric.json").read_text())
_RISK_RUBRIC: list[dict] = json.loads((SEED_DIR / "risk_rubric.json").read_text())
_CONFIG: dict = json.loads((SEED_DIR / "scoring_config.json").read_text())

WEIGHT_POINTS: dict[str, float] = _CONFIG["weightPoints"]
QUALITY_THRESHOLD: float = _CONFIG["qualityAcceptThreshold"]
RISK_BANDS: list[dict] = _CONFIG["riskBands"]

# credit -> fraction of that item's weight actually earned.
_BINARY_CREDIT = {"yes": 1.0, "no": 0.0}
_GRADED_CREDIT = {"full": 1.0, "partial": 0.5, "none": 0.0}

logger = logging.getLogger(__name__)

_cache: dict[str, tuple[str, schemas.SubmissionScores]] = {}


def _credit_fraction(credit: str) -> float:
    c = (credit or "").strip().lower()
    if c in _BINARY_CREDIT:
        return _BINARY_CREDIT[c]
    if c in _GRADED_CREDIT:
        return _GRADED_CREDIT[c]
    # An unrecognised credit value (a model that ignored the prompt's closed
    # vocabulary) fails closed — 0 credit — rather than crashing the score.
    return 0.0


def _score_items(rubric: list[dict], judged: list[dict]) -> list[schemas.RubricItemResult]:
    judged_by_id = {j["id"]: j for j in judged}
    results = []
    for item in rubric:
        j = judged_by_id.get(item["id"], {"credit": "no", "rationale": "Not evaluated."})
        weight_points = WEIGHT_POINTS[item["weight"]]
        fraction = _credit_fraction(j.get("credit", "no"))
        results.append(
            schemas.RubricItemResult(
                id=item["id"],
                text=item["text"],
                weight=item["weight"],
                pointsPossible=weight_points,
                pointsEarned=round(fraction * weight_points, 2),
                credit=j.get("credit", "no"),
                rationale=j.get("rationale", ""),
            )
        )
    return results


def _weighted_score(items: list[schemas.RubricItemResult]) -> float:
    possible = sum(it.pointsPossible for it in items)
    earned = sum(it.pointsEarned for it in items)
    if possible == 0:
        return 0.0
    return round(100 * earned / possible, 1)


def _risk_band(score: float, items: list[schemas.RubricItemResult], rubric: list[dict]) -> tuple[str, bool]:
    forced_ids = {r["id"] for r in rubric if r.get("forcesHighIfYes")}
    forced_high = any(it.id in forced_ids and it.credit == "yes" for it in items)
    if forced_high:
        return "high", True
    for band in RISK_BANDS:
        if band["min"] <= score <= band["max"]:
            return band["band"], False
    return "medium", False


def _answers_by_id(state: dict) -> dict[str, dict]:
    return {a["questionId"]: a for a in state.get("answers", [])}


def _digest(state: dict) -> str:
    payload = json.dumps(
        sorted((a["questionId"], str(a.get("value")), a.get("source")) for a in state.get("answers", [])),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def score_submission(
    submission_id: str,
    state: dict,
    force: bool = False,
    db: Any = None,
) -> schemas.SubmissionScores:
    """Quality and Risk for one submission.

    Two caches, checked in order: process memory, then the submissions row.
    Both are keyed to `_digest(state)` — a hash of the answers that fed the
    score — so an edit invalidates them automatically and neither can serve a
    stale number as a current one.

    `db` is optional. Without it this behaves exactly as it always did
    (memory only), which is what keeps the pure-function tests pure. With it,
    the score survives a restart and, more importantly, is not recomputed for
    every reviewer who opens a request another reviewer already scored — that
    was thirteen seconds of model time each, spent re-deriving a number that
    had not changed.
    """
    digest = _digest(state)
    cached = _cache.get(submission_id)
    if cached and cached[0] == digest and not force:
        result = cached[1]
        return result.model_copy(update={"fromCache": True})

    if db is not None and not force:
        persisted = _read_persisted(db, submission_id, digest)
        if persisted is not None:
            # Warm the process cache too, so the next read on this worker does
            # not go back to the database for something it just loaded.
            _cache[submission_id] = (digest, persisted)
            return persisted.model_copy(update={"fromCache": True})

    provider = get_ai_provider()
    answers_by_id = _answers_by_id(state)
    progress = state.get("progress") or {}
    documents = state.get("documents") or []
    context: dict[str, Any] = {
        "answersById": answers_by_id,
        "progress": progress,
        "hasDocuments": bool(documents),
        # Full extracted text, for the model path's real reading of "is this
        # thin / does this artifact actually match its claim" — the stub
        # path only ever checks presence (see rubric_stub.py), which is as
        # far as a heuristic can honestly go.
        "documents": [{"filename": d.get("filename"), "text": d.get("text") or ""} for d in documents],
    }

    quality_judged = provider.evaluate_rubric(_QUALITY_RUBRIC, context)
    risk_judged = provider.evaluate_rubric(_RISK_RUBRIC, context)

    quality_items = _score_items(_QUALITY_RUBRIC, quality_judged)
    risk_items = _score_items(_RISK_RUBRIC, risk_judged)

    quality_score = _weighted_score(quality_items)
    risk_score = _weighted_score(risk_items)
    risk_band, forced_high = _risk_band(risk_score, risk_items, _RISK_RUBRIC)

    request_type_answer = answers_by_id.get("request_type")
    request_type = str(request_type_answer["value"]) if request_type_answer else ""
    summary = provider.summarize_submission(context, request_type)

    accepted = quality_score >= QUALITY_THRESHOLD
    failing = [it.text for it in quality_items if _credit_fraction(it.credit) < 1.0] if not accepted else []

    result = schemas.SubmissionScores(
        submissionId=submission_id,
        summary=summary,
        quality=schemas.QualityScore(
            score=quality_score,
            threshold=QUALITY_THRESHOLD,
            accepted=accepted,
            failingItems=failing,
            items=quality_items,
        ),
        risk=schemas.RiskScore(score=risk_score, band=risk_band, forcedHigh=forced_high, items=risk_items),
        computedAt=datetime.now(timezone.utc),
        fromCache=False,
    )
    _cache[submission_id] = (digest, result)
    if db is not None:
        _write_persisted(db, submission_id, digest, result)
    return result


def _read_persisted(db: Any, submission_id: str, digest: str) -> schemas.SubmissionScores | None:
    """The stored score, but only if it was computed from these same answers."""
    from govhub.engine import models

    try:
        row = db.get(models.Submission, submission_id)
        if row is None or not row.scores_json or row.scores_digest != digest:
            return None
        return schemas.SubmissionScores.model_validate_json(row.scores_json)
    except Exception:
        # A cache is never worth failing a request over. A malformed or
        # schema-drifted row just means recompute, which is always correct.
        logger.warning("could not read persisted scores for %s; recomputing", submission_id, exc_info=True)
        return None


def _write_persisted(db: Any, submission_id: str, digest: str, result: schemas.SubmissionScores) -> None:
    from govhub.engine import models

    try:
        row = db.get(models.Submission, submission_id)
        if row is None:
            return
        row.scores_json = result.model_dump_json()
        row.scores_digest = digest
        db.commit()
    except Exception:
        logger.warning("could not persist scores for %s", submission_id, exc_info=True)
        db.rollback()
