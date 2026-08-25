import { useState } from "react";
import type { Answer } from "@/shared/api/types";
import { useSubmissionScores } from "@/shared/api/queries";
import { formatAnswerValue } from "@/shared/lib/format";
import { IconChevronDown, IconGrid, IconLock, IconSparkle, IconUsers } from "@/shared/ui/icons";
import { ScoreDials } from "@/features/intake/interview/ScoreDials";

/**
 * "What request am I looking at?" — answered before anything else on the
 * screen, not inferred by reading eight question cards one at a time, and
 * not just the raw form answers restated.
 *
 * Collapsed by default (name + one AI-written sentence) — the request type
 * and a one-line "what is this" is all a demo viewer, or a submitter coming
 * back days later, needs before deciding whether to look further. Expanding
 * reveals the rest: the four fields the routing rules themselves treat as
 * consequential (in the AI's own words, not a bare "AI/ML use: No"), and the
 * Quality-of-Submission / Risk dials (see ScoreDials.tsx) — real numbers,
 * computed once per submission and cached, not shown by default because
 * they cost a model call and aren't needed until someone actually asks.
 *
 * Silent when there is nothing to show yet — Round 1 hasn't produced a
 * request type, or none of the four fields have landed — rather than a
 * card promising a summary it can't give.
 */
const HIGHLIGHTS = [
  { id: "AI.1", label: "AI / ML use", Icon: IconSparkle },
  { id: "D.9", label: "Sensitive data", Icon: IconLock },
  { id: "D.3", label: "Hosting", Icon: IconGrid },
  { id: "O.1", label: "Offshore", Icon: IconUsers },
] as const;

function isBlank(value: unknown): boolean {
  if (value === null || value === undefined || value === "") return true;
  if (Array.isArray(value)) return value.length === 0;
  return false;
}

/** The quoted excerpt inside `provenance` — e.g.
 * `document:foo.pptx — "Operational data only: ..."` — is the actual
 * sentence the extraction read to reach this answer: an analysis, in the
 * document's own words, not a Yes/No. Falls back to the plain formatted
 * value for anything without a quoted source (typed answers, cascades),
 * so the card never shows nothing for a field that does have an answer. */
function insightFrom(answer: Answer): string {
  const match = answer.provenance?.match(/“([^”]+)”/);
  return match ? match[1] : formatAnswerValue(answer.value);
}

export function SubmissionSummary({
  sessionId,
  answers,
  alwaysShowScores = false,
  compactScores = false,
  showScores = true,
}: {
  sessionId: string;
  answers: Answer[];
  /** Review-and-confirm and reviewer detail require both dials in the visible
   * request view. Other screens may keep the breakdown behind Expand. */
  alwaysShowScores?: boolean;
  compactScores?: boolean;
  /** Final confirmation announces that scoring finished but keeps the
   * detailed dials in the request-status disclosure. Other summary surfaces
   * can continue to show them when expanded. */
  showScores?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const byId = new Map(answers.map((a) => [a.questionId, a]));
  const requestType = byId.get("request_type");
  const hasRequestType = requestType && !isBlank(requestType.value);

  const facts = HIGHLIGHTS.map((h) => ({ ...h, answer: byId.get(h.id) })).filter(
    (h) => h.answer && !isBlank(h.answer.value),
  );

  // Fetched whenever there is enough to summarise — the collapsed row needs
  // `summary` immediately, not just once expanded. Expanding costs nothing
  // extra: the same call already produced the dials, cached server-side.
  const canSummarise = Boolean(hasRequestType) || facts.length > 0;
  const scoresQuery = useSubmissionScores(sessionId, canSummarise);

  if (!hasRequestType && facts.length === 0) return null;

  const typeLabel = hasRequestType ? formatAnswerValue(requestType!.value) : "Governance request";

  return (
    <div className="req-summary">
      <button
        type="button"
        className="req-summary-row"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
      >
        <div className="req-summary-type">
          <span className="qmap-lbl">Request type</span>
          <b>{typeLabel}</b>
          <p className="req-summary-oneline">
            {scoresQuery.isLoading
              ? "Preparing a summary…"
              : scoresQuery.data?.summary ?? "Connect an AI provider in Settings for a written analysis."}
          </p>
        </div>
        <span className={expanded ? "req-summary-expand open" : "req-summary-expand"}>
          {expanded ? "Collapse" : "Expand"}
          <IconChevronDown size={13} />
        </span>
      </button>

      {(expanded || alwaysShowScores) && (
        <div className="req-summary-body">
          {expanded && facts.length > 0 && (
            <div className="req-summary-facts">
              <span className="qmap-lbl">What the AI found</span>
              <div className="req-fact-grid">
                {facts.map(({ id, label, Icon, answer }) => (
                  <div className="req-fact" key={id}>
                    <span className="req-fact-ic">
                      <Icon size={13} />
                    </span>
                    <div className="req-fact-tx">
                      <s>{label}</s>
                      <b>{insightFrom(answer!)}</b>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {showScores && (expanded || alwaysShowScores) && <div className="req-summary-scores">
            <span className="qmap-lbl">Quality &amp; risk</span>
            {scoresQuery.isLoading ? (
              <div className="empty2">Calculating quality and risk from your answers…</div>
            ) : scoresQuery.isError ? (
              <div className="empty2">Couldn't load quality and risk for this request.</div>
            ) : scoresQuery.data ? (
              <ScoreDials quality={scoresQuery.data.quality} risk={scoresQuery.data.risk} compact={compactScores} />
            ) : null}
          </div>}
        </div>
      )}
    </div>
  );
}
