import { useId, useState } from "react";
import type { Answer } from "@/shared/api/types";
import { coveragePartsLabel, formatRelevancePct, isPartialCoverage, relevanceExplain, SOURCE_BADGE } from "@/shared/lib/format";
import { AnswerCitation } from "@/features/intake/interview/AnswerCitation";

/** Flip to true to bring the "Why this answer" block back. */
const SHOW_WHY_THIS_ANSWER = false;

/**
 * One shared presentation for machine-filled answers in every submitter form.
 *
 * The evidence is COLLAPSED behind the relevance score, and the score is the
 * control that opens it. Two reasons that pairing is the right one:
 *
 * - It answers the question the number provokes. "Relevance score 20%" invites
 *   "based on what?", and the quote it was scored against is the answer, so
 *   putting them anywhere but together makes the reader hunt.
 * - It keeps a long questionnaire readable. Forty autofilled answers each
 *   printing a paragraph of quoted deck turned the form into a wall of grey
 *   text with the actual answers buried in it.
 *
 * Answers with no recorded evidence render the score as plain text rather than
 * a dead button — a control that expands to nothing teaches people the control
 * is broken.
 */
export function AutofillDetails({ answer }: { answer: Answer }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const badge = SOURCE_BADGE[answer.source];
  const hasScore = answer.relevanceScore !== null && answer.relevanceScore !== undefined;
  const explanation = hasScore
    ? relevanceExplain(answer.relevanceScore as number)
    : "This answer was suggested from information already on record for this request.";
  const partial = isPartialCoverage(answer.coverage);
  const evidence = answer.provenance?.startsWith("document:") ? answer.provenance : null;

  return (
    <aside className="team-autofill-detail" aria-label="Autofilled answer details">
      <div className="autofill-summary">
        <span className={`bd ${badge?.className ?? ""}`}><i className="dot" />{badge?.label ?? "Autofilled"}</span>
        {hasScore && (
          evidence ? (
            <button
              type="button"
              className="autofill-score-toggle"
              aria-expanded={open}
              aria-controls={panelId}
              title={`${relevanceExplain(answer.relevanceScore as number)} — ${open ? "hide" : "show"} the evidence`}
              onClick={() => setOpen((value) => !value)}
            >
              <strong>Relevance score {formatRelevancePct(answer.relevanceScore as number)}</strong>
              <span className="autofill-score-caret" aria-hidden="true">{open ? "▴" : "▾"}</span>
            </button>
          ) : (
            <strong title={explanation}>Relevance score {formatRelevancePct(answer.relevanceScore as number)}</strong>
          )
        )}
        {partial && (
          <span className="bd d-chk" title={`${coveragePartsLabel(answer.coverage!)} — the chat will follow up for the rest.`}>
            <i className="dot" />Partial
          </span>
        )}
      </div>
      {evidence && open && (
        <div id={panelId} className="autofill-evidence">
          <AnswerCitation provenance={evidence} showSource={false} />
        </div>
      )}
      {/* "Why this answer" is hidden for now, NOT deleted — the evidence above
          already carries the real justification, and this block falls back to
          a generic sentence whenever provenance is a document citation.
          Restore by removing this guard when there is something specific to
          say here. */}
      {SHOW_WHY_THIS_ANSWER && (
        <div className="autofill-why">
          <small>Why this answer</small>
          <p>{answer.provenance && !answer.provenance.startsWith("document:") ? answer.provenance : explanation}</p>
        </div>
      )}
    </aside>
  );
}
