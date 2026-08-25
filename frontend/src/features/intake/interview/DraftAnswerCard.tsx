import { useState } from "react";
import type { AnswerDraft } from "@/shared/api/types";

/**
 * An answer the assistant WROTE, offered for the submitter to send or fix.
 *
 * This is the top rung of the clarify ladder: after two honest attempts to
 * explain a question, the most useful remaining move is to stop asking and
 * show them something to react to. A blank box is hard; correcting a draft is
 * easy, and people are far better at spotting what is wrong with a sentence
 * than at producing one cold.
 *
 * Three things this deliberately does NOT do, each for a reason:
 *
 * - It never auto-submits. The submitter presses send, always. An answer that
 *   arrived on the record without anyone choosing it is not an answer, it is
 *   the system talking to itself.
 * - It never appears on a question the assistant should not be guessing at.
 *   That gate lives in app/ai/drafting.py, server-side, so it cannot be
 *   bypassed by a client that forgets to check — routing questions and
 *   anything compliance/privacy/security-load-bearing get a narrowing
 *   question instead of a draft.
 * - It never hides where the words came from. Editing switches the recorded
 *   source from `ai_suggested_accepted` to `ai_suggested_edited`, because a
 *   reviewer weighing this answer needs to know whether the submitter wrote
 *   it, changed it, or simply agreed with it.
 */
export function DraftAnswerCard({
  draft,
  busy,
  onSend,
}: {
  draft: AnswerDraft;
  busy?: boolean;
  /** `edited` is false only when the text is byte-identical to what was
   * proposed — that distinction is the whole point of the two sources. */
  onSend: (questionId: string, value: unknown, edited: boolean) => void;
}) {
  const [text, setText] = useState(draft.displayValue);
  const edited = text.trim() !== draft.displayValue.trim();

  return (
    <div className="draft-card">
      <div className="draft-card-head">
        <span className="draft-card-tag">
          <span className="draft-card-dot" />
          Drafted by the assistant
        </span>
        {edited && <span className="draft-card-edited">edited by you</span>}
      </div>

      <textarea
        className="draft-card-text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={Math.min(6, Math.max(2, Math.ceil(text.length / 60)))}
        disabled={busy}
        aria-label="Draft answer — edit before sending"
      />

      {/* The rationale is rendered as-is rather than slotted into a "Based on
          {x}." sentence. The model is asked for a short clause but reliably
          returns a full sentence, and the template then produced "Based on The
          submitter has explicitly mentioned the vendor FlowDesk.." — a capital
          mid-sentence and a doubled full stop. Trusting the model's own
          punctuation is both more robust and reads better. */}
      {draft.rationale && <p className="draft-card-why">{draft.rationale.replace(/\.+$/, "")}.</p>}

      <div className="draft-card-actions">
        <button
          type="button"
          className="draft-card-send"
          disabled={busy || !text.trim()}
          onClick={() => onSend(draft.questionId, edited ? text.trim() : draft.value, edited)}
        >
          {edited ? "Send my version" : "Looks right — send it"}
        </button>
        {/* No "reject" control on purpose. Ignoring the card and typing in the
            composer is already the way to decline it, and a dedicated reject
            button would imply the draft is blocking the conversation when it
            is only sitting alongside it. */}
        <span className="draft-card-note">Check it before sending — I wrote this, not you.</span>
      </div>
    </div>
  );
}
