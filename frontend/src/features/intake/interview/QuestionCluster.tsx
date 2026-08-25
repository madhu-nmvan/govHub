import { useState } from "react";
import type { TeamQuestion } from "@/shared/api/types";
import { asAsked } from "@/shared/lib/conversational";
import { clusterLeadIn } from "@/shared/lib/cluster";
import { IconArrowUp } from "@/shared/ui/icons";

/**
 * Two or three related questions, asked in one turn.
 *
 * Distinct from FieldBlock, which renders a roster group as a labelled form
 * ("Business Owner: name, email, department"). These are real questions that
 * merely happen to be adjacent and quick, so they stay written as questions
 * with their own answer controls — the point is to stop making someone wait
 * three round trips for three yes/no answers, not to turn the interview back
 * into a form.
 *
 * Nothing submits until every question in the cluster has a value. Partial
 * submission was the obvious alternative and is worse: it would fire a write
 * per answer, each one re-deriving the pending bank, which could re-order or
 * retire the questions still on screen underneath the person answering them.
 */
export function QuestionCluster({
  questions,
  busy,
  onSubmit,
}: {
  questions: TeamQuestion[];
  busy?: boolean;
  onSubmit: (answers: Array<{ questionId: string; value: unknown }>) => void;
}) {
  const [values, setValues] = useState<Record<string, unknown>>({});
  const answeredAll = questions.every((q) => values[q.questionId] !== undefined);
  const lead = clusterLeadIn(questions.length);

  function pick(questionId: string, value: unknown) {
    setValues((v) => ({ ...v, [questionId]: value }));
  }

  return (
    <div className="qcluster">
      {lead && <div className="qcluster-lead">{lead}</div>}

      {questions.map((q, i) => (
        <div className="qcluster-q" key={q.questionId}>
          <div className="qcluster-n">{i + 1}</div>
          <div className="qcluster-body">
            <div className="qcluster-text">{asAsked(q.text, q.kind)}</div>
            <div className="qcluster-ctl">
              {q.type === "boolean" ? (
                <>
                  <button
                    type="button"
                    className={values[q.questionId] === true ? "opt on" : "opt"}
                    disabled={busy}
                    onClick={() => pick(q.questionId, true)}
                  >
                    Yes
                  </button>
                  <button
                    type="button"
                    className={values[q.questionId] === false ? "opt on" : "opt"}
                    disabled={busy}
                    onClick={() => pick(q.questionId, false)}
                  >
                    No
                  </button>
                </>
              ) : (
                q.options.map((opt) => (
                  <button
                    type="button"
                    key={opt}
                    className={values[q.questionId] === opt ? "opt on" : "opt"}
                    disabled={busy}
                    onClick={() => pick(q.questionId, opt)}
                  >
                    {opt}
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      ))}

      <div className="qcluster-foot">
        <span className="qcluster-count">
          {Object.keys(values).length} of {questions.length} answered
        </span>
        <button
          type="button"
          className="send"
          disabled={busy || !answeredAll}
          title={answeredAll ? "Record these" : "Answer all of them first"}
          onClick={() =>
            onSubmit(questions.map((q) => ({ questionId: q.questionId, value: values[q.questionId] })))
          }
        >
          {busy ? <span className="spinner-ring sm inv" /> : <IconArrowUp size={14} />}
        </button>
      </div>
    </div>
  );
}
