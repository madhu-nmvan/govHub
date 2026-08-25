import { useRef } from "react";
import type { AgentState, Answer } from "@/shared/api/types";
import { plural } from "@/shared/lib/format";
import { useFlip } from "@/shared/lib/flip";
import { BANK_BY_ID, INTAKE_BANK } from "@/shared/lib/questionBank.generated";
import { Tooltip } from "@/shared/ui/Tooltip";
import { LedgerRow } from "@/features/intake/interview/AnswerLedger";
import { routingSummary } from "@/shared/lib/uiLanguage";

interface IntakeRecapProps {
  state: AgentState;
  busyQuestionId?: string | null;
  onAnswer: (questionId: string, value: unknown) => void;
}

/**
 * The intake round, still readable once you are past it.
 *
 * Round two replaces the intake column wholesale with TeamQuestionMap, so from
 * the moment routing settles there was NO path back to what you said in round
 * one — the eight answers that chose your eighteen teams became invisible at
 * exactly the point you started living with their consequences. The final
 * review screen does list them, but flat and mixed in with 127 team answers,
 * which is not the same as being able to check one thing mid-interview.
 *
 * These answers are still live, not an archive. `derive` recomputes routing
 * from the whole answer set on every pass and explicitly handles a revision
 * changing the triggered set, so editing here genuinely re-routes — which is
 * why the rows are the same editable LedgerRow used everywhere else rather
 * than a read-only transcript, and why the consequence is stated up front
 * instead of discovered afterwards.
 *
 * "Teams activated" in the rail is a different claim and both are true: no
 * question you have LEFT to answer can change the team set. One you already
 * answered still can.
 */
export function IntakeRecap({ state, busyQuestionId, onAnswer }: IntakeRecapProps) {
  const ref = useRef<HTMLDivElement>(null);
  useFlip(ref);

  const documentNames = Object.fromEntries(
    (state.documents ?? []).map((d) => [d.documentId, d.filename]),
  );

  // Identified against the intake bank rather than by excluding team question
  // ids. Both work today, but only this one keeps working if a team ever
  // re-asks an intake question under its own id — the exclusion would then
  // silently drop a genuine intake answer out of this view.
  const intakeAnswers: Answer[] = state.answers
    .filter((a) => a.questionId in BANK_BY_ID)
    .sort((a, b) => (a.relevanceScore ?? 1) - (b.relevanceScore ?? 1));

  const answeredIds = new Set(intakeAnswers.map((a) => a.questionId));

  const unanswered = INTAKE_BANK.filter((q) => !answeredIds.has(q.questionId));


  return (
    <nav className="qmap" aria-label="What you answered during intake" ref={ref}>
      <div className="qmap-scroll">
        <div className="intake-recap-head">
          <p>
            These {intakeAnswers.length} {plural(intakeAnswers.length, "answer")} helped choose
            the review teams. {routingSummary(state)}
          </p>
          <p className="sub">
            Changing an answer checks the team selection again. A team may be added or removed,
            along with questions only that team needs.
          </p>
        </div>

        {intakeAnswers.length > 0 && (
          <div className="qmap-sec done">
            <span className="qmap-lbl">Answered · least certain first</span>
            <div className="qmap-rows">
              {intakeAnswers.map((a) => (
                <LedgerRow
                  key={a.questionId}
                  answer={a}
                  busy={busyQuestionId === a.questionId}
                  onSubmit={onAnswer}
                  documentNames={documentNames}
                />
              ))}
            </div>
          </div>
        )}

        {unanswered.length > 0 && (
          <div className="qmap-sec">
            <span className="qmap-lbl">Never answered</span>
            <div className="qmap-rows">
              {unanswered.map((q) => (
                <Tooltip key={q.questionId} content={q.text} className="qmap-box">
                  <span className="qmap-txt">{q.text}</span>
                </Tooltip>
              ))}
            </div>
          </div>
        )}
      </div>
    </nav>
  );
}
