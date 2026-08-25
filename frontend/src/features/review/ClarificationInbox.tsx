import { IconCheck, IconClock } from "@/shared/ui/icons";
import { formatAnswerValue, formatDateTime } from "@/shared/lib/format";
import { SUBMITTER_CLARIFICATION_SLA_DAYS } from "@/shared/lib/uiLanguage";
import { useClarifications } from "@/features/review/hooks";

/**
 * Post-submit questions continue the same conversation the submitter used to
 * create the request. The answer remains a clarification addendum on the
 * backend; presenting it in chat does not rewrite the submitted package.
 */
export function ClarificationInbox({
  submissionId,
  assistantAvatar = "G",
}: {
  submissionId: string;
  assistantAvatar?: string;
  assistantName?: string;
}) {
  const { data } = useClarifications(submissionId);
  if (!data?.length) return null;

  const ordered = [...data].sort((a, b) => (a.askedAt ?? "").localeCompare(b.askedAt ?? ""));
  const active = ordered.find((clarification) => clarification.status === "requested") ?? null;
  // Reviewer questions are answered one at a time by the page's existing
  // conversation composer. This component only adds those turns to the chat.
  const visible = ordered.filter((clarification) => clarification.status === "answered" || clarification.clarificationId === active?.clarificationId);

  return (
    <section className="tchat clarification-chat" id="submitter-clarification-chat" aria-label="Post-submission conversation">
      {visible.map((clarification) => {
        const team = clarification.askedByTeam ?? "A review team";
        const reviewer = clarification.askedByName ?? "A reviewer";
        const shared = clarification.dedupedTeamNames.length > 1;
        return (
          <div className="clarification-turn" key={clarification.clarificationId}>
            <div className="m ai clarification-question">
              <div className="av">{assistantAvatar}</div>
              <div className="bb">
                {/* The clocks do NOT pause. Saying they do tells a submitter
                    they have slack they do not have — the review SLA keeps
                    running for the whole time a clarification is outstanding. */}
                {clarification.status === "requested" && (
                  <span className="clarification-clock"><IconClock size={10} /> Waiting on you · You have {SUBMITTER_CLARIFICATION_SLA_DAYS} days to respond, and review-team SLA clocks keep running while you do.</span>
                )}
                <span className="tchat-team">
                  Follow-up from {team}
                  <s>{reviewer} · {formatDateTime(clarification.askedAt)}</s>
                </span>
                <span>{clarification.question}</span>
                {shared && <span className="clarification-shared">One reply answers {clarification.dedupedTeamNames.join(", ")}.</span>}
              </div>
            </div>

            {clarification.status === "answered" && (
              <div className="m me clarification-answer">
                <div className="av">DS</div>
                <div className="bb">
                  {formatAnswerValue(clarification.answer?.value)}
                  <small><IconCheck size={9} /> Sent {formatDateTime(clarification.answeredAt)}</small>
                </div>
              </div>
            )}
          </div>
        );
      })}

    </section>
  );
}
