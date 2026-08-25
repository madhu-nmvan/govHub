import type { AgentState } from "@/shared/api/types";
import { asAsked } from "@/shared/lib/conversational";
import { isOutstanding } from "@/shared/lib/uiLanguage";

/**
 * "2 questions left" — but which two?
 *
 * The count on its own is a dead end. Asked to finish a request, the first
 * thing anyone says is "can you tell me what it is?", and the only way to
 * answer that was to leave the conversation and open Form view, which is
 * exactly the hunt the count was supposed to save.
 *
 * The list is built from `state.teamQuestions.filter(isOutstanding)` — the
 * SAME expression `routingSummary` counts. Not an equivalent one: the same
 * one. A sentence and a list that derive their contents independently are how
 * "0 questions left" ended up sitting next to two empty fields, and that bug
 * is unavailable to a list that cannot disagree with its own headline.
 *
 * Capped at three. This sits inside a chat message, and eleven questions
 * printed under a one-line summary is the form again, in the wrong place.
 */

const SHOWN = 3;

export function OutstandingQuestions({
  state,
  teamNames,
  onPick,
}: {
  state: AgentState;
  teamNames: Map<string, string>;
  /** Omitted where there is nowhere useful to go — during intake the team
   *  form does not exist yet, and a button that silently does nothing is
   *  worse than plain text. */
  onPick?: (questionId: string) => void;
}) {
  const outstanding = state.teamQuestions.filter(isOutstanding);
  if (outstanding.length === 0) return null;

  const shown = outstanding.slice(0, SHOWN);
  const rest = outstanding.length - shown.length;

  return (
    <div className="outstanding-questions">
      <small>Still to answer</small>
      <ol>
        {shown.map((question) => {
          const team = teamNames.get(question.appliesToTeams[0] ?? "");
          const body = (
            <>
              <span className="oq-text">{asAsked(question.conversationalText ?? question.text, question.kind)}</span>
              <span className="oq-meta">
                {team ?? "Review team"}
                {/* The GOV Number is the question this was written for: it is
                    assigned by the hub, so the answer is on screen rather than
                    something the submitter has to go and find. */}
                {question.defaultValue ? ` · suggested: ${question.defaultValue}` : ""}
              </span>
            </>
          );
          return (
            <li key={question.questionId}>
              {onPick ? (
                <button type="button" onClick={() => onPick(question.questionId)}>{body}</button>
              ) : (
                <span className="oq-static">{body}</span>
              )}
            </li>
          );
        })}
      </ol>
      {rest > 0 && <small className="oq-rest">and {rest} more in Form view</small>}
    </div>
  );
}
