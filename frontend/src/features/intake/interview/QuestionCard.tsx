import type { ReactNode } from "react";
import type { Question, UndecidedTeam } from "@/shared/api/types";
import { plural } from "@/shared/lib/format";
import { canonicalTeamCopy } from "@/shared/lib/uiLanguage";
import { IconFile, IconSparkle, IconUsers } from "@/shared/ui/icons";

interface QuestionCardProps {
  question: Question;
  /** Position in the interview, for the "question 3" kicker. */
  index: number;
  /** Intake only — teams whose fate this specific question decides. */
  decides?: UndecidedTeam[];
  /** Team-questions only — the triggered teams that ask for this artifact.
   * Routing is locked by then, so "what this decides" is no longer the
   * interesting fact; "who is waiting on it" is. */
  askedBy?: { teamId: string; teamName: string }[];
  /** Overrides the "Question N" kicker (team questions count their own). */
  kicker?: string;
}

/** Several questions carry their own source code as a literal prefix of
 * `text` (e.g. `"GI.9 Is the technology..."`) — real content copied
 * verbatim from the governance workbook, not a bug in the copy. Read
 * glued to the front of a sentence it reads as broken grammar ("GI.9 Is
 * the..."), so it's split into its own small label here — every character
 * of `text` still renders, just not run together with the question. */
function splitLeadingCode(text: string, questionId: string): { code: string | null; sentence: string } {
  const prefix = `${questionId} `;
  return text.startsWith(prefix) ? { code: questionId, sentence: text.slice(prefix.length) } : { code: null, sentence: text };
}

/** The question's own "(1)", "(2)", "(3)" markers are already the natural
 * clause boundaries — break lines there instead of leaving the browser to
 * wrap wherever it likes mid-clause. Purely additive: not one character of
 * the source sentence is added, removed or reordered, only where the line
 * breaks fall. */
function withClauseBreaks(sentence: string): ReactNode {
  const parts = sentence.split(/(?=\(\d+\))/);
  if (parts.length <= 1) return sentence;
  return parts.map((part, i) => (
    <span className="qtext-clause" key={i}>
      {part}
    </span>
  ));
}

/**
 * One question, and the agent's reasons for asking it: the published rationale
 * behind it, and exactly which undecided teams it resolves. Both are the point
 * — an intake tool that asks fewer questions has to show its working.
 */
export function QuestionCard({ question, index, decides, askedBy, kicker }: QuestionCardProps) {
  const { code, sentence } = splitLeadingCode(question.text, question.questionId);

  return (
    <div className="qcard" key={question.questionId}>
      <div className="qcard-top">
        <span className="qkick">
          <span className="qkick-dot" />
          {kicker ?? `Question ${index}`}
        </span>
        {code && <span className="qcode">{code}</span>}
        {question.required && <span className="qreq">required</span>}
      </div>

      <h1 className="qtext">{withClauseBreaks(sentence)}</h1>

      {question.rationale && (
        <div className="qwhy">
          <IconSparkle size={11} />
          <div>
            <b>Why I'm asking</b>
            {canonicalTeamCopy(question.rationale)}
          </div>
        </div>
      )}

      {/* "How do I answer this" — separate from "why am I being asked". The
          intake bank has always had the why; the team bank now has the how,
          and both render the same way wherever a question appears. */}
      {question.helpText && <p className="q-help">{question.helpText}</p>}
      {question.evidenceHints.length > 0 && (
        <p className="q-hints">Look in: {question.evidenceHints.join(" · ")}</p>
      )}
      {/* `editorialNote` is not rendered — see the note in TeamChat. It is
          the workbook author's residue ("NEW", "(ADD THIS QUESTION)"), kept
          in the seed for bank review and never posed to a submitter. */}

      {decides && decides.length > 0 && (
        <div className="qdecides">
          <div className="qd-h">
            This answer decides{" "}
            <b>
              {decides.length} {plural(decides.length, "team")}
            </b>{" "}
            still open
          </div>
          <div className="qd-list">
            {decides.slice(0, 6).map((t) => (
              <span className="qd-chip" key={t.teamId}>
                {t.teamName}
              </span>
            ))}
            {decides.length > 6 && <span className="qd-chip more">+{decides.length - 6} more</span>}
          </div>
        </div>
      )}

      {askedBy && askedBy.length > 0 && (
        <div className="qdecides">
          <div className="qd-h">
            <IconUsers size={11} />
            {askedBy.length > 1 ? (
              <>
                Asked by{" "}
                <b>
                  {askedBy.length} {plural(askedBy.length, "team")}
                </b>{" "}
                — answer once, it counts for all of them
              </>
            ) : (
              <>
                Asked by <b>{askedBy[0].teamName}</b>
              </>
            )}
          </div>
          {askedBy.length > 1 && (
            <div className="qd-list">
              {askedBy.map((t) => (
                <span className="qd-chip" key={t.teamId}>
                  {t.teamName}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {question.evidenceHints.length > 0 && (
        <div className="qhints">
          <IconFile size={11} />
          Usually in your {question.evidenceHints.join(", ")}
        </div>
      )}
    </div>
  );
}
