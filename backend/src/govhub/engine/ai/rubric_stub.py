"""Deterministic rubric evaluation — the stub provider's half of
`AIProvider.evaluate_rubric`.

Real judgment (does this narrative describe human harm? is this artifact
specific enough?) needs a model; the stub can't fake that any more than it
can read free text elsewhere in this app (see StubAIProvider.interview_turn).
What it CAN do honestly is check the handful of rubric items that already
map onto a structured answer this app already collected — a `stubRule` in
the rubric config names which field and how — and for everything else,
default to the LOWEST credit with a rationale that says so plainly, rather
than inventing a confident-looking "No" a model never actually reasoned
about. Connecting a provider is what turns this from "a placeholder anyone
can predict" into a real evaluation.

Every item also carries its own `scale` ("binary" -> yes/no, "graded" ->
full/partial/none — see app/seed/*_rubric.json) because the SAME underlying
signal ("is this field answered?") is a different credit vocabulary
depending which rubric asked: risk's items are all yes/no questions,
quality's are all full/partial/none. Getting this wrong doesn't crash
anything (both vocabularies happen to share "yes"/"full" as their top value
in scoring_service's arithmetic), but it DOES put the wrong word in front of
a reviewer reading the breakdown — a graded item showing credit "yes"
instead of "full" is a real, visible inconsistency, not a rounding error.
"""
from __future__ import annotations

from typing import Any

_POSITIVE = {"binary": "yes", "graded": "full"}
_NEGATIVE = {"binary": "no", "graded": "none"}


def _is_blank(value: Any) -> bool:
    if value is None or value == "":
        return True
    if isinstance(value, list):
        return len(value) == 0
    return False


def apply_stub_rule(item: dict, context: dict) -> dict:
    rule = item.get("stubRule") or {"type": "default", "credit": "no"}
    scale = item.get("scale", "binary")
    positive, negative = _POSITIVE[scale], _NEGATIVE[scale]
    answers_by_id: dict[str, dict] = context.get("answersById", {})
    rtype = rule.get("type")

    if rtype == "boolean_eq":
        answer = answers_by_id.get(rule["field"])
        value = answer.get("value") if answer else None
        matched = value == rule.get("value")
        credit = (positive if matched else negative) if answer is not None else negative
        why = (
            f"{rule['field']} = {value!r}, which {'matches' if matched else 'does not match'} the trigger condition."
            if answer is not None
            else f"{rule['field']} has not been answered yet — defaulting to the lowest credit."
        )
        return {"id": item["id"], "credit": credit, "rationale": why}

    if rtype == "list_nonempty":
        answer = answers_by_id.get(rule["field"])
        value = answer.get("value") if answer else None
        has_value = not _is_blank(value)
        credit = positive if has_value else negative
        why = (
            f"{rule['field']} = {value!r}."
            if has_value
            else f"{rule['field']} has not been answered yet — defaulting to the lowest credit."
        )
        return {"id": item["id"], "credit": credit, "rationale": why}

    if rtype == "answered":
        answer = answers_by_id.get(rule["field"])
        has_value = answer is not None and not _is_blank(answer.get("value"))
        credit = positive if has_value else negative
        why = f"{rule['field']} is {'answered' if has_value else 'not yet answered'}."
        return {"id": item["id"], "credit": credit, "rationale": why}

    if rtype == "progress_ratio":
        progress = context.get("progress") or {}
        asked = progress.get("asked", 0)
        remaining = progress.get("remaining", 0)
        total = asked + remaining
        ratio = (asked / total) if total else 0.0
        credit = "full" if ratio >= 0.8 else "partial" if ratio >= 0.4 else "none"
        return {
            "id": item["id"],
            "credit": credit,
            "rationale": f"{asked} of {total} questions on record answered so far ({round(ratio * 100)}%).",
        }

    if rtype == "documents_present":
        has_docs = bool(context.get("hasDocuments"))
        credit = positive if has_docs else negative
        return {
            "id": item["id"],
            "credit": credit,
            "rationale": "A document is attached to this request." if has_docs else "No document is attached yet.",
        }

    # "default" — the rubric's own stated fallback (used for anything the
    # stub genuinely has no structured signal for at all), or the bare
    # fallback if the config omits one. `credit` in config is always written
    # in the item's own vocabulary already (e.g. "partial" for a graded
    # item), so it passes through unchanged rather than through positive/negative.
    credit = rule.get("credit", negative)
    return {
        "id": item["id"],
        "credit": credit,
        "rationale": "No connected AI provider to judge this item — defaulting conservatively. Connect one in Settings for a real read.",
    }
