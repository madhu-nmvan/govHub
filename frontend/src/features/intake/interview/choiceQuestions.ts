import type { Question } from "@/shared/api/types";

export function isInlineChoice(question: Question | null | undefined): boolean {
  return question?.type === "boolean" || question?.type === "select" || question?.type === "multiselect";
}
