import { useState } from "react";
import { IconCheck, IconSparkle } from "@/shared/ui/icons";
import { formatDateTime, plural } from "@/shared/lib/format";
import { useCopyable, useCopyForward, usePreviousSubmissions } from "@/features/intake/reuse/hooks";

/**
 * SUB-14 — start from a request you already raised.
 *
 * This is the largest single time saving available in the flow and the
 * simplest to state: a submitter raising their fourth request this quarter is
 * answering the same twenty facts about the same product for the fourth time.
 *
 * The design constraint is that it must not FEEL like it decided anything.
 * Copied values arrive as unconfirmed prefills and land in the same confirm
 * gate as a document extraction, so the header says "review" and the button
 * says "bring over" — never "fill in" or "complete".
 *
 * Volatile answers (the request type itself, target dates, volumes) come
 * pre-unticked. They are the ones most likely to be the reason there is a new
 * request at all, and carrying them silently is how a copy feature starts
 * producing quietly wrong submissions.
 */
export function StartFromPrevious({
  sessionId,
  submissionId,
  preferredSourceSubmissionId,
  onDone,
}: {
  sessionId: string;
  submissionId: string;
  preferredSourceSubmissionId?: string;
  onDone?: () => void;
}) {
  const { data: prior } = usePreviousSubmissions(submissionId);
  const [source, setSource] = useState<string | null>(preferredSourceSubmissionId ?? null);
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const { data: candidates } = useCopyable(submissionId, source);
  const copy = useCopyForward(sessionId);

  const items = candidates?.items ?? [];
  const intake = items.filter((i) => i.scope === "intake");
  const team = items.filter((i) => i.scope === "team");
  // Default selection: everything durable, nothing volatile. Computed on
  // render rather than in an effect so it tracks the fetched list without a
  // second pass — `picked` stays null until the submitter touches something.
  const selected = picked ?? new Set(items.filter((i) => !i.stale).map((i) => i.questionId));

  const toggle = (qid: string) => {
    const next = new Set(selected);
    if (next.has(qid)) next.delete(qid);
    else next.add(qid);
    setPicked(next);
  };

  if (!prior?.items.length) return null;

  if (!source) {
    return (
      <div className="ru-start">
        <div className="ru-head">
          <IconSparkle size={13} />
          <div>
            <b>Raised something like this before?</b>
            <span>
              Bring your earlier answers over and review them, instead of typing them again.
            </span>
          </div>
        </div>
        <div className="ru-list">
          {prior.items.map((p) => (
            <button className="ru-prior" key={p.submissionId} onClick={() => setSource(p.submissionId)}>
              <div>
                <b>{p.label}</b>
                <span>
                  {p.requestType}
                  {p.sealedAt && ` · ${formatDateTime(p.sealedAt)}`}
                </span>
              </div>
              <em>
                {p.answerCount} {plural(p.answerCount, "answer")}
              </em>
            </button>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="ru-start">
      <div className="ru-head">
        <IconSparkle size={13} />
        <div>
          <b>
            {items.length} {plural(items.length, "answer")} can come over
          </b>
          <span>
            Nothing is recorded until you confirm it — these arrive the same way a document
            extraction does. Unticked ones describe your last request, not your product.
          </span>
          {team.length > 0 && (
            <span className="ru-scope-note">
              {intake.length} intake {plural(intake.length, "answer")} always apply. The other{" "}
              {team.length} were asked by specific governance teams — those carry over only where
              this request activates the same team, so expect fewer to appear.
            </span>
          )}
        </div>
      </div>

      <div className="ru-cands">
        {items.map((i) => (
          <label className={`ru-cand${i.stale ? " stale" : ""}`} key={i.questionId}>
            <input
              type="checkbox"
              checked={selected.has(i.questionId)}
              onChange={() => toggle(i.questionId)}
            />
            <div>
              <b>{i.text}</b>
              <span>{formatValue(i.value)}</span>
            </div>
            <em>{i.sourceLabel}</em>
          </label>
        ))}
      </div>

      <div className="ru-actions">
        <button className="ghost" onClick={() => setSource(null)}>
          Pick a different request
        </button>
        <button
          className="ru-go"
          disabled={copy.isPending || selected.size === 0}
          onClick={() =>
            copy.mutate(
              { sourceSubmissionId: source, questionIds: [...selected] },
              { onSuccess: () => onDone?.() },
            )
          }
        >
          <IconCheck size={12} />
          {copy.isPending ? "Bringing over…" : `Bring over ${selected.size} to review`}
        </button>
      </div>
    </div>
  );
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "Not provided";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
}
