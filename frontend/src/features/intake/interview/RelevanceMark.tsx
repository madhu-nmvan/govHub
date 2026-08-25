import { relevanceKind, relevanceTier } from "@/shared/lib/format";
import type { Answer } from "@/shared/api/types";
import { BANK_BY_ID } from "@/shared/lib/questionBank.generated";

/**
 * How well an answer actually answered its question, under the answer itself.
 *
 * A BADGE was the obvious choice and the wrong one. Intake runs to ~90 turns;
 * ninety coloured pills down a transcript is noise, and the eye stops reading
 * them by the tenth. This is a hairline that draws itself under the answer —
 * invisible until you look at it, precise when you do.
 *
 * The two states are deliberately not the same shape. A judged answer gets a
 * solid fill and a dot that settles at its value. An answer scored by TYPE
 * gets a dotted track and no fill at all, because there is no measurement to
 * draw: 74% of intake is boolean/select, every one of those constants is >=
 * 0.85, and `relevanceTier` would paint all of them a confident green. Drawing
 * them identically would be inventing a signal, which is the one thing this
 * mark exists not to do.
 */
export function RelevanceMark({ answer }: { answer: Answer }) {
  const type = BANK_BY_ID[answer.questionId]?.type ?? null;
  const kind = relevanceKind(answer.relevanceScore, type, {
    documentIds: answer.documentIds,
    source: answer.source,
  });
  if (kind === "none") return null;

  // In flight. The score is a sentinel until the server replies, so there is
  // no number to draw — an empty track that breathes says "still working"
  // without the mark popping into existence from nothing a moment later.
  if (kind === "pending") {
    return (
      <span className="relevance-mark is-pending" title="Saving — scoring this answer…">
        <span className="relevance-track" aria-hidden="true" />
        <span className="relevance-value">saving…</span>
      </span>
    );
  }

  // Fixed-by-type answers show their number too. The score IS what the record
  // carries and hiding it made the mark look broken next to the judged ones.
  // The distinction moves to colour instead: a judged score is tier-coloured,
  // a type constant is neutral grey, and the tooltip says which it is. The
  // number is never invented — it is the value stored against the answer.
  const score = answer.relevanceScore as number;
  const pct = Math.round(score * 100);

  if (kind === "fixed") {
    return (
      <span
        className="relevance-mark is-fixed"
        style={{ ["--relevance" as string]: `${pct}%` }}
        title={`${pct}% — the standard score for a fixed-choice question. You picked one of the published options, so there is no vaguer or more specific way to have answered and nothing was judged.`}
      >
        <span className="relevance-track" aria-hidden="true">
          <span className="relevance-fill">
            <span className="relevance-dot" />
          </span>
        </span>
        <span className="relevance-value">{pct}%</span>
      </span>
    );
  }

  const tier = relevanceTier(score);
  return (
    <span
      className={`relevance-mark is-judged relevance-${tier}`}
      style={{ ["--relevance" as string]: `${Math.round(score * 100)}%` }}
      title={`${pct}% — judged against what you wrote${
        answer.documentIds?.length ? " and the document it came from" : ""
      }.`}
    >
      <span className="relevance-track" aria-hidden="true">
        <span className="relevance-fill">
          <span className="relevance-dot" />
        </span>
      </span>
      <span className="relevance-value">{pct}%</span>
    </span>
  );
}
