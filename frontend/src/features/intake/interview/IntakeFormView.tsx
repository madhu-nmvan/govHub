import { useEffect, useMemo, useRef, useState } from "react";
import type { Answer, Question, SkippedQuestion } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { INTAKE_BANK } from "@/shared/lib/questionBank.generated";
import { display } from "@/shared/lib/questionText";
import { isDateInputValue, toDateInputValue } from "@/shared/lib/dateField";
import { AutofillDetails } from "@/features/intake/interview/AutofillDetails";
import { OptionChips } from "@/features/intake/interview/OptionChips";

const FORM_SECTIONS = [
  {
    id: "general",
    label: "General",
    description: "Request type and general intake",
    matches: (id: string) => id === "request_type" || id.startsWith("GI."),
  },
  {
    id: "ai-data",
    label: "AI & Data",
    description: "AI, hosting, architecture and data",
    matches: (id: string) => id.startsWith("AI.") || id.startsWith("D.") || id.startsWith("RBI."),
  },
  {
    id: "business-impact",
    label: "Business impact",
    description: "Lines of business, members and providers",
    matches: (id: string) => id.startsWith("LOB.") || id.startsWith("MPI."),
  },
  {
    id: "delivery",
    label: "Vendors & Delivery",
    description: "Vendors, software and delivery resources",
    matches: (id: string) => id.startsWith("PI.") || id.startsWith("O."),
  },
] as const;

interface IntakeFormViewProps {
  open: boolean;
  answers: Answer[];
  skipped: SkippedQuestion[];
  busyQuestionId?: string | null;
  onAnswer: (questionId: string, value: unknown) => void | Promise<void>;
}

function fieldValue(answer: Answer | undefined): string {
  if (!answer || answer.value === null || answer.value === undefined) return "";
  if (Array.isArray(answer.value)) return answer.value.join(", ");
  return String(answer.value);
}

function answerValue(question: Pick<Question, "type">, value: string): unknown {
  if (question.type === "boolean") return value === "true";
  if (question.type === "number") return Number(value);
  if (question.type === "multiselect") {
    return value.split(",").map((item) => item.trim()).filter(Boolean);
  }
  return value.trim();
}

/** The demo Form View markup and interaction, bound to the real intake bank. */
export function IntakeFormView({
  open,
  answers,
  skipped,
  busyQuestionId,
  onAnswer,
}: IntakeFormViewProps) {
  const answerById = useMemo(() => new Map(answers.map((answer) => [answer.questionId, answer])), [answers]);
  const skippedIds = useMemo(() => new Set(skipped.map((question) => question.questionId)), [skipped]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  /** Fields the submitter has actually typed in, so the sync below knows which
   * ones it must not overwrite from under them. */
  const edited = useRef<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);

  /** One place every input goes through, so a field can never be changed
   * without also being marked as the submitter's. */
  function edit(questionId: string, value: string) {
    edited.current.add(questionId);
    setDrafts((current) => ({ ...current, [questionId]: value }));
  }
  const [pickerOpen, setPickerOpen] = useState(false);
  const [selectedForm, setSelectedForm] = useState<string>("general");
  const pickerRef = useRef<HTMLDivElement>(null);

  const availableForms = useMemo(
    () => FORM_SECTIONS.filter((section) =>
      INTAKE_BANK.some((question) => section.matches(question.questionId) && !skippedIds.has(question.questionId)),
    ),
    [skippedIds],
  );
  const activeForm = availableForms.find((section) => section.id === selectedForm) ?? availableForms[0];
  const visibleQuestions = INTAKE_BANK.filter((question) =>
    activeForm.matches(question.questionId) && !skippedIds.has(question.questionId),
  );

  // Mirror the server, except where the submitter is mid-edit.
  //
  // This used to seed each field ONCE (`if (!(id in next))`) and never look at
  // the server again. The drawer mounts before any answer exists, so every
  // field got seeded "" on mount and stayed "" forever — which is why a
  // document that autofilled twenty answers still showed "Select an answer"
  // on every one of them, under an "Autofilled" badge that was reading the
  // answer the control was ignoring. `dirty` compared the same stale empty
  // draft against the real answer and reported phantom unsaved changes too.
  //
  // Untouched fields therefore always track the server. A field the submitter
  // has actually typed in is left alone until it saves — pulling the rug on
  // someone mid-sentence because an extraction landed would be a worse bug
  // than the one being fixed. Identical to the fix already carried by
  // TeamFormView, which had exactly this bug.
  useEffect(() => {
    setDrafts((current) => {
      const next = { ...current };
      let changed = false;
      for (const question of INTAKE_BANK) {
        if (edited.current.has(question.questionId)) continue;
        const server = fieldValue(answerById.get(question.questionId));
        if (next[question.questionId] !== server) {
          next[question.questionId] = server;
          changed = true;
        }
      }
      return changed ? next : current;
    });
  }, [answerById]);

  useEffect(() => {
    if (!availableForms.some((section) => section.id === selectedForm)) setSelectedForm("general");
  }, [availableForms, selectedForm]);

  useEffect(() => {
    function closePicker(event: MouseEvent) {
      if (!pickerRef.current?.contains(event.target as Node)) setPickerOpen(false);
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setPickerOpen(false);
    }
    document.addEventListener("mousedown", closePicker);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", closePicker);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, []);

  const dirty = INTAKE_BANK.filter((question) => {
    const draft = drafts[question.questionId] ?? "";
    return draft !== fieldValue(answerById.get(question.questionId));
  }).filter((question) => !skippedIds.has(question.questionId));

  async function save() {
    if (dirty.length === 0 || saving) return;
    setSaving(true);
    try {
      for (const question of dirty) {
        const value = drafts[question.questionId]?.trim() ?? "";
        if (value) await onAnswer(question.questionId, answerValue(question, value));
        // Saved: hand the field back to the server, so a later chat turn or
        // extraction that changes this answer is followed rather than sat on.
        edited.current.delete(question.questionId);
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <aside
      className={`form-drawer${open ? " open" : ""}`}
      id="form-drawer"
      aria-label="Request form view"
      aria-hidden={!open}
    >
      <div className="drawer-header">
        <div>
          <span className="eyebrow">Form view</span>
          <h2>Request details</h2>
        </div>
      </div>

      <div className="form-picker">
        <span>Choose form</span>
        <div className={`form-select-shell${pickerOpen ? " open" : ""}`} ref={pickerRef}>
          <button
            className="form-select-trigger"
            type="button"
            aria-haspopup="listbox"
            aria-controls="intake-form-select-menu"
            aria-expanded={pickerOpen}
            onClick={() => setPickerOpen((value) => !value)}
          >
            <span className="picker-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M7 3h10v4H7zM5 5h14v16H5zM8 11h8M8 15h6" /></svg>
            </span>
            <span className="form-select-label">{activeForm.label}</span>
            <svg className="picker-chevron" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4" /></svg>
          </button>
          {pickerOpen && (
            <div className="form-select-menu" id="intake-form-select-menu" role="listbox" aria-label="Choose a form">
              {availableForms.map((section) => {
                const selected = section.id === activeForm.id;
                const count = INTAKE_BANK.filter((question) =>
                  section.matches(question.questionId) && answerById.has(question.questionId),
                ).length;
                return (
                  <button
                    key={section.id}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    className={`form-select-option${selected ? " selected" : ""}`}
                    onClick={() => {
                      setSelectedForm(section.id);
                      setPickerOpen(false);
                    }}
                  >
                    <span className="form-option-icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24"><path d="M7 3h10v4H7zM5 5h14v16H5zM8 11h8M8 15h6" /></svg>
                    </span>
                    <span className="form-option-copy"><strong>{section.label}</strong><small>{section.description} · {count} answered</small></span>
                    <svg className="form-option-check" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3 3 7-7" /></svg>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      <div className="drawer-sync-note">
        <span className="sync-dot" aria-hidden="true" />
        Synced with this conversation
      </div>

      <form
        className="details-form"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <div className="form-scroll">
          <div className="form-section-heading">
            <span>{activeForm.label}</span>
            <h3>{activeForm.description}</h3>
            <p>These are the same questions and answers shared in the conversation. Every question shown here can be answered or changed.</p>
          </div>

          {visibleQuestions.map((question) => {
            const answer = answerById.get(question.questionId);
            const autofilled = answer ? isPrefill(answer) || answer.source === "confirmed" : false;
            const value = drafts[question.questionId] ?? fieldValue(answer);
            const common = {
              value,
              disabled: saving || busyQuestionId === question.questionId,
              onChange: (next: string) => edit(question.questionId, next),
            };

            return (
              <div className={`field${autofilled ? " autofilled" : ""}`} key={question.questionId}>
                <span className="form-question-id">{question.questionId === "request_type" ? "Request type" : question.questionId}</span>
                <label className="field-question" htmlFor={`form-${question.questionId}`}>{display(question.text)}</label>
                {question.type === "boolean" ? (
                  <select id={`form-${question.questionId}`} value={common.value} disabled={common.disabled} onChange={(e) => common.onChange(e.target.value)}>
                    <option value="">Select an answer</option>
                    <option value="true">Yes</option>
                    <option value="false">No</option>
                  </select>
                ) : question.type === "select" ? (
                  <select id={`form-${question.questionId}`} value={common.value} disabled={common.disabled} onChange={(e) => common.onChange(e.target.value)}>
                    <option value="">Select an answer</option>
                    {question.options.map((option) => <option key={option} value={option}>{option}</option>)}
                  </select>
                ) : question.type === "multiselect" ? (
                  <OptionChips
                    id={`form-${question.questionId}`}
                    label={question.text}
                    options={question.options}
                    value={common.value}
                    disabled={common.disabled}
                    multiple
                    onChange={common.onChange}
                  />
                ) : (
                  // A date question whose answer a date picker cannot hold
                  // ("Q4 2026", "on renewal") falls back to text. The picker
                  // would render blank and then overwrite the real answer with
                  // "" on the next save.
                  question.type === "date" && isDateInputValue(common.value) ? (
                    <input
                      id={`form-${question.questionId}`}
                      type="date"
                      value={toDateInputValue(common.value)}
                      disabled={common.disabled}
                      onChange={(e) => common.onChange(e.target.value)}
                    />
                  ) : (
                    <input
                      id={`form-${question.questionId}`}
                      type={question.type === "number" ? "number" : "text"}
                      value={common.value}
                      disabled={common.disabled}
                      placeholder="Enter your answer"
                      onChange={(e) => common.onChange(e.target.value)}
                    />
                  )
                )}
                {autofilled && answer && <AutofillDetails answer={answer} />}
              </div>
            );
          })}
        </div>

        <div className="form-footer">
          <p>{dirty.length ? `${dirty.length} unsaved ${dirty.length === 1 ? "change" : "changes"}` : "Changes are shared with chat."}</p>
          <button className="primary-button" type="submit" disabled={dirty.length === 0 || saving}>
            {saving ? "Saving…" : "Save changes"}
          </button>
        </div>
      </form>
    </aside>
  );
}
