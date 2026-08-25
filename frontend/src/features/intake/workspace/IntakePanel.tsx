import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { AgentState, ChatTurn, WorkspaceIdentity } from "@/shared/api/types";
import { DocumentPanel } from "@/features/intake/documents/DocumentPanel";
import { IntakeChat } from "@/features/intake/interview/IntakeChat";
import { IntakeFormView } from "@/features/intake/interview/IntakeFormView";
import { useStickToBottom } from "@/shared/lib/useStickToBottom";
import { ErrorBanner } from "@/shared/ui/Feedback";
import { formatSla } from "@/shared/lib/format";
import { GOVERNANCE_ASSISTANT_LABEL, NEW_REQUEST_LABEL, PHASE_LANGUAGE, routingSummary } from "@/shared/lib/uiLanguage";

interface IntakePanelProps {
  identity: WorkspaceIdentity;
  submissionLabel: string;
  state: AgentState;
  lastTurn: ChatTurn | null;
  thinking?: boolean;
  busy: boolean;
  pendingQuestionId: string | null;
  errorMessage: string | null;
  uploading?: boolean;
  onAnswer: (questionId: string, value: unknown) => void | Promise<void>;
  onFreeText: (text: string) => void;
  onFiles?: (files: File[]) => void;
  banner?: ReactNode;
  /** Phase-specific work stays inside the conversation instead of replacing
   * the workspace with a new page. */
  phaseContent?: ReactNode;
}

function StatusStageIcon({ index }: { index: number }) {
  const paths = [
    <g key="intake"><circle cx="12" cy="12" r="9" /><path d="M9.7 9a2.4 2.4 0 1 1 3.5 2.1c-.8.4-1.2.9-1.2 1.9M12 16.7h.01" /></g>,
    <g key="teams"><circle cx="9" cy="8" r="3" /><circle cx="17" cy="10" r="2.4" /><path d="M3.5 19c.3-3.5 2.2-5.5 5.5-5.5s5.2 2 5.5 5.5M14.2 14.2c3.5-.6 5.8 1.1 6.3 4.3" /></g>,
    <g key="finalize"><path d="M5 12.5 9.2 17 19 7" /><path d="M5 5h8M5 9h5" /></g>,
    <path key="dispatched" d="M6 21V4m0 1h11l-2 4 2 4H6" />,
  ];
  return <svg viewBox="0 0 24 24">{paths[index]}</svg>;
}

export function IntakePanel({
  identity,
  submissionLabel,
  state,
  lastTurn,
  thinking,
  busy,
  pendingQuestionId,
  errorMessage,
  uploading,
  onAnswer,
  onFreeText,
  onFiles,
  banner,
  phaseContent,
}: IntakePanelProps) {
  const question = state.currentQuestion;
  const documentRequired = state.documents.length === 0 && !uploading;
  const [formOpen, setFormOpen] = useState(false);
  const [statusOpen, setStatusOpen] = useState(false);
  const [selectedStatusStage, setSelectedStatusStage] = useState(0);
  const [attachmentOpen, setAttachmentOpen] = useState(false);
  const [message, setMessage] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const statusRef = useRef<HTMLDivElement>(null);
  const { ref: scrollRef, pin, stickNow } = useStickToBottom<HTMLDivElement>();
  const onContentChange = useCallback(() => pin(false), [pin]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      if (attachmentOpen) setAttachmentOpen(false);
      else if (statusOpen) setStatusOpen(false);
      else if (formOpen) setFormOpen(false);
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [attachmentOpen, formOpen, statusOpen]);

  useEffect(() => {
    function closeStatus(event: MouseEvent) {
      if (!statusRef.current?.contains(event.target as Node)) setStatusOpen(false);
    }
    document.addEventListener("mousedown", closeStatus);
    return () => document.removeEventListener("mousedown", closeStatus);
  }, []);

  function send(text = message) {
    const value = text.trim();
    if (!value || busy) return;
    setMessage("");
    stickNow();
    onFreeText(value);
    requestAnimationFrame(() => {
      if (inputRef.current) inputRef.current.style.height = "auto";
    });
  }

  const total = state.progress.asked + state.progress.remaining;
  const capturedPercent = total === 0 ? 0 : Math.round((state.progress.asked / total) * 100);
  const phaseIndex = {
    INTAKE: 0,
    CONFIRM_INTAKE: 0,
    TEAM_QUESTIONS: 1,
    SEAL: 2,
    DISPATCHED: 3,
  }[state.phase];
  const statusStages = [
    { label: PHASE_LANGUAGE.INTAKE.label, detail: "Let's start the intake process" },
    { label: PHASE_LANGUAGE.TEAM_QUESTIONS.label, detail: PHASE_LANGUAGE.TEAM_QUESTIONS.detail },
    { label: PHASE_LANGUAGE.SEAL.label, detail: PHASE_LANGUAGE.SEAL.detail },
    { label: PHASE_LANGUAGE.DISPATCHED.label, detail: PHASE_LANGUAGE.DISPATCHED.detail },
  ];

  useEffect(() => {
    setSelectedStatusStage(Math.min(phaseIndex, statusStages.length - 1));
  }, [phaseIndex, statusStages.length]);

  const machineAnswers = state.answers.filter((answer) =>
    answer.source === "doc_extracted" || answer.source === "ai_inferred",
  ).length;
  const reusedAnswers = state.answers.filter((answer) => answer.source === "cascaded").length;
  const approvers = state.routing.triggered.filter((team) => team.engagement === "approver").length;
  const informed = state.routing.triggered.length - approvers;
  const highRisk = state.routing.triggered.filter((team) => team.riskTier === "HIGH").length;
  const teamsDecided = state.routing.triggered.length + state.routing.ruledOut.length;
  const longestReview = state.routing.triggered.reduce<(typeof state.routing.triggered)[number] | null>(
    (slowest, team) => (!slowest || team.slaHours > slowest.slaHours ? team : slowest),
    null,
  );
  const estimatedMinutes = Math.max(1, Math.round((state.progress.remaining * 25) / 60));
  const contributionFor = (filename: string) => state.answers.filter((answer) =>
    answer.provenance?.startsWith(`document:${filename}`),
  ).length;

  return (
    <div className={`submitter-intake-shell${formOpen ? " form-open" : ""}`}>
        <IntakeFormView
          open={formOpen}
          answers={state.answers}
        skipped={state.skipped}
        busyQuestionId={pendingQuestionId}
        onAnswer={onAnswer}
      />

      <main className="guided-workspace">
        <header className="guided-topbar">
          <div className="title-block">
            <button
              className="form-toggle"
              type="button"
              aria-controls="form-drawer"
              aria-expanded={formOpen}
              aria-label="Toggle form view"
              title="Toggle form view"
              onClick={() => setFormOpen((open) => !open)}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18H6zM9 8h6M9 12h6M9 16h4" /></svg>
            </button>
            <div className="title-copy">
              <div className="channel-title"><h1>{NEW_REQUEST_LABEL}</h1></div>
            </div>
          </div>

          <div className="status-wrap" ref={statusRef}>
            <button
              className="status-snapshot"
              type="button"
              aria-label="Request progress"
              aria-controls="intake-status-panel"
              aria-expanded={statusOpen}
              onClick={() => setStatusOpen((open) => !open)}
            >
              <span className="status-dot" aria-hidden="true" />
              <span className="status-snapshot-copy">
                <strong>{PHASE_LANGUAGE[state.phase].activeLabel}</strong>
                <small>Open request status</small>
              </span>
              <span className="status-snapshot-action"><span>View status</span><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4" /></svg></span>
            </button>
            {statusOpen && (
              <section className="status-panel" id="intake-status-panel" aria-label="Request progress details">
                <div className="status-panel-header">
                  <div><span className="eyebrow">Current request</span><h2>{submissionLabel}</h2></div>
                  <span className="status-pill">Draft</span>
                </div>

                <div className="status-section-label">Request progress</div>
                <div className="approval-stages">
                  <div className="approval-rail" role="tablist" aria-label="Request stages">
                    {statusStages.map((stage, index) => {
                      const complete = index < phaseIndex;
                      const active = index === phaseIndex;
                      const selected = index === selectedStatusStage;
                      return (
                        <button
                          key={stage.label}
                          type="button"
                          role="tab"
                          className={`approval-rail-step${active ? " active" : ""}${complete ? " complete" : ""}${selected ? " selected" : ""}`}
                          aria-selected={selected}
                          aria-controls={`intake-status-stage-${index}`}
                          tabIndex={selected ? 0 : -1}
                          onClick={() => setSelectedStatusStage(index)}
                        >
                          <span className="stage-icon" aria-hidden="true"><StatusStageIcon index={index} /></span>
                          <strong>{stage.label}</strong>
                        </button>
                      );
                    })}
                  </div>

                  <div className="approval-stage-panels">
                    <section
                      className={`approval-stage${selectedStatusStage === phaseIndex ? " active" : ""}${selectedStatusStage < phaseIndex ? " complete" : ""}`}
                      id={`intake-status-stage-${selectedStatusStage}`}
                      role="tabpanel"
                    >
                      <div className="stage-panel-meta">
                        <span>{statusStages[selectedStatusStage].detail}</span>
                        <time>{selectedStatusStage < phaseIndex ? "Complete" : selectedStatusStage === phaseIndex ? "In progress" : "Pending"}</time>
                      </div>

                      {selectedStatusStage === 0 && (
                        <div className="stage-content">
                          <div className="overall-progress">
                            <div><span>Question progress</span><strong>{state.progress.asked} of {total} questions answered</strong></div>
                            <span>{capturedPercent}%</span>
                          </div>
                          <div className="progress-track overall-track" aria-hidden="true"><span style={{ width: `${capturedPercent}%` }} /></div>
                          <div className="status-fact-grid">
                            <div><span>Still to answer</span><strong>{state.progress.remaining}</strong></div>
                            <div><span>Estimated time</span><strong>~{estimatedMinutes} min</strong></div>
                          </div>
                          {(machineAnswers > 0 || reusedAnswers > 0 || state.routing.ruledOut.length > 0) && (
                            <div className="status-info-block done-for-you">
                              <span>Done for you</span>
                              <ul>
                                {state.routing.ruledOut.length > 0 && <li><b>{state.routing.ruledOut.length}</b> teams not involved</li>}
                                {machineAnswers > 0 && <li><b>{machineAnswers}</b> answers read from documents</li>}
                                {reusedAnswers > 0 && <li><b>{reusedAnswers}</b> questions filled from earlier answers</li>}
                              </ul>
                            </div>
                          )}
                          <div className="status-info-block">
                            <span>Evidence</span>
                            {state.documents.length ? (
                              <div className="status-info-list evidence-list">{state.documents.map((document) => {
                                const contributions = contributionFor(document.filename);
                                return <small key={document.documentId}><b>{document.filename}</b><span>{contributions ? `${contributions} answers` : document.extractionStatus}</span></small>;
                              })}</div>
                            ) : <p>A charter or architecture deck can pre-fill answers instead of asking.</p>}
                          </div>
                        </div>
                      )}

                      {selectedStatusStage === 1 && (
                        <div className="stage-content">
                          <div className="status-fact-grid">
                            <div><span>Teams activated</span><strong>{state.routing.triggered.length}</strong></div>
                            <div><span>Must decide</span><strong>{approvers}</strong></div>
                            <div><span>Kept informed</span><strong>{informed}</strong></div>
                            <div><span>High risk</span><strong>{highRisk}</strong></div>
                          </div>
                          <div className="status-info-block">
                            <span>Team selection</span>
                            <div className="status-resolution-row"><b>{teamsDecided} of {state.progress.teamsTotal} teams checked</b><span>{state.routing.undecided.length} still checking</span></div>
                          </div>
                          {longestReview ? (
                            <div className="status-info-block">
                              <span>Longest review</span>
                              <div className="status-resolution-row"><b>{longestReview.teamName}</b><span>{formatSla(longestReview.slaHours)}</span></div>
                            </div>
                          ) : <p className="stage-message">Team questions appear as soon as GovHub knows which teams are needed.</p>}
                          {state.routing.complete && <div className="routing-completed">✓ {routingSummary(state)}</div>}
                        </div>
                      )}

                      {selectedStatusStage === 2 && (
                        <div className="stage-content">
                          <p className="stage-message">Check the answers and activated teams, then submit the request.</p>
                        </div>
                      )}

                      {selectedStatusStage === 3 && (
                        <div className="stage-content">
                          <div className="status-fact-grid">
                            <div><span>Ticket</span><strong>{state.ticketId ?? "Pending"}</strong></div>
                          </div>
                          <p className="stage-message">{state.ticketId ? "The review teams received the request and their clocks started together." : "Submitting sends the request to every activated team and starts their clocks together."}</p>
                        </div>
                      )}
                    </section>
                  </div>
                </div>
              </section>
            )}
          </div>
        </header>

        <section className="guided-conversation" ref={scrollRef} aria-label="Guided intake conversation" aria-live="polite">
          <div className="conversation-inner">
            <div className="date-divider"><span>Today</span></div>
            {!documentRequired && banner}
            {errorMessage && <ErrorBanner message={errorMessage} />}
            <IntakeChat
              identity={identity}
              state={state}
              question={question}
              lastQuestion={lastTurn?.question ?? null}
              lastMessage={lastTurn?.message ?? null}
              lastReply={lastTurn?.reply ?? null}
              lastCaptured={lastTurn?.captured}
              thinking={thinking}
              documentRequired={documentRequired}
              extracting={uploading}
              busy={busy}
              onAnswer={onAnswer}
              onContentChange={onContentChange}
            />
            {documentRequired && onFiles && (
              <section className="mandatory-document-upload" aria-label="Required solution documents">
                <DocumentPanel documents={[]} solutionOverview onFiles={onFiles} />
              </section>
            )}
            {phaseContent && <div className="continuous-phase-content">{phaseContent}</div>}
          </div>
        </section>


        {!documentRequired && !uploading && <footer className="composer-area">
          {attachmentOpen && onFiles && (
            <section className="attachment-menu" aria-label="Document autofill">
              <label className="upload-dropzone" htmlFor="intake-document-upload">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 14v5h14v-5" /></svg>
                <strong>Drag and drop a document</strong>
                <small>or click to browse</small>
              </label>
              <input
                ref={fileRef}
                id="intake-document-upload"
                type="file"
                accept=".docx,.pptx,.pdf"
                multiple
                hidden
                onChange={(event) => {
                  const files = Array.from(event.target.files ?? []);
                  event.target.value = "";
                  if (files.length) onFiles(files);
                  setAttachmentOpen(false);
                }}
              />
            </section>
          )}
          <div className="composer">
            <button
              className="attach-button"
              type="button"
              disabled={!onFiles || busy}
              aria-label="Attach a document to autofill answers"
              aria-expanded={attachmentOpen}
              title="Attach a document to autofill answers"
              onClick={() => setAttachmentOpen((open) => !open)}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5 12 20a6 6 0 0 1-8.5-8.5l9-9a4 4 0 0 1 5.7 5.7l-9 9a2 2 0 1 1-2.9-2.8l8.4-8.5" /></svg>
            </button>
            <textarea
              ref={inputRef}
              rows={1}
              value={message}
              disabled={busy}
              placeholder={`Message ${GOVERNANCE_ASSISTANT_LABEL}…`}
              onChange={(event) => {
                setMessage(event.target.value);
                event.target.style.height = "auto";
                event.target.style.height = `${Math.min(event.target.scrollHeight, 100)}px`;
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  send();
                }
              }}
            />
            <button className="send-button" type="button" disabled={busy || !message.trim()} aria-label="Send message" onClick={() => send()}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 4 16 8-16 8 3-8-3-8ZM7 12h13" /></svg>
            </button>
          </div>
          <p className="privacy-note">Do not enter member-level PHI</p>
        </footer>}
      </main>
    </div>
  );
}
