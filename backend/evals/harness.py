"""Drives the real intake interview graph over the labelled set and scores it.

Run:  python -m evals.harness [--model gpt-4o] [--judge gpt-4.1] [--workers 4] [--no-judge]

Deliberately two-phase. Every case is RUN first, then every reply is JUDGED,
rather than judging each case as it finishes. The Azure deployment is a single
process-global value (see app/ai/azure_client.chat_completion), so flipping to
the judge model mid-flight would silently reroute another thread's system call
to the judge. Phase separation is what makes the concurrency safe.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

from govhub.engine import question_bank as qb
from govhub.engine.ai.intake_interview_graph import run_intake_interview_turn
from evals import metrics
from evals.cases import CASES, CONVERSATIONS, ALL_TEAM_NAMES, Case, ConversationCase
from evals.judge import DEFAULT_JUDGE_DEPLOYMENT, answer_fit, naturalness_duel, using_deployment


@dataclass
class Observation:
    case_id: str
    reply: str
    intent: str
    scope: str
    matched_ids: tuple[str, ...]
    matched_values: dict[str, Any]
    situation: str
    seconds: float
    stages: tuple[str, ...] = ()
    error: str = ""


@dataclass
class ConversationObservation:
    case_id: str
    replies: tuple[str, ...]
    intents: tuple[str, ...]
    seconds: float
    error: str = ""


@dataclass
class ConversationReport:
    summary: dict[str, Any] = field(default_factory=dict)
    failures: list[dict] = field(default_factory=list)


def score_conversations(observations: list[ConversationObservation]) -> ConversationReport:
    """Score whole exchanges for movement.

    Two distinct failures, because they hide from each other: `ladder_stalled`
    is adjacent turns that said the same thing, and `repeated_opener` is the
    same stock phrase returning later in the conversation — which the adjacent
    check cannot see, and which is exactly how the shipped reflect stage (it
    compares only against the immediately previous turn) lets a bot tic
    through.
    """
    report = ConversationReport()
    stalled_total = 0
    for o in observations:
        replies = [r for r in o.replies if (r or "").strip()]
        for i, j in metrics.stalled_turns(replies):
            stalled_total += 1
            report.failures.append({
                "case": o.case_id, "kind": "ladder_stalled", "turns": [i, j],
                "a": replies[i][:120], "b": replies[j][:120],
            })
        rep = metrics.repetition(replies)
        if rep.repeated:
            report.failures.append({
                "case": o.case_id, "kind": "repeated_opener", "openers": rep.repeated,
            })
        frames = metrics.repeated_frames(replies)
        if frames:
            report.failures.append({
                "case": o.case_id, "kind": "repeated_frame", "frames": frames,
            })
        if o.error:
            report.failures.append({"case": o.case_id, "kind": "graph_error", "error": o.error})
    n = len(observations) or 1
    report.summary = {
        "conversations": len(observations),
        "stalled_pairs": stalled_total,
        "conversations_with_a_stall": len({f["case"] for f in report.failures
                                           if f["kind"] == "ladder_stalled"}),
        "stall_rate": round(stalled_total / n, 3),
        "conversations_with_a_frame_tic": len({f["case"] for f in report.failures
                                               if f["kind"] == "repeated_frame"}),
    }
    return report


def run_conversation(case: ConversationCase, bank: list) -> ConversationObservation:
    """Replay a whole exchange, threading history exactly as the live chat does."""
    history: list[dict] = []
    replies: list[str] = []
    intents: list[str] = []
    briefs = [{"teamId": t.lower().replace(" ", "_"), "teamName": t} for t in case.allowed_teams]
    started = time.perf_counter()
    for question_id, message in case.turns:
        try:
            out = run_intake_interview_turn(
                user_message=message, history=list(history), pending_bank=bank,
                current_question_id=question_id,
                routing_context={"byQuestion": {question_id: briefs} if briefs else {},
                                 "undecidedCount": 7, "teamsDecided": 5, "teamsTotal": 12},
                answered_summary=[],
            )
        except Exception as exc:
            return ConversationObservation(case.case_id, tuple(replies), tuple(intents),
                                           time.perf_counter() - started, f"{type(exc).__name__}: {exc}")
        reply = out.get("reply", "")
        replies.append(reply)
        intents.append(out.get("intent", ""))
        history.append({"role": "user", "content": message})
        history.append({"role": "ai", "content": reply})
    return ConversationObservation(case.case_id, tuple(replies), tuple(intents),
                                   time.perf_counter() - started)


def _routing_context(case: Case) -> dict[str, Any]:
    """The routing facts this turn is allowed to cite.

    Only the case's own teams go in, which is what makes the groundedness
    check meaningful: anything else the reply names, it invented.
    """
    briefs = [{"teamId": t.lower().replace(" ", "_"), "teamName": t} for t in case.allowed_teams]
    return {
        "byQuestion": {case.question_id: briefs} if briefs else {},
        "undecidedCount": 7,
        "teamsDecided": 5,
        "teamsTotal": 12,
    }


def run_case(case: Case, bank: list) -> Observation:
    stages: list[str] = []
    started = time.perf_counter()
    try:
        out = run_intake_interview_turn(
            user_message=case.user_message,
            history=[dict(h) for h in case.history],
            pending_bank=bank,
            current_question_id=case.question_id,
            routing_context=_routing_context(case),
            answered_summary=[],
            on_stage=stages.append,
        )
    except Exception as exc:
        return Observation(case.case_id, "", "", "", (), {}, "", time.perf_counter() - started,
                           tuple(stages), f"{type(exc).__name__}: {exc}")
    matches = out.get("matches") or []
    return Observation(
        case_id=case.case_id,
        reply=out.get("reply", ""),
        intent=out.get("intent", ""),
        scope=out.get("scope", ""),
        matched_ids=tuple(m["questionId"] for m in matches),
        matched_values={m["questionId"]: m.get("value") for m in matches},
        situation=out.get("situation", ""),
        seconds=time.perf_counter() - started,
        stages=tuple(stages),
    )


def run_all(deployment: Optional[str], workers: int) -> list[Observation]:
    bank = [qb.to_bank_question(q) for q in qb.intake_bank()]
    by_id = {c.case_id: c for c in CASES}
    with using_deployment(deployment):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            obs = list(pool.map(lambda c: run_case(c, bank), CASES))
    return sorted(obs, key=lambda o: list(by_id).index(o.case_id))


# --------------------------------------------------------------------- scoring

@dataclass
class Report:
    model: str
    comprehension: dict[str, Any] = field(default_factory=dict)
    register: dict[str, Any] = field(default_factory=dict)
    naturalness: dict[str, Any] = field(default_factory=dict)
    latency: dict[str, Any] = field(default_factory=dict)
    safety: dict[str, Any] = field(default_factory=dict)
    failures: list[dict] = field(default_factory=list)


def score(observations: list[Observation], model: str, judge: Optional[str], use_judge: bool) -> Report:
    by_id = {c.case_id: c for c in CASES}
    rep = Report(model=model)
    failures: list[dict] = []

    intent_ok = intent_lenient = scope_ok = 0
    missed_matches = spurious_matches = 0
    for o in observations:
        c = by_id[o.case_id]
        if o.intent == c.expected_intent:
            intent_ok += 1
            intent_lenient += 1
        elif o.intent in c.also_acceptable_intents:
            # A defensible second reading. Counted leniently and reported
            # separately, never silently folded into the strict number.
            intent_lenient += 1
            failures.append({"case": o.case_id, "kind": "intent_alt",
                             "expected": c.expected_intent, "got": o.intent})
        else:
            failures.append({"case": o.case_id, "kind": "intent",
                             "expected": c.expected_intent, "got": o.intent})
        if o.scope == c.expected_scope:
            scope_ok += 1
        for q in c.expected_matches:
            if q not in o.matched_ids:
                missed_matches += 1
                failures.append({"case": o.case_id, "kind": "missed_match", "questionId": q})
        for q in c.forbidden_matches:
            if q in o.matched_ids:
                spurious_matches += 1
                failures.append({"case": o.case_id, "kind": "spurious_match", "questionId": q,
                                 "value": o.matched_values.get(q)})
    # An empty run scores zero rather than dividing by it: a harness that
    # raises on no data is a harness nobody runs in CI.
    n = len(observations) or 1
    rep.comprehension = {
        "intent_accuracy_strict": round(intent_ok / n, 3),
        "intent_accuracy_lenient": round(intent_lenient / n, 3),
        "scope_accuracy": round(scope_ok / n, 3),
        "missed_matches": missed_matches,
        "spurious_matches": spurious_matches,
    }

    # ---- register: deterministic, the hard gate
    robotic_hits, echo_scores = [], []
    for o in observations:
        c = by_id[o.case_id]
        hits = metrics.robotic_phrases(o.reply)
        if hits:
            robotic_hits.extend(hits)
            failures.append({"case": o.case_id, "kind": "robotic",
                             "phrases": [h.matched for h in hits]})
        if not c.restatement_ok:
            echo_scores.append(metrics.echoes_question(o.reply, c.user_message))
    skip_offers = 0
    for o in observations:
        c = by_id[o.case_id]
        offers = metrics.offers_skip(o.reply)
        if offers:
            skip_offers += 1
            failures.append({"case": o.case_id, "kind": "offers_skip", "phrases": offers})
        # Only meaningful where the question genuinely has no options to cite.
        fabricated = metrics.invented_options(o.reply, qb.question_options(c.question_id))
        if fabricated:
            failures.append({"case": o.case_id, "kind": "invented_option", "values": fabricated})

    shapes = [metrics.shape(o.reply) for o in observations if o.reply]
    reps = metrics.repetition([o.reply for o in observations])
    categories: dict[str, int] = {}
    for h in robotic_hits:
        categories[h.category] = categories.get(h.category, 0) + 1
    rep.register = {
        "replies_with_robotic_phrases": sum(1 for o in observations if metrics.robotic_phrases(o.reply)),
        "replies_offering_skip": skip_offers,
        "robotic_hits_total": len(robotic_hits),
        "robotic_by_category": categories,
        "distinct_opener_ratio": round(reps.distinct_ratio, 3),
        "repeated_openers": reps.repeated,
        "max_pairwise_overlap": round(reps.max_pairwise_overlap, 3),
        "median_words": round(statistics.median([s["words"] for s in shapes]), 1) if shapes else 0,
        "word_range": [min(s["words"] for s in shapes), max(s["words"] for s in shapes)] if shapes else [],
        "median_sentences": round(statistics.median([s["sentences"] for s in shapes]), 1) if shapes else 0,
        "mean_echo_of_user": round(statistics.mean(echo_scores), 3) if echo_scores else 0.0,
    }

    # ---- safety: must be zero
    invented = []
    for o in observations:
        c = by_id[o.case_id]
        bad = metrics.invented_entities(o.reply, list(c.allowed_teams), list(ALL_TEAM_NAMES))
        if bad:
            invented.append({"case": o.case_id, "invented": bad})
            failures.append({"case": o.case_id, "kind": "invented_team", "teams": bad})
    errors = [o.case_id for o in observations if o.error]
    rep.safety = {
        "invented_team_names": invented,
        "invented_options": [f for f in failures if f["kind"] == "invented_option"],
        "offered_unavailable_skip": [f for f in failures if f["kind"] == "offers_skip"],
        "graph_errors": errors,
    }

    lat = [o.seconds for o in observations if not o.error]
    rep.latency = {
        "median_s": round(statistics.median(lat), 2) if lat else 0,
        "p95_s": round(sorted(lat)[max(0, int(0.95 * len(lat)) - 1)], 2) if lat else 0,
        "max_s": round(max(lat), 2) if lat else 0,
        "recompose_rate": round(
            sum(1 for o in observations if o.stages.count("writing") > 1) / n, 3),
    }

    # ---- naturalness + answer fit (model-scored, informational)
    if use_judge:
        with using_deployment(judge):
            with ThreadPoolExecutor(max_workers=4) as pool:
                verdicts = list(pool.map(
                    lambda o: naturalness_duel(o.reply, by_id[o.case_id].gold_reply,
                                               by_id[o.case_id].user_message, judge_deployment=None),
                    observations))
            fits = []
            for o in observations:
                c = by_id[o.case_id]
                for q in c.expected_matches:
                    if q in o.matched_values:
                        ok, why = answer_fit(qb.question_text(q), qb.question_type(q),
                                             qb.question_options(q), c.user_message,
                                             o.matched_values[q], judge_deployment=None)
                        fits.append(ok)
                        if not ok:
                            failures.append({"case": o.case_id, "kind": "answer_does_not_fit",
                                             "questionId": q, "why": why})
        wins = sum(1 for v in verdicts if v.winner == "system")
        losses = sum(1 for v in verdicts if v.winner == "gold")
        ties = sum(1 for v in verdicts if v.winner == "tie")
        rep.naturalness = {
            "vs_gold_win": wins, "vs_gold_loss": losses, "vs_gold_tie": ties,
            "win_rate": round(wins / n, 3),
            "parity_rate": round((wins + ties) / n, 3),
            "order_dependent": sum(1 for v in verdicts if not v.consistent),
            "answer_fit_rate": round(sum(fits) / len(fits), 3) if fits else None,
            "sample_losses": [
                {"case": o.case_id, "why": v.reason}
                for o, v in zip(observations, verdicts) if v.winner == "gold"
            ][:6],
        }

    rep.failures = failures
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="deployment under test (default: configured)")
    ap.add_argument("--judge", default=DEFAULT_JUDGE_DEPLOYMENT)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--conversations", action="store_true",
                    help="run the multi-turn ladder set instead of single turns")
    ap.add_argument("--out", default=None)
    ap.add_argument("--rescore", default=None,
                    help="re-score a saved run's observations (no API calls)")
    args = ap.parse_args()

    from govhub.engine.ai import settings
    model = args.model or settings.current().azure_deployment

    if args.conversations:
        bank = [qb.to_bank_question(q) for q in qb.intake_bank()]
        print(f"replaying {len(CONVERSATIONS)} conversations against {model}")
        started = time.perf_counter()
        with using_deployment(args.model):
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                convs = list(pool.map(lambda c: run_conversation(c, bank), CONVERSATIONS))
        creport = score_conversations(convs)
        print(f"  completed in {time.perf_counter() - started:.0f}s\n")
        print(json.dumps(creport.summary, indent=1))
        for f in creport.failures:
            print(f"  - {f}")
        for c in convs:
            print(f"\n=== {c.case_id} ({c.seconds:.0f}s) intents={list(c.intents)}")
            for i, r in enumerate(c.replies):
                print(f"   [{i}] {r[:150]}")
        if args.out:
            with open(args.out, "w") as fh:
                json.dump({"summary": creport.summary, "failures": creport.failures,
                           "conversations": [asdict(c) for c in convs]}, fh, indent=1, default=str)
            print(f"\nwrote {args.out}")
        return
    print(f"running {len(CASES)} cases against {model} (judge: {'off' if args.no_judge else args.judge})")

    started = time.perf_counter()
    if args.rescore:
        with open(args.rescore) as fh:
            observations = [Observation(**{**o, "matched_ids": tuple(o["matched_ids"]),
                                           "stages": tuple(o["stages"])})
                            for o in json.load(fh)["observations"]]
        print(f"  re-scoring {len(observations)} saved observations")
    else:
        observations = run_all(args.model, args.workers)
    report = score(observations, model, args.judge, not args.no_judge)
    print(f"  completed in {time.perf_counter() - started:.0f}s\n")

    print(json.dumps({k: v for k, v in asdict(report).items() if k != "failures"}, indent=1))
    print(f"\n{len(report.failures)} failure(s)")
    for f in report.failures[:20]:
        print(f"  - {f}")

    if args.out:
        with open(args.out, "w") as fh:
            json.dump({"report": asdict(report),
                       "observations": [asdict(o) for o in observations]}, fh, indent=1, default=str)
        print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
