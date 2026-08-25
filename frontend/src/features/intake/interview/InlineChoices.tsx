import { useEffect, useState } from "react";
import type { Question } from "@/shared/api/types";

interface InlineChoicesProps {
  question: Question;
  busy?: boolean;
  onAnswer: (questionId: string, value: unknown) => void | Promise<void>;
}

/** Choice questions belong to the conversational turn that asked them. */
export function InlineChoices({ question, busy, onAnswer }: InlineChoicesProps) {
  const [selected, setSelected] = useState<string[]>([]);
  const multiple = question.type === "multiselect";
  const options = question.type === "boolean" ? ["Yes", "No"] : question.options;

  useEffect(() => setSelected([]), [question.questionId]);

  function choose(option: string) {
    if (busy) return;
    if (multiple) {
      setSelected((current) => current.includes(option)
        ? current.filter((value) => value !== option)
        : [...current, option]);
      return;
    }
    void onAnswer(question.questionId, question.type === "boolean" ? option === "Yes" : option);
  }

  return (
    <div className="inline-choices" aria-label={multiple ? "Select all that apply" : "Choose one option"}>
      {options.map((option) => (
        <button
          type="button"
          key={option}
          className={selected.includes(option) ? "selected" : ""}
          aria-pressed={multiple ? selected.includes(option) : undefined}
          disabled={busy}
          onClick={() => choose(option)}
        >
          {multiple && <span className="choice-check" aria-hidden="true">{selected.includes(option) ? "✓" : ""}</span>}
          {option}
        </button>
      ))}
      {multiple && (
        <button
          className="inline-choice-continue"
          type="button"
          disabled={busy || selected.length === 0}
          onClick={() => void onAnswer(question.questionId, selected)}
        >
          Continue
        </button>
      )}
    </div>
  );
}
