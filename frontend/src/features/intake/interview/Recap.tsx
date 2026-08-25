import { useState } from "react";
import type { Answer } from "@/shared/api/types";
import { asAsked } from "@/shared/lib/conversational";
import { formatAnswerValue } from "@/shared/lib/format";
import { IconCheck } from "@/shared/ui/icons";

/** How many answers between recaps.
 *
 * Ten is roughly where a person stops being able to say what they have already
 * told you without scrolling. More often than that is nagging; much less often
 * and the recap arrives after the mistake it was meant to catch. */
const EVERY = 10;

/**
 * "So far you've told me…" — periodically, in the transcript.
 *
 * A hundred and fifty questions is long enough that people lose track of what
 * they have already said, and this interview lets one message answer several
 * questions at once — so the gap between what someone THINKS they said and
 * what is on record is wider here than in an ordinary form. A recap closes it
 * while the answers are still cheap to change, rather than at the seal screen
 * where changing one means going back through the whole thing.
 *
 * Read-only on purpose. It offers a way back to each row, and no way to edit
 * in place: an edit control here would be a second implementation of
 * LedgerRow, and the two would drift on exactly the thing that matters most —
 * what counts as confirmed.
 */
export function Recap({ answers }: { answers: Answer[] }) {
  // Collapsed by default, and that is not a detail.
  //
  // This renders at the foot of the transcript, directly above the question
  // being asked. Expanded it is ten question→answer rows — around 250px in a
  // ~305px viewport — so it filled the screen and pushed the live question out
  // of sight. Worse, rows that pair a question with an answer, sitting
  // immediately above the current question, read as answers to THAT question:
  // the conversation appeared to be showing its replies before its prompts.
  //
  // One line by default keeps the marker ("you are 50 in") without letting a
  // summary of the past outrank the thing actually waiting on you.
  const [open, setOpen] = useState(false);

  // Anchored to a multiple of EVERY, so the recap is stable as more answers
  // land: it summarises the block that has just closed, not a sliding window
  // that reshuffles on every keystroke.
  const milestone = Math.floor(answers.length / EVERY) * EVERY;
  const block = answers.slice(Math.max(0, milestone - EVERY), milestone);
  if (block.length < EVERY) return null;

  return (
    <div className="recap">
      <button type="button" className="recap-h" onClick={() => setOpen((v) => !v)}>
        <IconCheck size={11} />
        <b>{milestone} answered so far</b>
        <span className="recap-toggle">{open ? "hide" : "show"}</span>
      </button>

      {open && (
        <>
          <div className="recap-sub">
            The last {block.length}. Anything wrong is still cheap to change here.
          </div>
          <div className="recap-list">
            {block.map((a) => (
              <button
                key={a.questionId}
                type="button"
                className="recap-row"
                onClick={() =>
                  document
                    .getElementById(`ans-${a.questionId}`)
                    ?.scrollIntoView({ behavior: "smooth", block: "center" })
                }
              >
                <span className="recap-q">{asAsked(a.text, null)}</span>
                <span className="recap-a">
                  {a.source === "skipped_by_user" ? "Not answered" : formatAnswerValue(a.value)}
                </span>
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
