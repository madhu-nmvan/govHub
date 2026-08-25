import { useState } from "react";
import { useParams } from "react-router-dom";
import { cn, formatAnswerValue, formatRelevancePct, formatSla, plural, relevanceColorVar, relevanceExplain } from "@/shared/lib/format";
import { display } from "@/shared/lib/questionText";
import { AppShell } from "@/shared/layout/AppShell";
import { ReviewerRoleNavigation } from "@/shared/layout/RoleNavigationMenus";
import { SlaMeter } from "@/features/review/SlaMeter";
import { StatRail } from "@/shared/layout/StatusRail";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";
import { IconCheck, IconFile, IconPause, IconX } from "@/shared/ui/icons";
import { useAccounts, useClarify, useDecide, useReviewPackage, useStartReview } from "@/features/review/hooks";
import type { TeamPanel } from "@/features/review/api";
import { REVIEW_STATE_LABEL } from "@/shared/lib/uiLanguage";
import { HOLD_REASONS, holdReasonLabel } from "@/features/review/reasonOptions";

/**
 * The whole request, for one reviewer (REV-04, REV-13).
 *
 * The spec's demand that a reviewer sees EVERY activated team's questionnaire
 * — not only their own — is the structural choice here. One team's answers
 * routinely inform another's, and a reviewer who has to ask the submitter for
 * something a neighbouring team already collected is exactly the waste the
 * hub exists to remove. So reading is wide and acting is narrow: the other
 * teams' panels have no controls at all.
 *
 * Opening this page changes nothing. Picking it up is its own button, because
 * the spec is explicit that viewing must never move a state or start a clock.
 */

const STATE_TONE: Record<string, string> = {
  not_started: "gy",
  in_progress: "bl",
  waiting_on_submitter: "am",
  on_hold_tfl: "am",
  decided: "gn",
};

function AnswerRow({ a }: { a: { text: string; value: unknown; source: string; relevanceScore: number | null; provenance: string | null } }) {
  return (
    <div className="rv-ans">
      <div className="rv-ans-q">{display(a.text)}</div>
      <div className="rv-ans-v">{formatAnswerValue(a.value)}</div>
      <div className="rv-ans-meta">
        {/* Provenance on every answer is a REV-04 requirement: a reviewer has
            to be able to tell what the submitter stated from what a model
            read out of a deck. */}
        <span className="rv-src">{a.source.replace(/_/g, " ")}</span>
        {a.relevanceScore !== null && (
          <span className="rv-score" style={{ color: relevanceColorVar(a.relevanceScore) }} title={relevanceExplain(a.relevanceScore)}>
            Match {formatRelevancePct(a.relevanceScore)}
          </span>
        )}
        {a.provenance && <span className="rv-prov">{a.provenance}</span>}
      </div>
    </div>
  );
}

function TeamCard({ team, forceOpen }: { team: TeamPanel; forceOpen?: boolean }) {
  // Your own team's card has no collapse: it is the work, not a disclosure.
  const [open, setOpen] = useState(team.isMine);
  const shown = forceOpen || open;
  return (
    <section className={cn("rv-team", team.isMine && "mine")}>
      <button
        className={cn("rv-team-head", forceOpen && "fixed")}
        onClick={() => !forceOpen && setOpen((v) => !v)}
      >
        <span className="rv-team-name">
          {team.teamName}
          {team.isMine && <em>your team</em>}
        </span>
        <span className={cn("rv-state", STATE_TONE[team.state])}>{team.state === "decided" ? `Decided (${team.decision === "rejected" ? "Rejected" : "Approved"})` : REVIEW_STATE_LABEL[team.state]}</span>
        <span className="rv-team-sla">
          {team.clockApplies ? formatSla(team.slaHours) : "Kept informed"}
        </span>
        <span className="qcol-n">{team.questions.length}</span>
      </button>
      {/* The full clock, on your own card only. On someone else's it would be
          a number you cannot act on. */}
      {forceOpen && <SlaMeter sla={team.sla} />}
      {shown && (
        <div className="rv-team-body">
          {team.decision && (
            <div className={cn("rv-verdict", team.decision)}>
              <b>{team.decision === "approved" ? "Decided (Approved)" : "Decided (Rejected)"}</b>
              {team.decisionReasonLabel && <span>{team.decisionReasonLabel}</span>}
              {team.decisionNote && <em>{team.decisionNote}</em>}
            </div>
          )}
          {/* REV-05: the team's own criteria, one click away rather than
              somewhere else entirely. REV-02: how this team is worked, so a
              reviewer knows whether it is theirs or the group's. */}
          {(team.controlsUrl || team.isMine) && (
            <div className="rv-team-meta">
              <span className="rv-routing">
                {team.routingModel === "assignee"
                  ? "Assigned reviewer"
                  : "Whole group — any member may act"}
              </span>
              {team.controlsUrl && (
                <a
                  className="rv-controls"
                  href={team.controlsUrl}
                  target="_blank"
                  rel="noreferrer"
                >
                  {team.controlsLabel ?? "Team controls"} ↗
                </a>
              )}
            </div>
          )}

          {team.questions.length === 0 ? (
            <p className="rv-team-none">This team asked no questions on this request.</p>
          ) : (
            team.questions.map((q) => <AnswerRow key={q.questionId} a={q} />)
          )}
        </div>
      )}
    </section>
  );
}

export function ReviewRequest() {
  const { submissionId = "" } = useParams();
  const { data: accounts } = useAccounts();
  const { data: pkg, isLoading, isError, error } = useReviewPackage(submissionId);

  const start = useStartReview(submissionId);
  const decide = useDecide(submissionId);
  const clarify = useClarify(submissionId);

  const [question, setQuestion] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [holding, setHolding] = useState(false);

  // Informed teams never decide, so counting them would leave the ring stuck
  // below 100% on a request where every approver has signed off.
  const approvers = (pkg?.teams ?? []).filter((t) => t.clockApplies);
  const teamTotal = approvers.length;
  const teamDecided = approvers.filter((t) => t.state === "decided").length;

  const shell = (children: React.ReactNode) => (
    <AppShell
      showHeader={false}
      crumb={
        <>
          <b>Review</b>
          <span>·</span>
          <span>{pkg?.ticketId ?? submissionId.slice(0, 8)}</span>
        </>
      }
      sidebar={<ReviewerRoleNavigation active="queue" />}
      aside={
        // How far the WHOLE request has got, not just my team's part —
        // a reviewer deciding in isolation is what this hub exists to fix.
        <StatRail
          ringPct={teamTotal ? (teamDecided / teamTotal) * 100 : null}
          ringLabel="Decided"
          pods={[
            { value: teamTotal, label: "TEAMS" },
            { value: teamTotal - teamDecided, label: "OPEN", color: "var(--amb)" },
            { value: teamDecided, label: "DONE", color: "var(--grn)" },
          ]}
        />
      }
    >
      {children}
    </AppShell>
  );

  if (isLoading) return shell(<div className="cv"><LoadingBlock label="Loading the request…" /></div>);
  if (isError || !pkg) {
    return shell(
      <div className="cv">
        <ErrorBanner message={(error as Error)?.message ?? "Could not load this request."} />
      </div>,
    );
  }

  const mine = pkg.myTeam;
  const others = pkg.teams.filter((t) => !t.isMine);
  const busy = start.isPending || decide.isPending || clarify.isPending;
  const actionError =
    (decide.error as Error | null)?.message ?? (clarify.error as Error | null)?.message ?? null;

  return shell(
    <>
      <div className="chead">
        <div className="r1">
          <div>
            <div className="ti">Governance request</div>
            <div className="mt">
              {pkg.ticketId} · {pkg.teams.length} {plural(pkg.teams.length, "team")} activated · {pkg.answers.length}{" "}
              answers on record · {pkg.documents.length} {plural(pkg.documents.length, "document")}
            </div>
          </div>
          {mine && <span className={cn("rv-state lg", STATE_TONE[mine.state])}>{mine.state === "decided" ? `Decided (${mine.decision === "rejected" ? "Rejected" : "Approved"})` : REVIEW_STATE_LABEL[mine.state]}</span>}
        </div>
      </div>

      <div className="cv">
        <div className="stage rv-stage">
          <div className="rv-main">
            {actionError && <ErrorBanner message={actionError} />}

            {mine?.state === "not_started" && (
              <div className="rv-pickup">
                <div>
                  <b>Nobody on your team has picked this up.</b>
                  <span>
                    Opening it changes nothing — starting the review is a
                    deliberate action, and it records you as the reviewer.
                  </span>
                </div>
                <button className="cgate-go" disabled={busy} onClick={() => start.mutate()}>
                  Start review
                </button>
              </div>
            )}

            {mine?.state === "waiting_on_submitter" && (
              <div className="rv-waiting">
                <b>Waiting on the submitter.</b>
                <span>
                  Your clock keeps running and your due date does not move.
                  The wait is recorded against them, not against you.
                </span>
              </div>
            )}

            {pkg.clarifications.length > 0 && (
              <section className="rv-clars">
                <span className="qmap-lbl">Clarifications</span>
                {pkg.clarifications.map((c) => (
                  <div key={c.clarificationId} className={cn("rv-clar", c.status)}>
                    <div className="rv-clar-q">{c.question}</div>
                    {c.status === "answered" ? (
                      <div className="rv-clar-a">{formatAnswerValue(c.answer)}</div>
                    ) : (
                      <div className="rv-clar-pending">Waiting on the submitter…</div>
                    )}
                  </div>
                ))}
              </section>
            )}


            {pkg.documents.length > 0 && (
              <>
                <span className="qmap-lbl">Attachments</span>
                <div className="rv-docs">
                  {pkg.documents.map((d) => (
                    <span className="rv-doc" key={d.documentId}>
                      <IconFile size={11} />
                      {d.filename}
                    </span>
                  ))}
                </div>
              </>
            )}

            {/* YOUR team, and nothing else expanded.
                REV-04/REV-13 ask for every team's questionnaire on this
                screen, and the reason is real — one team routinely re-asks
                what another already collected. But on a request touching 13
                teams that meant scrolling 157 questions to reach your 7, and
                a requirement that makes the screen unusable is not being met
                by rendering it. Yours is the working surface; the rest stay
                one click away, which keeps the "asked once" value without
                making it your problem to sift. */}
            {mine && (
              <>
                <span className="qmap-lbl">Your questions · {mine.teamName}</span>
                <TeamCard team={mine} forceOpen />
              </>
            )}

            {/* The request itself, as context beneath the work. Collapsed:
                166 answers is a document, not a panel, and a reviewer who
                wants it will open it deliberately. */}
            <details className="rv-others rv-intake">
              <summary>
                The request · {pkg.answers.length} intake{" "}
                {plural(pkg.answers.length, "answer")}
                <em>— what the submitter told every team</em>
              </summary>
              <div className="rv-answers">
                {pkg.answers.map((a) => (
                  <AnswerRow key={a.questionId} a={a} />
                ))}
              </div>
            </details>

            {others.length > 0 && (
              <details className="rv-others">
                <summary>
                  What {others.length} other {plural(others.length, "team")}{" "}
                  {others.length === 1 ? "has" : "have"} collected
                  <em>— reference only; you decide for {mine?.teamName ?? "your team"} alone</em>
                </summary>
                {others.map((t) => (
                  <TeamCard key={t.teamId} team={t} />
                ))}
              </details>
            )}
          </div>

          {/* Acting is scoped to your own team, so the controls live in one
              place rather than beside each team's panel. */}
          <aside className="rv-act">
            {!mine ? (
              <div className="rv-act-none">
                Your team is not activated on this request. You can read it, but
                only an activated team can act.
              </div>
            ) : !mine.clockApplies ? (
              <div className="rv-act-none">
                Your team is <b>informed</b> on this request. You can see
                everything; no decision from you gates it, and no clock runs.
              </div>
            ) : mine.state === "waiting_on_submitter" || mine.state === "on_hold_tfl" ? (
              <div className="rv-act-none">
                <b>{mine.state === "on_hold_tfl" ? "On hold with the Task Force Lead" : "Waiting on the submitter"}</b>
                <br />Your team clock keeps running. Decision actions return when the blocker is resolved.
              </div>
            ) : mine.state === "decided" ? (
              <div className={cn("rv-verdict", mine.decision)}>
                <b>You {mine.decision} this</b>
                {mine.decisionReasonLabel && <span>{mine.decisionReasonLabel}</span>}
                {mine.decisionNote && <em>{mine.decisionNote}</em>}
              </div>
            ) : (
              <>
                <div className="rv-act-block">
                  <span className="qmap-lbl">Ask the submitter</span>
                  <p className="rv-act-hint">
                    Sending a question pauses your clock in the same step and
                    resumes it when the submitter answers.
                  </p>
                  <textarea
                    className="rv-textarea"
                    rows={3}
                    value={question}
                    disabled={busy}
                    placeholder="What do you need from them?"
                    onChange={(e) => setQuestion(e.target.value)}
                  />
                  <button
                    className="rv-btn amber"
                    disabled={busy || !question.trim()}
                    onClick={() => clarify.mutate(
                      { questionText: question.trim(), target: "submitter" },
                      { onSuccess: () => setQuestion("") },
                    )}
                  >
                    Send clarification
                  </button>
                </div>

                <div className="rv-act-block">
                  <span className="qmap-lbl">Decide for {mine.teamName}</span>
                  {!rejecting && !holding ? (
                    <>
                      <button
                        className="rv-btn green"
                        disabled={busy}
                        onClick={() => decide.mutate({ decision: "approved" })}
                      >
                        <IconCheck size={12} /> Approve
                      </button>
                      <button className="rv-btn red" disabled={busy} onClick={() => { setRejecting(true); setReason(""); setNote(""); }}>
                        <IconX size={12} /> Reject
                      </button>
                    </>
                  ) : rejecting ? (
                    <>
                      {/* REV-14: mandatory, from the defined list, served by
                          the same endpoint the server validates against. */}
                      <p className="rv-act-hint">
                        A reason is required, and it travels to the submitter so
                        they know what to fix.
                      </p>
                      <div className="rv-reasons">
                        {(accounts?.rejectionReasons ?? []).map((r) => (
                          <button
                            key={r.code}
                            className={cn("rv-reason", reason === r.code && "on")}
                            onClick={() => setReason(r.code)}
                          >
                            {r.label}
                          </button>
                        ))}
                      </div>
                      <textarea
                        className="rv-textarea"
                        rows={2}
                        value={note}
                        placeholder="Add a note (optional)"
                        onChange={(e) => setNote(e.target.value)}
                      />
                      <button
                        className="rv-btn red"
                        disabled={busy || !reason}
                        onClick={() =>
                          decide.mutate({ decision: "rejected", reason, note: note.trim() || undefined })
                        }
                      >
                        Record rejection
                      </button>
                      <button className="rv-btn ghost" onClick={() => setRejecting(false)}>
                        Cancel
                      </button>
                    </>
                  ) : (
                    <>
                      <p className="rv-act-hint">
                        Choose the material blocker. The reason goes to the Task Force Lead and your team clock pauses.
                      </p>
                      <div className="rv-reasons">
                        {HOLD_REASONS.map((entry) => (
                          <button
                            key={entry.code}
                            className={cn("rv-reason hold", reason === entry.code && "on")}
                            onClick={() => setReason(entry.code)}
                          >
                            {entry.label}
                          </button>
                        ))}
                      </div>
                      <textarea
                        className="rv-textarea"
                        rows={2}
                        value={note}
                        placeholder="Explain what must be resolved (optional)"
                        onChange={(e) => setNote(e.target.value)}
                      />
                      <button
                        className="rv-btn amber"
                        disabled={busy || !reason}
                        onClick={() => {
                          const holdNote = note.trim();
                          clarify.mutate(
                            { questionText: `Hold reason: ${holdReasonLabel(reason)}.${holdNote ? ` ${holdNote}` : ""}`, target: "tfl" },
                            { onSuccess: () => { setHolding(false); setReason(""); setNote(""); } },
                          );
                        }}
                      >
                        <IconPause size={12} /> Put on hold
                      </button>
                      <button className="rv-btn ghost" onClick={() => setHolding(false)}>
                        Cancel
                      </button>
                    </>
                  )}
                  <p className="rv-act-hint">
                    Teams decide independently. A rejection does not close the
                    request — the others carry on.
                  </p>
                </div>
              </>
            )}
          </aside>
        </div>
      </div>
    </>,
  );
}
