import { useState } from "react";
import type { TeamQuestion } from "@/shared/api/types";
import { cn, formatAnswerValue, plural } from "@/shared/lib/format";
import { display } from "@/shared/lib/questionText";
import { IconArrowUp, IconCheck } from "@/shared/ui/icons";
import { isDateInputValue, toDateInputValue } from "@/shared/lib/dateField";

interface FieldBlockProps {
  /** One group's worth of reference fields — "Business Owner", "Contact". */
  group: string;
  questions: TeamQuestion[];
  busy?: boolean;
  onSubmit: (answers: Array<{ questionId: string; value: unknown }>) => void;
}

/**
 * A team's roster/reference fields, as one form.
 *
 * These arrive from the workbook as ordinary rows, so they used to be asked
 * the same way as everything else: one conversational turn each. OAGC opens
 * with eleven of them — Business Owner Name, Email, Department, Supervisor
 * Name, then the same four for a secondary owner — and answering a person's
 * contact card one field per screen, with a round trip to the server between
 * each, is the single most tedious stretch in the product.
 *
 * They are a form because they ARE a form: no judgement, no evidence, nothing
 * a reviewer will read as prose. Everything that needs thought stays a turn.
 *
 * Submits the whole block at once. Anything left blank stays outstanding and
 * is simply asked again later — half a contact card is a legitimate thing to
 * have, and refusing the save because one field is empty would be worse than
 * the problem this component solves.
 */
export function FieldBlock({ group, questions, busy, onSubmit }: FieldBlockProps) {
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      questions.map((q) => [
        q.questionId,
        q.existingAnswer ? formatAnswerValue(q.existingAnswer.value) : "",
      ]),
    ),
  );

  const filled = questions.filter((q) => (draft[q.questionId] ?? "").trim()).length;

  function save() {
    const payload = questions
      .filter((q) => (draft[q.questionId] ?? "").trim())
      .map((q) => ({ questionId: q.questionId, value: draft[q.questionId].trim() }));
    if (payload.length) onSubmit(payload);
  }

  return (
    <div className="fblock">
      <div className="fblock-h">
        <span className="fblock-t">{group}</span>
        <span className="fblock-n">
          {questions.length} {plural(questions.length, "field")} · one save
        </span>
      </div>

      <div className="fblock-grid">
        {questions.map((q) => {
          const done = q.existingAnswer !== null;
          return (
            <label className={cn("fld", done && "done")} key={q.questionId}>
              <span className="fld-l">
                {display(q.text)}
                {done && <IconCheck size={9} />}
              </span>
              <input
                className="fld-i"
                // Same rule as the form views: a date picker cannot hold
                // "Q4 2026", and shown one it renders blank.
                type={q.type === "date" && isDateInputValue(draft[q.questionId] ?? "") ? "date" : "text"}
                value={q.type === "date" && isDateInputValue(draft[q.questionId] ?? "") ? toDateInputValue(draft[q.questionId] ?? "") : draft[q.questionId] ?? ""}
                disabled={busy}
                placeholder="Enter answer"
                onChange={(e) =>
                  setDraft((d) => ({ ...d, [q.questionId]: e.target.value }))
                }
                onKeyDown={(e) => {
                  if (e.key === "Enter") save();
                }}
              />
            </label>
          );
        })}
      </div>

      <div className="fblock-f">
        <span className="fblock-c">
          {filled} of {questions.length} filled — blanks stay on the list
        </span>
        <button className="bk" disabled={busy || filled === 0} onClick={save}>
          Save {filled > 0 ? `${filled} ${plural(filled, "answer")}` : "block"}
          <IconArrowUp size={12} />
        </button>
      </div>
    </div>
  );
}
