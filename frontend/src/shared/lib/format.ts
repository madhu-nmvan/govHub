import type { AnswerSource, Coverage, Engagement, RiskTier, SkipReason } from "@/shared/api/types";

/** Join class names, skipping falsy values. */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return n === 1 ? one : many;
}

// ---------------------------------------------------------------------------
// Answers & provenance
// ---------------------------------------------------------------------------

/** Relevance-score → badge tier (85/70 thresholds). */
export function relevanceTier(score: number): "high" | "medium" | "low" {
  if (score >= 0.85) return "high";
  if (score >= 0.7) return "medium";
  return "low";
}

export function relevanceColorVar(score: number): string {
  const tier = relevanceTier(score);
  return tier === "high" ? "var(--grn)" : tier === "medium" ? "var(--amb)" : "var(--red)";
}

export function formatRelevancePct(score: number): string {
  return `${Math.round(score * 100)}%`;
}

/** A number alone doesn't say what it's a number OF. Spelled out once here
 * so every surface showing a relevance score (currently: the relevance
 * ring) can explain it identically rather than each inventing its own
 * wording — and so the explanation and the 85/70 thresholds that colour it
 * can never drift apart from each other. */
export function relevanceExplain(score: number): string {
  const pct = formatRelevancePct(score);
  const tier = relevanceTier(score);
  if (tier === "high") {
    return `Relevance ${pct} — how closely this answer addresses the question, based on what was found in your document. High relevance: safe to accept as-is.`;
  }
  if (tier === "medium") {
    return `Relevance ${pct} — how closely this answer addresses the question, based on what was found in your document. Medium relevance: worth a quick read before accepting.`;
  }
  return `Relevance ${pct} — how closely this answer addresses the question, based on what was found in your document. Low relevance: worth checking closely, or editing directly, before you accept it.`;
}

/** True only when this answer has been through the coverage model (app/coverage.py
 * on the backend) AND genuinely still has something outstanding. Absent/empty
 * `coverage` — the large majority of questions, never decomposed — is not partial,
 * it is just "answered" the old binary way. */
export function isPartialCoverage(coverage: Coverage | null | undefined): boolean {
  return !!coverage && coverage.unmet.length > 0 && coverage.met.length > 0;
}

/** "1 of 2 parts answered" — derived purely from the met/unmet id counts, which
 * is all the wire sends; requirement LABELS live only in the backend's reviewed
 * seed data, not on the wire, so this deliberately stays a count, not a list. */
export function coveragePartsLabel(coverage: Coverage): string {
  const total = coverage.met.length + coverage.unmet.length;
  return `${coverage.met.length} of ${total} ${plural(total, "part")} answered`;
}

export const SOURCE_BADGE: Record<AnswerSource, { className: string; label: string }> = {
  typed: { className: "d-say", label: "Typed" },
  doc_extracted: { className: "d-doc", label: "Autofilled" },
  ai_inferred: { className: "d-chk", label: "Autofilled" },
  // Not "reused from intake": the same source also covers one team's question
  // answering another's. Which question it came from is in `provenance`,
  // rendered right beside this badge.
  cascaded: { className: "d-gy", label: "Autofilled" },
  // Confirmation changes workflow ownership, not how the value first entered
  // the form. Keep that internal state out of the user-facing source label.
  confirmed: { className: "d-ok", label: "Autofilled" },
  doc_attached: { className: "d-doc", label: "Autofilled" },
  not_applicable: { className: "d-say", label: "Typed" },
  not_available: { className: "d-say", label: "Typed" },
  skipped_by_user: { className: "d-say", label: "Skipped" },
  // The submitter sent this, so it belongs on their side of the ledger — but
  // NOT under "Typed", because they did not write it. Agreeing with a
  // plausible draft is a weaker claim than composing the same words, and a
  // reviewer reading this row is entitled to know which happened.
  ai_suggested_accepted: { className: "d-chk", label: "AI draft, accepted" },
  ai_suggested_edited: { className: "d-chk", label: "AI draft, edited" },
};

/** The question above the Accept / Edit / Reject gate. Named per source
 * because "does this look right?" only means something once the submitter
 * knows what "this" is — a document read, a guess, or their own earlier
 * answer wearing another team's wording. */
export const PREFILL_GATE: Record<AnswerSource, string> = {
  typed: "Does this look right?",
  doc_extracted: "Pre-filled from your document — does this look right?",
  ai_inferred: "Picked up from something you said — does this look right?",
  cascaded: "From an answer you already gave — does it fit here?",
  confirmed: "Does this look right?",
  doc_attached: "Your upload looks like what this team asked for — is that right?",
  // Never actually rendered: `isPrefill` excludes it, so a not-applicable
  // answer carries no accept/reject gate — the submitter is the one who said
  // it, there is nothing to confirm back at them. Present because the map is
  // exhaustive over the source vocabulary, which is what makes adding a
  // source a compile error here rather than a blank string at runtime.
  not_applicable: "Does this look right?",
  not_available: "Does this look right?",
  // Kept exhaustive over the API source vocabulary.
  skipped_by_user: "Does this look right?",
  // Also never rendered — the submitter pressed send on these, so the accept
  // gate has nothing left to ask. Present to keep the map exhaustive, which
  // is what makes adding a source a compile error here instead of a blank
  // string at runtime.
  ai_suggested_accepted: "Does this look right?",
  ai_suggested_edited: "Does this look right?",
};

/** What the submitter actually said, for a transcript.
 *
 * `formatAnswerValue` turns a blank into "Not answered yet", which is right
 * where no answer exists — and badly wrong in a chat, because a deliberate
 * blank IS an answer. Pressing "doesn't apply" rendered a message from the
 * submitter reading "Not answered yet", directly under an assistant line
 * saying "Noted — doesn't apply here". Two contradictory accounts of the same
 * click, neither of them what was pressed.
 *
 * The source is the only thing that knows which blank it was, so it picks the
 * wording. Same distinction `AnswerLedger` makes for a settled row; this is
 * that fix, in the one place it was missed.
 */
export function spokenAnswerValue(answer: {
  value: unknown;
  source?: AnswerSource | null;
}): string {
  const blank = answer.value === null || answer.value === undefined || answer.value === "";
  if (blank) {
    if (answer.source === "not_applicable") return "Not applicable";
    if (answer.source === "not_available") return "Not available";
    if (answer.source === "skipped_by_user") return "Skipped";
    // A blank with no deliberate source really is an absence.
    return "Not answered";
  }
  return formatAnswerValue(answer.value);
}

/** Renders a plain-object/array/primitive Answer.value as readable text. */
export function formatAnswerValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "Not answered yet";
  if (Array.isArray(value)) return value.map((v) => formatAnswerValue(v)).join(", ");
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch {
      return String(value);
    }
  }
  return String(value);
}

// ---------------------------------------------------------------------------
// Governance vocabulary
// ---------------------------------------------------------------------------

export const TIER_META: Record<RiskTier, { label: string; className: string }> = {
  LOW: { label: "Low risk", className: "tier-low" },
  MED: { label: "Med risk", className: "tier-med" },
  HIGH: { label: "High risk", className: "tier-high" },
};

export const ENGAGEMENT_META: Record<Engagement, { label: string; className: string }> = {
  approver: { label: "Decision required", className: "eng-approver" },
  informed: { label: "Kept informed", className: "eng-informed" },
};

export const SKIP_REASON_META: Record<SkipReason, { label: string; blurb: string }> = {
  not_applicable_to_request_type: {
    label: "not needed for this request type",
    blurb: "This request type does not need this question.",
  },
  cannot_change_routing: {
    label: "cannot change the outcome",
    blurb: "The answer cannot add or remove a review team.",
  },
};

/** 360h reads as "15d"; anything under two days stays in hours. */
export function formatSla(hours: number): string {
  if (hours < 48) return `${hours}h`;
  const days = Math.round(hours / 24);
  return `${days}d`;
}

/** The SLA to show for a team, or `null` when it has no clock.
 *
 * An INFORMED team is notified; it makes no decision, holds no questionnaire
 * and cannot hold the request up, so it has nothing to be late for. The
 * backend already knows this (`clock_applies = 0`, app/reviewer/service.py)
 * and the reviewer screens already honoured it — the submitter screens read
 * `slaHours` straight off the rule and printed "5d review time" against a team
 * that was only ever being copied in.
 */
export function slaLabel(team: { engagement?: string | null; slaHours: number }): string | null {
  return team.engagement === "informed" ? null : formatSla(team.slaHours);
}

export function teamInitials(name: string): string {
  const words = name.replace(/[^A-Za-z0-9 -]/g, " ").split(/[\s-]+/).filter(Boolean);
  if (words.length === 0) return "??";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

// ---------------------------------------------------------------------------
// Time
// ---------------------------------------------------------------------------

/** A duration in business seconds as `2d 03h 14m 07s`.
 *
 * The clock never pauses once a request is dispatched, so a figure rounded to
 * one decimal place of a day ("0.7d used") hides whether it is moving at all.
 * This is the same number the day figure is derived from, said precisely
 * enough to watch. Leading units are dropped until the first non-zero one, so
 * a fresh request reads `04m 09s` rather than `0d 00h 04m 09s`.
 *
 * Days here are 24h chunks of the elapsed BUSINESS-time total, matching how
 * elapsedDays is computed server-side — not calendar days.
 */
export function formatDuration(totalSeconds: number | null | undefined): string {
  if (totalSeconds === null || totalSeconds === undefined || Number.isNaN(totalSeconds)) return "—";
  const s = Math.max(0, Math.floor(totalSeconds));
  const days = Math.floor(s / 86400);
  const hours = Math.floor((s % 86400) / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  if (days > 0) return `${days}d ${pad(hours)}h ${pad(minutes)}m ${pad(seconds)}s`;
  if (hours > 0) return `${hours}h ${pad(minutes)}m ${pad(seconds)}s`;
  if (minutes > 0) return `${minutes}m ${pad(seconds)}s`;
  return `${seconds}s`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "Not available";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "Not available";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "Not available";
  const d = new Date(iso).getTime();
  if (Number.isNaN(d)) return iso as string;
  const mins = Math.round((Date.now() - d) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.round(hrs / 24);
  if (days < 30) return `${days}d ago`;
  return `${Math.round(days / 30)}mo ago`;
}

/** Question types the backend scores by CONSTRUCTION rather than by judging.
 *
 * Mirrors DETERMINISTIC_SCORE_BY_TYPE in backend/src/govhub/engine/ai/relevance.py and must
 * agree with it. A submitter who picked one of the published options has no
 * vaguer or more specific way to have picked it, so the backend assigns a flat
 * number instead of asking a model — boolean 0.9, number 0.85, select and
 * multiselect 0.95.
 */
const FIXED_SCORE_TYPES = new Set(["boolean", "number", "select", "multiselect"]);

export type RelevanceKind = "judged" | "fixed" | "pending" | "none";

/**
 * Whether a relevance score is a real judgement or a type constant.
 *
 * THIS DISTINCTION IS THE WHOLE POINT. Every constant lands at or above 0.85,
 * which `relevanceTier` calls "high", so rendering the raw number puts a
 * confident green mark on 74% of intake — answers no model ever read. The
 * mark has to say which kind it is or it is inventing a signal.
 *
 * Judged when the answer rests on document evidence (confirming or overruling
 * a quote is a real claim, whatever the question's type) or when the type is
 * open-ended and there was genuinely something to read. Mirrors the
 * `has_evidence or not fixed` branch in AzureOpenAIProvider.score_relevance_batch.
 */
export function relevanceKind(
  score: number | null | undefined,
  questionType: string | null | undefined,
  opts: { documentIds?: string[]; source?: string } = {},
): RelevanceKind {
  if (score === null || score === undefined) return "none";
  // PENDING_SCORE (api/queries.ts) is -1: an answer written optimistically to
  // the cache that the server has not scored yet. It is a sentinel, not a
  // measurement, and rendering it arithmetically produced "-100%" on screen
  // for the ~3s a turn is in flight. Tested against the constant so the two
  // cannot drift apart.
  if (score < 0) return "pending";
  const restsOnEvidence =
    (opts.documentIds?.length ?? 0) > 0 || opts.source === "doc_extracted";
  if (restsOnEvidence) return "judged";
  return FIXED_SCORE_TYPES.has(questionType ?? "text") ? "fixed" : "judged";
}
