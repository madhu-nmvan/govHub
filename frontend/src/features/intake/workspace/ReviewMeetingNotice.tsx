import { useState } from "react";
import { IconFile } from "@/shared/ui/icons";
import { formatDateTime } from "@/shared/lib/format";
import { saveMinutesFile } from "@/shared/lib/meetingMinutes";
import { reviewerApi } from "@/features/review/api";
import type { ReviewMeeting } from "@/features/review/api";

/**
 * The governance review meeting, for the person whose request it is about.
 *
 * They do not call it and they do not run it, so there is nothing to click
 * except the minutes — but a live review is a real event in their project,
 * and the minutes are the record of what governance decided. Finding out
 * about either from a calendar invitation rather than from the request is the
 * gap this closes.
 *
 * A meeting that has only been REQUESTED is deliberately still shown. It is
 * the earliest honest signal that the request needs a conversation, and
 * hiding it until a date exists would mean the submitter's first news of it
 * is an appointment nobody warned them about.
 *
 * Rendered from two places — the submitted stage of the status panel, which
 * is where a live request is actually read, and the review-and-confirm screen
 * — so it lives in its own file rather than being defined in one of them and
 * imported sideways out of the other.
 */
export function ReviewMeetingNotice({
  submissionId,
  meeting,
}: {
  submissionId: string | null | undefined;
  meeting: ReviewMeeting | null | undefined;
}) {
  const [downloading, setDownloading] = useState(false);
  if (!meeting) return null;

  const awaitingSchedule = meeting.status === "requested" || !meeting.scheduledAt;
  const minuted = Boolean(meeting.outcomeSummary || meeting.attachmentName);

  const download = async () => {
    if (downloading || !submissionId) return;
    setDownloading(true);
    try {
      saveMinutesFile(await reviewerApi.minutesFile(submissionId));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <section className={`review-meeting-notice${awaitingSchedule ? " awaiting" : ""}`} aria-label="Governance review meeting">
      <header>
        <div>
          <span>Live review</span>
          <b>{meeting.type || "Governance review meeting"}</b>
        </div>
        <em>{awaitingSchedule ? "Being scheduled" : formatDateTime(meeting.scheduledAt)}</em>
      </header>
      <p>
        {awaitingSchedule
          ? `${meeting.requestedBy || "A review team"} asked the Task Force Lead to convene a live review of this request. The date will appear here once it is set.`
          : `${meeting.attendeeTeams.join(", ") || "Every activated team"} are attending. Your review clocks keep running as normal.`}
      </p>
      {minuted && (
        <div className="review-meeting-minutes">
          <span>Minutes</span>
          {meeting.outcomeSummary && <p>{meeting.outcomeSummary}</p>}
          {meeting.attachmentName && (
            <button
              type="button"
              onClick={download}
              disabled={!meeting.attachmentAvailable || !submissionId || downloading}
              title={meeting.attachmentAvailable ? "Download the attached minutes" : "This record names a file that was never stored."}
            >
              <IconFile size={12} /> {meeting.attachmentName}{downloading ? " · opening…" : ""}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
