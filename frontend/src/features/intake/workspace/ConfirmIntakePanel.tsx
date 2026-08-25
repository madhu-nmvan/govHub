import type { AgentState } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { AnswerLedger } from "@/features/intake/interview/AnswerLedger";
import { SubmissionSummary } from "@/features/intake/interview/SubmissionSummary";
import { ErrorBanner } from "@/shared/ui/Feedback";
import { IconCheck } from "@/shared/ui/icons";
import { plural } from "@/shared/lib/format";
import { BANK_BY_ID } from "@/shared/lib/questionBank.generated";
import { routingSummary } from "@/shared/lib/uiLanguage";

interface ConfirmIntakePanelProps {
  sessionId: string;
  state: AgentState;
  busy: boolean;
  confirming?: boolean;
  pendingQuestionId: string | null;
  errorMessage: string | null;
  onAnswer: (questionId: string, value: unknown) => void;
  onConfirm: (questionIds: string[]) => void;
}

/**
 * PRD phase 4 — the gate on machine-derived intake answers.
 *
 * This screen exists because the best path through the product was also the
 * one that skipped its only safeguard. Upload a charter, extraction answers
 * the intake bank, routing resolves all 23 teams, and the submitter landed in
 * round two having confirmed nothing: thirteen governance teams activated on a
 * model's reading of a deck. The PRD is explicit that "none of it counts
 * toward the record until I confirm it", and nothing implemented it.
 *
 * It reuses the intake ledger rows rather than inventing a third vocabulary
 * for "an answer with a source and a score" — these ARE the intake questions,
 * and a submitter who uploaded a document is seeing them for the first time.
 * The full intake map stays one click away on the rail's Intake step.
 *
 * The ask is a SET, not a sequence. There is no `currentQuestion` in this
 * phase (the server sends null) because asking eight already-answered
 * questions one at a time would be re-running the interview the document just
 * saved them from. Accept in bulk above a relevance score, or work down the list.
 *
 * Rejecting is real: it blanks the answer, which re-opens routing, which
 * drops the phase back to INTAKE and asks that question directly. The gate
 * can genuinely say no.
 */
export function ConfirmIntakePanel({
  sessionId,
  state,
  busy,
  confirming,
  pendingQuestionId,
  errorMessage,
  onAnswer,
  onConfirm,
}: ConfirmIntakePanelProps) {
  const intakeAnswers = state.answers.filter((a) => a.questionId in BANK_BY_ID);
  const pending = intakeAnswers.filter(isPrefill);

  // Least confident first: the answer most likely to be wrong is the one
  // worth a human's eye, and it decided the same routing as the rest.
  const sorted = [...pending].sort(
    (a, b) => (a.relevanceScore ?? 1) - (b.relevanceScore ?? 1),
  );

  // ONE column, not the intake interview's two.
  //
  // The intake layout puts the question map beside the question card, which
  // is right when the card is one question. Here the centre IS a list, and at
  // 1280px the map plus the list plus the routing board aside left the list
  // 320px wide with its buttons clipped. The map is not lost: the rail's
  // Intake step opens the full intake view, all 28 questions, whenever the
  // submitter wants it. What belongs beside this screen is the routing board
  // — what these answers DECIDED — and that is already the aside.
  return (
    <div className="cv">
      <div className="stage">
        <div className="cgate">
          {errorMessage && <ErrorBanner message={errorMessage} />}

          {/* What request is this, before anything else — a reviewer or a
              submitter returning to this later shouldn't have to read eight
              question cards to find out. */}
          <SubmissionSummary sessionId={sessionId} answers={state.answers} />

          <div className="cgate-head">
            <h2>
              {pending.length} {plural(pending.length, "answer")} pulled from your document
            </h2>
            <p>
              {routingSummary(state)} Check anything the assistant filled in
              before continuing.
            </p>
          </div>

          <div className="cgate-list">
            <span className="qmap-lbl">
              To confirm · least certain first
            </span>
            <AnswerLedger
              answers={sorted}
              busyQuestionId={pendingQuestionId}
              onSubmit={onAnswer}
              cardStyle="cards"
              documentNames={Object.fromEntries(
                state.documents.map((d) => [d.documentId, d.filename]),
              )}
            />
          </div>

          {/* One primary action, and it is honest about what it does: it
              accepts everything still outstanding. A submitter who has
              already worked down the list sees the count fall to match. */}
          <div className="cgate-foot">
            <button
              className="cgate-go"
              disabled={busy || confirming || pending.length === 0}
              onClick={() => onConfirm(pending.map((a) => a.questionId))}
            >
              <IconCheck size={12} />
              {confirming
                ? "Confirming…"
                : `Confirm ${pending.length} ${plural(pending.length, "answer")} and continue`}
            </button>
            <p className="cgate-note">
              Reject any of them and that question comes back to you directly —
              the question will return so you can answer it directly.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
