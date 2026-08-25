"""Breaking a question into the distinct things it actually asks for.

Most questions in this bank are not one fact — "Who will be performing the
offshore work? Identify if the offshore work will be performed by third party
vendor, Carelon Global Solution (CGS), or both" is two: WHO, and WHICH kind of
arrangement. A submitter answering "Carelon only" has genuinely answered the
first part and said nothing about the second, and the current app has no way
to represent that: an answer is either recorded or it is not.

This module does the decomposition — one question in, 1-3 `Requirement`s out
(see app/coverage.py for what a Requirement is and why it exists). It is a
single batched model call, run OFFLINE and once per question, not on every
turn: the output is meant to be generated, reviewed, and committed as data —
the same discipline already used for `conversationalText` — never regenerated
live, because a question that gets split into different parts on different
runs is not a decomposition anyone can audit.

SCOPED IDS FOR NOW. Requirement ids minted here are prefixed with the
question's own id (`oagc_q018_svr__name`), not drawn from a shared vocabulary.
Sharing ids across questions — the mechanism that lets one answer satisfy many
questions at once — is a deliberate later step (see the module docstring on
app/coverage.py). Doing it in the same pass that invents the parts would let
every question mint its own name for "email address" and nothing would ever
overlap; getting sharing right needs the full set clustered and reviewed
together, not decided one question at a time.
"""
from __future__ import annotations

import json
import re
from typing import Any

from govhub.engine.coverage import Requirement

_SYSTEM_PROMPT = """You are breaking governance questions into the distinct pieces of information
each one actually asks for. Most of these questions bundle two or three separate asks into one
sentence, written by someone filling in a spreadsheet, not a person having a conversation.

For EACH question, list the SEPARATE things a complete answer would need to cover. Rules:

- A question with one clear ask gets exactly one part. Do not invent a split that is not there —
  "Business Owner Name" is one thing, not two.
- Watch for MORE THAN ONE splitting pattern, not just enumerated lists:
    * "Identify if X, Y, or Z" -> one part per option group. "Who will be performing the offshore
      work? Identify if the offshore work will be performed by third party vendor, Carelon Global
      Solution (CGS), or both" is TWO parts: who is doing it, and which of vendor/CGS/both.
    * "clearly distinguishing between A and B" / "separate A from B" -> that IS a second part in
      its own right, even though the sentence never uses the word "and" between two nouns.
      "Describe the work performed offshore, clearly distinguishing between pre-production and
      production activities" is TWO parts: what the offshore work actually is, AND where the
      pre-production/production line falls — because someone can answer the first completely and
      say nothing at all about the second, and a submitter who has only done that should be told
      specifically what is still missing, not asked the whole question again.
    * A parenthetical example list attached to one of two clauses ("(e.g., development,
      pre-production support...)") belongs to whichever clause it illustrates — it is not a
      reason to invent a third part.
  If you are only checking for the word "or" between nouns, you will miss real splits. Read for
  whether a submitter could truthfully answer ONE part while leaving the other completely blank —
  if yes, it is two parts, however the sentence is punctuated.
- Never more than 3 parts. If a question genuinely has more moving pieces than that, group the
  smaller ones together rather than fragmenting further — 3 broad parts beat 5 narrow ones.
- Each part gets a short label written as what it needs, e.g. "who performs the work",
  "an email address", "the pre-production vs production split". This is spoken back to a
  submitter later ("I still need — the pre-production vs production split"), so write it that way.
- Each part gets a `shape` when the kind of value is knowable in advance, else null:
  "email" | "date" | "number" | "boolean" | "person_name" — use person_name only for a field that
  wants a human being's name specifically (not a company, product or system name). Leave shape null
  for anything that needs a real sentence to answer (descriptions, explanations, lists of items).

Respond with STRICT JSON only:
{"questions": [{"questionId": "...", "parts": [{"label": "...", "shape": "email"|"date"|"number"|"boolean"|"person_name"|null}]}]}"""


def _slug(label: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return s[:40] or "part"


def _build_prompt(questions: list[dict]) -> str:
    return "QUESTIONS:\n" + json.dumps(
        [{"questionId": q["questionId"], "text": q["text"], "type": q.get("type")} for q in questions],
        indent=2,
    )


def decompose_batch(questions: list[dict], *, chat_completion) -> dict[str, list[Requirement]]:
    """One batched call, question texts in, `{questionId: [Requirement, ...]}` out.

    `questions` items need only `questionId`, `text`, and optionally `type`.
    Any question the model fails to return, or returns malformed, gets a
    single fallback requirement built from its own text rather than being
    silently dropped — a question with no requirements would never be asked
    about at all under the coverage model, which is a worse failure than one
    the fallback part is inevitably coarse.
    """
    by_id = {q["questionId"]: q for q in questions}
    out: dict[str, list[Requirement]] = {}

    try:
        raw = chat_completion(_SYSTEM_PROMPT, _build_prompt(questions), json_mode=True, temperature=0.0, max_tokens=4000, thinking="high")
        parsed = json.loads(raw)
        rows = {str(item.get("questionId")): item for item in parsed.get("questions", [])}
    except Exception:
        rows = {}

    for qid, q in by_id.items():
        row = rows.get(qid)
        parts = (row or {}).get("parts") or []
        if not parts:
            out[qid] = [Requirement(id=f"{qid}__whole", label=q["text"])]
            continue
        reqs = []
        seen_slugs: set[str] = set()
        for part in parts[:3]:
            label = str(part.get("label") or "").strip()
            if not label:
                continue
            slug = _slug(label)
            while slug in seen_slugs:
                slug = slug + "_"
            seen_slugs.add(slug)
            shape = part.get("shape")
            shape = shape if shape in ("email", "date", "number", "boolean", "person_name") else None
            reqs.append(Requirement(id=f"{qid}__{slug}", label=label, shape=shape))
        out[qid] = reqs or [Requirement(id=f"{qid}__whole", label=q["text"])]

    return out
