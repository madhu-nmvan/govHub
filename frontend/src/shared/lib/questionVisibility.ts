import type { Question, TeamQuestion } from "@/shared/api/types";

/**
 * Values owned by GovHub rather than the submitter.
 *
 * The workbook still publishes these rows and the backend still expects an
 * answer for them, so the frontend supplies the documented hub-owned default
 * without presenting a fake user question. Keeping the rule here makes the
 * temporary compatibility layer easy to remove when the workbook/API stops
 * sending the row.
 */
const HUB_ISSUED_DEFAULTS: Readonly<Record<string, string>> = {
  procurement_q049_svr: "To be assigned by the hub",
};

export function hubIssuedDefault(
  question: Pick<Question | TeamQuestion, "questionId" | "text"> | null | undefined,
): string | null {
  if (!question) return null;
  const byId = HUB_ISSUED_DEFAULTS[question.questionId];
  if (byId) return byId;
  return /^gov\s*(?:ernance)?\s*number\s*\??$/i.test(question.text.trim())
    ? "To be assigned by the hub"
    : null;
}

export function isSubmitterVisibleTeamQuestion(
  question: Pick<Question | TeamQuestion, "questionId" | "text">,
): boolean {
  return hubIssuedDefault(question) === null;
}
