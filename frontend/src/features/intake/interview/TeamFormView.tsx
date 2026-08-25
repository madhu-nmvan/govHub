import { useEffect, useMemo, useRef, useState } from "react";
import type { AgentState, Answer, TeamQuestion } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { asAsked } from "@/shared/lib/conversational";
import { SOURCE_BADGE, cn, coveragePartsLabel, formatRelevancePct, isPartialCoverage, relevanceColorVar, relevanceExplain, slaLabel } from "@/shared/lib/format";
import { IconFile } from "@/shared/ui/icons";
import { useSubmissionScores } from "@/shared/api/queries";
import { ScoreDials } from "@/features/intake/interview/ScoreDials";
import { isDateInputValue, toDateInputValue } from "@/shared/lib/dateField";
import { AutofillDetails } from "@/features/intake/interview/AutofillDetails";
import { OptionChips } from "@/features/intake/interview/OptionChips";

interface TeamFormViewProps {
  open: boolean;
  /** A question the submitter picked out of the chat's outstanding list. */
  focusQuestionId?: string | null;
  onFocusHandled?: () => void;
  sessionId: string;
  state: AgentState;
  currentQuestionId: string | null;
  busyQuestionId?: string | null;
  onAnswer: (questionId: string, value: unknown) => void | Promise<void>;
}

function fieldValue(answer: Answer | null): string {
  if (!answer || answer.value === null || answer.value === undefined) return "";
  return Array.isArray(answer.value) ? answer.value.join(", ") : String(answer.value);
}

function answerValue(question: TeamQuestion, value: string): unknown {
  if (question.type === "boolean") return value === "true";
  if (question.type === "number") return Number(value);
  if (question.type === "multiselect") {
    return value.split(",").map((item) => item.trim()).filter(Boolean);
  }
  return value.trim();
}

/** The demo form drawer, rebound to every activated team's real questionnaire. */
export function TeamFormView({
  open,
  focusQuestionId,
  onFocusHandled,
  sessionId,
  state,
  currentQuestionId,
  busyQuestionId,
  onAnswer,
}: TeamFormViewProps) {
  const teams = state.routing.triggered;
  const currentTeamId = state.teamQuestions.find((question) =>
    question.questionId === currentQuestionId,
  )?.appliesToTeams[0];
  const [selectedTeamId, setSelectedTeamId] = useState(currentTeamId ?? teams[0]?.teamId ?? "");
  const [pickerOpen, setPickerOpen] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  // Which fields the submitter has actually typed in. A ref, not state:
  // nothing renders from it, and it must be readable inside the sync effect
  // without making that effect depend on it and re-run on every keystroke.
  const edited = useRef<Set<string>>(new Set());

  /** One place every input goes through, so a field can never be changed
   * without also being marked as the submitter's. */
  function edit(questionId: string, value: string) {
    edited.current.add(questionId);
    setDrafts((current) => ({ ...current, [questionId]: value }));
  }
  const [saving, setSaving] = useState(false);
  const pickerRef = useRef<HTMLDivElement>(null);

  // Available from the moment routing settles — that is when the request
  // first HAS a quality and a risk.
  const activationScores = useSubmissionScores(sessionId, Boolean(sessionId) && state.routing.complete);

  const activeTeam = teams.find((team) => team.teamId === selectedTeamId) ?? teams[0];
  const visibleQuestions = useMemo(
    () => state.teamQuestions.filter((question) =>
      activeTeam ? question.appliesToTeams.includes(activeTeam.teamId) : false,
    ),
    [activeTeam, state.teamQuestions],
  );

  useEffect(() => {
    if (currentTeamId) setSelectedTeamId(currentTeamId);
  }, [currentTeamId]);

  // Taking someone to a question means putting it on screen, which is two
  // steps here: this drawer shows ONE team at a time, so a question belonging
  // to another team has no field to scroll to until that team is selected.
  //
  // Those steps cannot share a frame. Selecting the team is a state change, so
  // its fields do not exist until the render after it — a scroll issued in the
  // same pass finds nothing and would clear the request having done nothing
  // visible. So: select, and let `selectedTeamId` re-run this effect once the
  // field is really there. The request is only cleared once the scroll has
  // somewhere to land.
  useEffect(() => {
    if (!open || !focusQuestionId) return;
    const target = state.teamQuestions.find((question) => question.questionId === focusQuestionId);
    const owner = target?.appliesToTeams[0];
    if (owner && owner !== selectedTeamId) {
      setSelectedTeamId(owner);
      return;
    }

    const frame = requestAnimationFrame(() => {
      const field = document.getElementById(`team-form-${focusQuestionId}`);
      if (!field) return; // Still not rendered; a later pass will catch it.
      field.scrollIntoView({ behavior: "smooth", block: "center" });
      field.focus({ preventScroll: true });
      onFocusHandled?.();
    });
    return () => cancelAnimationFrame(frame);
  }, [open, focusQuestionId, selectedTeamId, state.teamQuestions, onFocusHandled]);

  // Mirror the server, except where the submitter is mid-edit.
  //
  // This used to seed each field ONCE (`if (!(id in next))`) and never look at
  // the server again. The form is half of a two-way surface — the same
  // question can be answered in chat — so a field seeded empty on mount stayed
  // empty forever after chat answered it, while `dirty` compared that stale
  // empty draft against the real answer and reported a phantom unsaved change.
  // Both halves of "the form doesn't sync" were that one line.
  //
  // Untouched fields therefore always track `existingAnswer`. A field the
  // submitter has actually typed in is left alone until it saves — pulling the
  // rug on someone mid-sentence because a chat turn landed would be a worse
  // bug than the one being fixed.
  useEffect(() => {
    setDrafts((current) => {
      const next = { ...current };
      let changed = false;
      for (const question of state.teamQuestions) {
        if (edited.current.has(question.questionId)) continue;
        // An unanswered question with a suggested default shows the
        // suggestion. This is the GOV Number: the hub assigns it, so a
        // required field demanding it up front left submitters inventing a
        // number or stalling on an otherwise finished form. It stays a
        // suggestion — it is not `edited`, and nothing reaches the server
        // until the submitter saves the field.
        const server = fieldValue(question.existingAnswer) || question.defaultValue || "";
        if (next[question.questionId] !== server) {
          next[question.questionId] = server;
          changed = true;
        }
      }
      return changed ? next : current;
    });
  }, [state.teamQuestions]);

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

  const dirty = visibleQuestions.filter((question) =>
    (drafts[question.questionId] ?? "") !== fieldValue(question.existingAnswer),
  );

  async function save() {
    if (!dirty.length || saving) return;
    setSaving(true);
    try {
      for (const question of dirty) {
        const value = drafts[question.questionId]?.trim() ?? "";
        if (value) await onAnswer(question.questionId, answerValue(question, value));
        // Saved: hand the field back to the server. If chat later changes this
        // answer, the form should follow it again rather than sitting on a
        // local copy of what was true at save time.
        edited.current.delete(question.questionId);
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <aside className={`form-drawer team-form-drawer${open ? " open" : ""}`} id="team-form-drawer" aria-label="Team questionnaire form view" aria-hidden={!open}>
      <div className="drawer-header">
        <div><span className="eyebrow">Form view</span><h2>Team questionnaires</h2></div>
      </div>

      <div className="form-picker">
        <span>Choose team</span>
        <div className={`form-select-shell${pickerOpen ? " open" : ""}`} ref={pickerRef}>
          <button className="form-select-trigger" type="button" aria-haspopup="listbox" aria-controls="team-form-select-menu" aria-expanded={pickerOpen} onClick={() => setPickerOpen((value) => !value)}>
            <span className="picker-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3" /><circle cx="17" cy="10" r="2.4" /><path d="M3.5 19c.3-3.5 2.2-5.5 5.5-5.5s5.2 2 5.5 5.5M14.2 14.2c3.5-.6 5.8 1.1 6.3 4.3" /></svg></span>
            <span className="form-select-label">{activeTeam?.teamName ?? "No team selected"}</span>
            <svg className="picker-chevron" viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4" /></svg>
          </button>
          {pickerOpen && (
            <div className="form-select-menu" id="team-form-select-menu" role="listbox" aria-label="Choose a governance team">
              {teams.map((team) => {
                const questions = state.teamQuestions.filter((question) => question.appliesToTeams.includes(team.teamId));
                const answered = questions.filter((question) => question.existingAnswer !== null).length;
                const selected = team.teamId === activeTeam?.teamId;
                return (
                  <button key={team.teamId} type="button" role="option" aria-selected={selected} className={`form-select-option${selected ? " selected" : ""}`} onClick={() => { setSelectedTeamId(team.teamId); setPickerOpen(false); }}>
                    <span className="form-option-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3" /><path d="M5 20c.4-4.2 2.8-6.5 7-6.5s6.6 2.3 7 6.5" /></svg></span>
                    <span className="form-option-copy"><strong>{team.teamName}</strong><small>{answered} of {questions.length} answered{slaLabel(team) ? ` · ${slaLabel(team)}` : ""}</small></span>
                    <svg className="form-option-check" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3 3 7-7" /></svg>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      {/* One place for the uploads, under Choose team. Every autofilled answer
            used to repeat the whole SOURCE DOCUMENT block, so a deck that filled
            forty answers printed its own filename forty times and pushed the
            actual evidence quote down the card. The filename belongs to the
            request; only the quote belongs to the answer. */}
        {state.documents.length > 0 && (
          <section className="form-documents" aria-label="Your documents">
            <span className="form-documents-title">Your documents</span>
            <ul>
              {state.documents.map((document) => (
                <li key={document.documentId}>
                  <IconFile size={13} />
                  <span>{document.filename}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        {/* The two numbers that justify the whole exercise, beside the
            questions that move them. They used to live inside the activation
            message in the chat, which made a past message re-render as the
            scores changed — a transcript that edits itself is not a record of
            what was said, and a submitter answering question thirty could no
            longer see them at all without scrolling back to the top.

            NESTED inside .form-picker on purpose: .form-drawer is a four-row
            grid, and a fifth top-level child lands on top of the questions. */}
        {activationScores.data && (
          <section className="form-scores" aria-label="Submission scores">
            <ScoreDials
              quality={activationScores.data.quality}
              risk={activationScores.data.risk}
              compact
              tooltipPlacement="bottom-end"
            />
          </section>
        )}
      </div>

      <div className="drawer-sync-note"><span className="sync-dot" aria-hidden="true" />Synced with this conversation</div>

      <form className="details-form" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <div className="form-scroll">
          <div className="form-section-heading">
            <span>{activeTeam?.engagement ?? "Team"}</span>
            <h3>{activeTeam?.teamName ?? "Team questions"}</h3>
            <p>{visibleQuestions.length} applicable questions · every question remains visible here.</p>
          </div>

          {visibleQuestions.length ? visibleQuestions.map((question) => {
            const answer = question.existingAnswer;
            const prefill = answer ? isPrefill(answer) : false;
            const autofilled = answer ? prefill || answer.source === "confirmed" : false;
            const value = drafts[question.questionId] ?? fieldValue(answer);
            const disabled = saving || busyQuestionId === question.questionId;
            return (
              <div className={`field team-form-field${autofilled ? " autofilled" : ""}`} key={question.questionId}>
                <span className="team-form-question-id">{question.questionId}</span>
                <label className="field-question" htmlFor={`team-form-${question.questionId}`}>{asAsked(question.text, question.kind)}</label>
                {question.type === "boolean" ? (
                  <select id={`team-form-${question.questionId}`} value={value} disabled={disabled} onChange={(event) => edit(question.questionId, event.target.value)}>
                    <option value="">Select an answer</option><option value="true">Yes</option><option value="false">No</option>
                  </select>
                ) : question.type === "select" ? (
                  <select id={`team-form-${question.questionId}`} value={value} disabled={disabled} onChange={(event) => edit(question.questionId, event.target.value)}>
                    <option value="">Select an answer</option>{question.options.map((option) => <option key={option} value={option}>{option}</option>)}
                  </select>
                ) : question.type === "multiselect" ? (
                  <OptionChips
                    id={`team-form-${question.questionId}`}
                    label={asAsked(question.text, question.kind)}
                    options={question.options}
                    value={value}
                    disabled={disabled}
                    multiple
                    onChange={(next) => edit(question.questionId, next)}
                  />
                ) : (
                  // See IntakeFormView: a date input silently blanks anything
                  // that is not yyyy-MM-dd, so values it cannot hold stay text.
                  question.type === "date" && isDateInputValue(value) ? (
                    <input id={`team-form-${question.questionId}`} type="date" value={toDateInputValue(value)} disabled={disabled} onChange={(event) => edit(question.questionId, event.target.value)} />
                  ) : (
                    <input id={`team-form-${question.questionId}`} type={question.type === "number" ? "number" : "text"} value={value} disabled={disabled} placeholder="Enter your answer" onChange={(event) => edit(question.questionId, event.target.value)} />
                  )
                )}

                {autofilled && answer && <AutofillDetails answer={answer} />}

                {/* What is on record for this question, and how well it was
                    judged to answer it.
                    Shown for EVERY answered question, not just the autofilled
                    ones. The score used to appear only under a document
                    prefill, which is backwards: a submitter reviewing the full
                    questionnaire before sealing is checking exactly the
                    answers a reviewer will query, and the weak ones are as
                    likely to be their own typing as the extractor's. Unlike
                    the chat transcript — where a percentage under every bubble
                    reads as being graded turn by turn — this IS the review
                    surface, so the number belongs on the page rather than
                    behind a hover. */}
                {answer && !autofilled && answer.value !== null && answer.value !== undefined && (
                  <div className="team-form-recorded">
                    <span className={cn("bd", SOURCE_BADGE[answer.source].className)}>
                      <span className="dot" />
                      {SOURCE_BADGE[answer.source].label}
                    </span>
                    {answer.relevanceScore !== null && answer.relevanceScore !== undefined && (
                      <span className="team-form-rel" title={relevanceExplain(answer.relevanceScore)}>
                        Match{" "}
                        <b style={{ color: relevanceColorVar(answer.relevanceScore) }}>
                          {formatRelevancePct(answer.relevanceScore)}
                        </b>
                      </span>
                    )}
                    {isPartialCoverage(answer.coverage) && (
                      <span
                        className="bd d-chk"
                        title={`${coveragePartsLabel(answer.coverage!)} — the chat will follow up for the rest.`}
                      >
                        <span className="dot" />Partial
                      </span>
                    )}
                  </div>
                )}
              </div>
            );
          }) : <div className="team-form-empty">This activated team has no additional questions for this request.</div>}
        </div>

        <div className="form-footer">
          <p>{dirty.length ? `${dirty.length} unsaved ${dirty.length === 1 ? "change" : "changes"}` : "Changes are shared with chat."}</p>
          <button className="primary-button" type="submit" disabled={!dirty.length || saving}>{saving ? "Saving…" : "Save changes"}</button>
        </div>
      </form>
    </aside>
  );
}
