/**
 * 1–3 word labels for the nine intake questions.
 *
 * The raw `Question.text` runs to 300 characters ("GI.9 Is the technology
 * solution being used in a manner in which (1) the external client…"). It is
 * the right thing to render in the question stage and unusable everywhere
 * else — the pending-chorus line, a ledger row, a skip reason. Hand-authored
 * rather than truncated, because a truncated legal question reads as broken.
 */
const LABELS: Record<string, string> = {
  request_type: "Request type",
  "D.9": "Protected data",
  "O.1": "Offshore use",
  "D.3": "Hosting",
  "GI.9": "External client",
  "GI.11": "New or novel tech",
  "AI.1": "AI involved",
  "SVR.AI_NEW": "New AI in renewal",
  "SVR.PRIOR_PIA": "Prior PIA",
};

/** Short label for a question id; falls back to the id for team questions. */
export function questionLabel(questionId: string): string {
  return LABELS[questionId] ?? questionId;
}

export function hasQuestionLabel(questionId: string): boolean {
  return questionId in LABELS;
}
