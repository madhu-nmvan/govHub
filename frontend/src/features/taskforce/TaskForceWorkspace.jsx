/* eslint-disable react/only-export-components, react-hooks/exhaustive-deps */
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell } from "@/shared/layout/AppShell";
import { RoleIdentity, RoleSidebar } from "@/shared/layout/RoleSidebar";
import { IconAlert, IconChart, IconClock, IconGrid, IconHome, IconPause, IconPortfolio } from "@/shared/ui/icons";
import { api, post } from "@/shared/api/taskAdmin";
import { formatDuration } from "@/shared/lib/format";
import { fileToBase64, saveMinutesFile, supportsMinutes } from "@/shared/lib/meetingMinutes";
import { useLiveElapsed } from "@/shared/lib/useLiveElapsed";
import GovAI from "@/features/assistant/GovAI";
import ShellIcons, { ShellIcon } from "@/shared/ui/ShellIcons";
import "@/features/taskforce/taskforce-workspace.css";

/** An ISO instant as `<input type="datetime-local">` wants it: naive local
 *  time, minute precision. Anything else and the browser silently shows an
 *  empty box, which reads as "no date set" on a meeting that has one. */
function localDateTimeValue(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (part) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatDate(value, withTime = false) {
  if (!value) return "Not set";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString([], withTime
    ? { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" }
    : { month: "short", day: "numeric", year: "numeric" });
}

function clockProgress(clock) {
  if (!clock?.totalDays) return 0;
  return Math.max(0, Math.min(100, Math.round((clock.elapsedDays || 0) / clock.totalDays * 100)));
}

function slug(value) {
  return String(value || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
}

function RequestListItem({ item, active, onSelect }) {
  const clock = item.overallClock || {};
  return <button type="button" className={`tfl-request-item ${active ? "active" : ""}`} onClick={onSelect}>
    <span className="tfl-request-item-top"><small>{item.id}</small><i className={`tfl-state-dot ${slug(item.status)}`} /></span>
    <strong>{item.title}</strong>
    <span className="tfl-request-item-meta"><span>{item.requestType}</span><span>{item.riskTier} risk</span></span>
    <span className="tfl-request-item-clock"><ShellIcon name="clock" /><span><b>{clock.label}</b><small>{item.holding?.label}</small><small className="tfl-request-item-received">Received {formatDate(item.dispatchedAt, true)}</small></span></span>
  </button>;
}

function RequestSummary({ detail, clockLabel }) {
  const clock = detail.overallClock || {};
  const owners = detail.currentAttribution?.holders?.length
    ? detail.currentAttribution.holders
    : [detail.currentAttribution?.holder || "Not assigned"];
  const approvedTeams = detail.teamSummary?.approvedTeams || detail.teams.filter((team) => team.status === "Approved").map((team) => team.name);
  return <section className={`tfl-request-summary ${clock.overdue ? "overdue" : ""}`} aria-label="Request status summary">
    <div className="tfl-request-summary-clock">
      <span><ShellIcon name="clock" /> {clockLabel || "Request-level SLA clock"}</span>
      <strong>{clock.label || "No configured clock"}</strong>
      <div className="tfl-summary-clock-track"><i style={{ width: `${clockProgress(clock)}%` }} /></div>
      <small>{clock.dueAt ? `Due ${formatDate(clock.dueAt)}` : "No due date"}</small>
    </div>
    <div className="tfl-summary-divider" />
    <div className="tfl-request-summary-owner">
      <span>Current time owner</span>
      <div>{owners.map((owner) => <strong key={owner}>{owner}</strong>)}</div>
      <small>{detail.currentAttribution?.reason || "Governance review"} · since {formatDate(detail.currentAttribution?.since)}</small>
    </div>
    <div className="tfl-summary-divider" />
    <div className="tfl-request-summary-approvals">
      <span>Governance approvals</span>
      <strong>{detail.teamSummary.approved}<small> of {detail.teamSummary.total} teams approved</small></strong>
      <p>{approvedTeams.length ? approvedTeams.join(" · ") : "No approvals recorded yet"}</p>
    </div>
  </section>;
}

/**
 * The one live review meeting, at whatever stage it has reached.
 *
 * Three states, three different things the Lead is being asked to do, so the
 * panel leads with that rather than with a table of fields that happens to be
 * mostly empty:
 *
 *   nothing yet   nobody has asked; the Lead may still call one
 *   requested     a team asked and said why — the reason is the headline,
 *                 because it is the whole of what the Lead has to act on
 *   scheduled     it is in the diary; the outstanding job is the minutes
 *   minuted       what was decided, and the file if one was attached
 */
function RequestMeeting({ meeting, readOnly, onSchedule, onRecordMinutes, onDownload, downloading }) {
  const minutesCapable = supportsMinutes(meeting);
  if (!meeting) {
    return <section className="tfl-meeting empty" aria-label="Governance review meeting">
      <header><div><span className="tfl-kicker">Live review</span><h3>No meeting on this request</h3></div></header>
      <p>A governance team can ask for a live review, or you can call one yourself. Whichever way it starts, the date, the attendees and the minutes are tracked here and visible to the submitter and every activated team.</p>
      <footer><button type="button" className="primary" onClick={onSchedule} disabled={readOnly}><ShellIcon name="calendar" /> Schedule a review</button></footer>
    </section>;
  }

  const awaitingSchedule = meeting.status === "requested" || !meeting.scheduledAt;
  const minuted = Boolean(meeting.outcomeSummary || meeting.attachmentName);
  const stageLabel = awaitingSchedule ? "Waiting on you to schedule" : minuted ? "Minutes recorded" : "Scheduled";

  return <section className={`tfl-meeting ${awaitingSchedule ? "awaiting" : minuted ? "minuted" : "scheduled"}`} aria-label="Governance review meeting">
    <header>
      <div><span className="tfl-kicker">Live review</span><h3>{meeting.type || "Governance review meeting"}</h3></div>
      <span className="tfl-meeting-stage">{stageLabel}</span>
    </header>

    {meeting.requestReason && <blockquote className="tfl-meeting-ask">
      <p>{meeting.requestReason}</p>
      <cite>{meeting.requestedBy || "A governance team"} · asked {formatDate(meeting.requestedAt, true)}</cite>
    </blockquote>}

    <dl className="tfl-meeting-facts">
      <div><dt>When</dt><dd>{awaitingSchedule ? "Not scheduled yet" : formatDate(meeting.scheduledAt, true)}</dd></div>
      <div><dt>Attending</dt><dd>{(meeting.attendeeTeams || []).join(", ") || "Every activated team"}</dd></div>
      {meeting.minutesRecordedAt && <div><dt>Minuted</dt><dd>{formatDate(meeting.minutesRecordedAt, true)}</dd></div>}
    </dl>

    {minuted && <section className="tfl-meeting-minutes">
      <span>Minutes</span>
      {meeting.outcomeSummary && <p>{meeting.outcomeSummary}</p>}
      {meeting.attachmentName && <button
        type="button"
        className="tfl-meeting-file"
        onClick={onDownload}
        disabled={!meeting.attachmentAvailable || downloading}
        /* A record ported from the legacy demo data carries a filename with
           no file behind it. Saying so beats a download that can only fail. */
        title={meeting.attachmentAvailable ? "Download the attached minutes" : "This record names a file that was never stored."}
      ><ShellIcon name="draft" /> {meeting.attachmentName}{downloading ? " · opening…" : ""}</button>}
    </section>}

    <footer>
      <button type="button" onClick={onSchedule} disabled={readOnly}><ShellIcon name="calendar" /> {awaitingSchedule ? "Schedule it" : "Reschedule"}</button>
      {minutesCapable && <button type="button" className="primary" onClick={onRecordMinutes} disabled={readOnly || awaitingSchedule} title={awaitingSchedule ? "Set a date before recording what happened." : undefined}>
        <ShellIcon name="draft" /> {minuted ? "Update minutes" : "Record minutes"}
      </button>}
    </footer>
  </section>;
}

function RequestCaseContext({ context }) {
  if (!context) return null;
  const changed = context.changed || [];
  const unchanged = context.unchanged || [];
  return <section className="tfl-case-context" aria-label="Prior approval and scope changes">
    <header>
      <div><span className="tfl-kicker">Linked review context</span><h3>Prior approval &amp; scope delta</h3></div>
      <p>{context.summary}</p>
    </header>
    <div className="tfl-case-context-grid">
      <section className="tfl-case-facts">
        <span>Request context</span>
        {context.submitter && <p><small>Submitted by</small><strong>{context.submitter}{context.submitterTitle ? ` · ${context.submitterTitle}` : ""}</strong></p>}
        {context.contractExpiry && <p><small>Contract expiry</small><strong>{formatDate(context.contractExpiry)}</strong></p>}
        {(context.references || []).map((reference) => <p key={`${reference.label}-${reference.value}`}><small>{reference.label}</small><strong>{reference.value}</strong><em>{reference.status}</em></p>)}
      </section>
      <section className="tfl-scope-delta changed">
        <span>What changed</span>
        {changed.length ? <ul>{changed.map((item) => <li key={item}>{item}</li>)}</ul> : <p>No material scope changes declared.</p>}
      </section>
      <section className="tfl-scope-delta unchanged">
        <span>What remains unchanged</span>
        {unchanged.length ? <ul>{unchanged.map((item) => <li key={item}>{item}</li>)}</ul> : <p>No unchanged scope details recorded.</p>}
      </section>
    </div>
  </section>;
}

function TeamList({ teams, activeId, onSelect }) {
  return <div className="tfl-team-list" aria-label="Activated governance teams">
    {teams.map((team) => <button type="button" className={activeId === team.id ? "active" : ""} key={team.id} onClick={() => onSelect(team.id)}>
      <span className={`tfl-team-icon ${team.role === "Informed" ? "informed" : ""}`}><ShellIcon name={team.role === "Informed" ? "bell" : "team"} /></span>
      <span><strong>{team.name}</strong><small>{team.role} · {team.status}</small></span>
      {team.rejectionCount > 0 && <em>{team.rejectionCount} rejection{team.rejectionCount === 1 ? "" : "s"}</em>}
      <ShellIcon name="chevron" />
    </button>)}
  </div>;
}

function dayWord(value) {
  return Math.abs(Number(value)) === 1 ? "day" : "days";
}

export function teamClockPresentation(team) {
  const clock = team.clockDetail || {};
  const completed = clock.state === "STOPPED" || ["Approved", "Rejected"].includes(team.status);
  const paused = String(clock.state || "").startsWith("PAUSED");
  const elapsed = Math.max(0, Number(clock.elapsedDays) || 0);
  const total = Number(clock.totalDays) || 0;
  const remaining = Number(clock.remainingDays) || 0;
  let tone = "running";
  let summary = clock.label || "No team clock";

  if (clock.state === "NO_CLOCK" || !total) {
    tone = "none";
    summary = "No decision clock for this team";
  } else if (team.status === "Approved") {
    tone = "complete";
    summary = `Approved in ${elapsed} ${dayWord(elapsed)} · ${elapsed} of ${total} days`;
  } else if (team.status === "Rejected") {
    tone = "rejected";
    summary = `Rejected after ${elapsed} ${dayWord(elapsed)} · ${elapsed} of ${total} days`;
  } else if (clock.overdue) {
    const overdue = Math.abs(remaining);
    tone = "overdue";
    summary = `Overdue by ${overdue} ${dayWord(overdue)} · ${elapsed} of ${total} days`;
  } else if (paused) {
    tone = "paused";
    summary = `Paused · ${elapsed} of ${total} days used · ${Math.max(0, remaining)} remaining`;
  } else if (remaining === 0) {
    tone = completed ? "complete" : "running";
    summary = `Due today · ${elapsed} of ${total} days used`;
  } else {
    tone = completed ? "complete" : "running";
    summary = `${Math.max(0, remaining)} ${dayWord(remaining)} remaining · ${elapsed} of ${total} days used`;
  }

  return { tone, summary, progress: total ? Math.max(0, Math.min(100, elapsed / total * 100)) : 0 };
}

export function TeamClock({ team, label }) {
  const clock = team.clockDetail || {};
  const presentation = teamClockPresentation(team);
  const liveElapsed = useLiveElapsed(clock.elapsedSeconds, clock.accruing);
  const precise = formatDuration(liveElapsed);
  return <div className={`tfl-team-clock ${presentation.tone}`} title={clock.dueAt ? `Due ${formatDate(clock.dueAt)} · ${precise} elapsed` : label || "Team clock"} aria-label={`${label || "Team clock"}: ${team.status}. ${presentation.summary}. ${precise} elapsed`}>
    <header><span>{label || "Team clock"}</span><em>{team.status}</em></header>
    <strong>{presentation.summary}</strong>
    {/* Precise elapsed on its own line: the summary above is rounded to whole
        days, which cannot show a clock that never pauses actually moving. */}
    {clock.elapsedSeconds !== undefined && clock.state !== "NO_CLOCK" && <small className="tfl-clock-precise">{precise} elapsed</small>}
    {clock.totalDays ? <div role="progressbar" aria-label="Team SLA time used" aria-valuemin="0" aria-valuemax={clock.totalDays} aria-valuenow={Math.min(clock.totalDays, clock.elapsedDays || 0)}><i style={{ width: `${presentation.progress}%` }} /></div> : null}
  </div>;
}

function TeamDetail({ team, terminology, readOnly, onAction, onOpenEvidence }) {
  const [tab, setTab] = useState("questions");
  useEffect(() => setTab("questions"), [team?.id]);
  if (!team) return <section className="tfl-empty-panel"><ShellIcon name="team" /><h3>Select a team</h3><p>Choose an activated team to inspect its clock, answered questions, and evidence.</p></section>;
  const evidence = team.evidence || [];
  return <section className="tfl-team-detail">
    <header className="tfl-team-detail-header">
      <div className="tfl-team-detail-heading">
        <span className="tfl-kicker">{team.role} team</span>
        <h3>{team.name}</h3>
        <p>{team.activationReason || "Activated by the governed routing plan"}</p>
      </div>
      <TeamClock team={team} label={terminology?.team_clock} />
    </header>
    {team.lastRejectionReason && <aside className="tfl-rejection-note"><ShellIcon name="alert" /><div><strong>Latest rejection reason</strong><p>{team.lastRejectionReason}</p></div></aside>}
    <nav className="tfl-team-tabs" aria-label={`${team.name} package sections`}>
      <button type="button" className={tab === "questions" ? "active" : ""} aria-selected={tab === "questions"} onClick={() => setTab("questions")}>Questions <span>{team.questions.length}</span></button>
      <button type="button" className={tab === "evidence" ? "active" : ""} aria-selected={tab === "evidence"} onClick={() => setTab("evidence")}>Evidence <span>{evidence.length}</span></button>
    </nav>
    <div className="tfl-team-tab-body">
      {tab === "questions" && <section className="tfl-question-section">
        <header><div><span className="tfl-kicker">Answered package</span><h4>Questions answered for {team.name}</h4></div><span>{team.questions.length} answers</span></header>
        {team.questions.length ? <div className="tfl-question-list">{team.questions.map((answer) => <article key={`${team.id}-${answer.code}`}>
          <div><small>{answer.code}</small><strong>{answer.question}</strong></div>
          <p>{answer.answer}</p>
          <footer><span>{answer.source || "confirmed answer"}</span>{answer.relevanceScore != null && <span>{answer.relevanceScore}% relevance</span>}</footer>
        </article>)}</div> : <p className="tfl-no-answers">No team-specific answers are recorded for this package.</p>}
        {team.clarifications.length > 0 && <section className="tfl-clarification-section"><header><h4>Clarifications</h4><span>{team.clarifications.length}</span></header>{team.clarifications.map((item) => <article key={item.id}><strong>{item.question}</strong><p>{item.answer || "Waiting for the submitter’s answer."}</p><small>{item.status} · asked {formatDate(item.askedAt, true)}</small></article>)}</section>}
      </section>}
      {tab === "evidence" && <section className="tfl-evidence-section">
        <header><div><span className="tfl-kicker">Team attachments</span><h4>Evidence available to {team.name}</h4></div><span>{evidence.length} files</span></header>
        {evidence.length ? <div className="tfl-evidence-list">{evidence.map((item) => <article key={item.id}>
          <span className="tfl-evidence-icon"><ShellIcon name="draft" /></span>
          <div><small>{item.category}</small><strong>{item.name}</strong><p>{item.summary}</p></div>
          <span className={`tfl-evidence-status ${slug(item.status)}`}>{item.status}</span>
          <button type="button" onClick={() => onOpenEvidence(item)}>View evidence</button>
        </article>)}</div> : <p className="tfl-no-answers">No evidence is attached to this team package.</p>}
      </section>}
    </div>
    <footer className="tfl-team-actions" title={readOnly ? "View only. Domain Leads can see everything on this request but cannot take actions on it." : undefined}>
      <div><strong>Need an update from {team.name}?</strong><small>Messages and nudges are added to the request activity record.</small></div>
      <button type="button" onClick={() => onAction("message")} disabled={readOnly}><ShellIcon name="message" /> Send message</button>
      <button type="button" className="primary" onClick={() => onAction("nudge")} disabled={readOnly}><ShellIcon name="bell" /> Nudge team</button>
    </footer>
  </section>;
}

function ActionDialog({ action, detail, team, configuration, busy, error, onClose, onSubmit }) {
  const [fields, setFields] = useState({});
  useEffect(() => {
    const availableLead = configuration?.leads?.find((lead) => lead.groupId !== detail.leadGroupId);
    setFields({
      reason: action === "cancel" ? configuration?.cancellationReasons?.[0] || "" : configuration?.holdReasons?.[0] || "",
      note: "",
      groupId: availableLead?.groupId || "",
      meetingType: detail.meeting?.type || configuration?.meetingTypes?.[0] || "",
      // Prefilled from the existing meeting so a reschedule starts from the
      // date it currently has instead of an empty box. `datetime-local` wants
      // a naive local "YYYY-MM-DDTHH:mm", which is what this trims to.
      scheduledAt: action === "meeting" ? localDateTimeValue(detail.meeting?.scheduledAt) : "",
      summary: action === "minutes" ? detail.meeting?.outcomeSummary || "" : "",
      minutesFile: null,
      team: team?.id || "",
      message: "",
    });
  }, [action, configuration, detail.leadGroupId, detail.meeting, team?.id]);
  const set = (key) => (event) => setFields((current) => ({ ...current, [key]: event.target.value }));
  const titles = {
    hold: "Place request on hold",
    release: "Release Task Force hold",
    transfer: "Transfer portfolio ownership",
    meeting: detail.meeting?.scheduledAt ? "Reschedule governance review" : "Schedule governance review",
    minutes: "Record meeting minutes",
    status: "Request a status update",
    cancel: "Cancel request",
    message: `Send a message to ${team?.name || "team"}`,
    nudge: `Nudge ${team?.name || "team"}`,
  };
  const confirmLabels = { cancel: "Cancel request", message: "Send message", nudge: "Send nudge", minutes: "Save minutes" };
  // Either one is enough, which is what the engine enforces too — a meeting
  // can be minuted by a typed paragraph or by the document that came out of
  // it, and demanding both would invent a rule the flow does not have.
  const minutesEmpty = action === "minutes" && !(fields.summary || "").trim() && !fields.minutesFile;
  return <div className="tfl-modal-layer" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <form className="tfl-dialog" role="dialog" aria-modal="true" aria-label={titles[action]} onSubmit={(event) => { event.preventDefault(); onSubmit(fields); }}>
      <header><div><span>{detail.id}</span><h2>{titles[action]}</h2></div><button type="button" onClick={onClose} aria-label="Close"><ShellIcon name="x" /></button></header>
      <div className="tfl-dialog-body">
        {action === "hold" && <><label><span>Material blocker</span><select value={fields.reason || ""} onChange={set("reason")} required>{(configuration.holdReasons || []).map((reason) => <option key={reason}>{reason}</option>)}</select></label><label><span>Coordination note</span><textarea value={fields.note || ""} onChange={set("note")} required minLength="3" rows="4" placeholder="Explain what must be resolved before clocks resume." /></label></>}
        {action === "release" && <label><span>Release note</span><textarea value={fields.note || ""} onChange={set("note")} required rows="4" placeholder="Confirm what changed and why work can resume." /></label>}
        {action === "transfer" && <><label><span>Task Force Lead group</span><select value={fields.groupId || ""} onChange={set("groupId")} required>{(configuration.leads || []).filter((lead) => lead.groupId !== detail.leadGroupId).map((lead) => <option value={lead.groupId} key={lead.groupId}>{lead.leadName} · {lead.groupName}</option>)}</select></label><label><span>Transfer reason</span><textarea value={fields.note || ""} onChange={set("note")} required rows="4" /></label></>}
        {action === "meeting" && <>
          {detail.meeting?.requestReason && <div className="tfl-dialog-ask"><span>Asked for by {detail.meeting.requestedBy || "a governance team"}</span><p>{detail.meeting.requestReason}</p></div>}
          <label><span>Review type</span><select value={fields.meetingType || ""} onChange={set("meetingType")} required>{(configuration.meetingTypes || []).map((type) => <option key={type}>{type}</option>)}</select></label>
          <label><span>Date and time</span><input type="datetime-local" value={fields.scheduledAt || ""} onChange={set("scheduledAt")} required /></label>
          <p className="tfl-dialog-note">The submitter and every activated team are told the date. Record what was decided afterwards from the Meeting tab.</p>
        </>}
        {action === "minutes" && <>
          <div className="tfl-dialog-ask"><span>{detail.meeting?.type || "Governance review meeting"}</span><p>{formatDate(detail.meeting?.scheduledAt, true)}</p></div>
          <label><span>What was decided</span><textarea value={fields.summary || ""} onChange={set("summary")} rows="6" placeholder="Attendees, decisions, and who owns each action." /></label>
          <label><span>Attach the minutes document <em>optional</em></span><input type="file" onChange={(event) => { const file = event.target.files?.[0] || null; setFields((current) => ({ ...current, minutesFile: file })); }} /></label>
          {detail.meeting?.attachmentName && !fields.minutesFile && <p className="tfl-dialog-note">Currently attached: {detail.meeting.attachmentName}. Choosing a new file replaces it.</p>}
          <p className="tfl-dialog-note">Type the minutes, attach the file, or do both — one of the two is enough. Everyone on the request can read what you save here.</p>
        </>}
        {action === "status" && <><label><span>Governance team</span><select value={fields.team || ""} onChange={set("team")} required>{detail.teams.map((option) => <option value={option.id} key={option.id}>{option.name}</option>)}</select></label><label><span>Message</span><textarea value={fields.message || ""} onChange={set("message")} required minLength="3" rows="4" placeholder="Ask for the current review status." /></label></>}
        {action === "cancel" && <><label><span>Cancellation reason</span><select value={fields.reason || ""} onChange={set("reason")} required>{(configuration.cancellationReasons || []).map((reason) => <option key={reason}>{reason}</option>)}</select></label><label><span>Explanation</span><textarea value={fields.note || ""} onChange={set("note")} required minLength="3" rows="4" placeholder="Add context for the permanent request record." /></label><p className="tfl-dialog-warning">This closes the request, pauses unfinished work, and notifies request participants. Existing team decisions remain in the audit record.</p></>}
        {["message", "nudge"].includes(action) && <><div className="tfl-dialog-target"><span>To</span><strong>{team?.name}</strong><small>{team?.status}</small></div><label><span>{action === "nudge" ? "Nudge note" : "Message"}</span><textarea value={fields.message || ""} onChange={set("message")} required minLength="3" rows="4" placeholder={action === "nudge" ? "Briefly explain what response or movement is needed." : "Share coordination context with this governance team."} /></label></>}
        {error && <p className="tfl-dialog-error">{error}</p>}
      </div>
      <footer><button type="button" onClick={onClose}>Back</button><button className={`primary ${action === "cancel" ? "danger" : ""}`} disabled={busy || minutesEmpty}>{busy ? "Saving…" : confirmLabels[action] || "Confirm"}</button></footer>
    </form>
  </div>;
}

function EvidenceDialog({ evidence, team, onClose }) {
  return <div className="tfl-modal-layer" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="tfl-dialog tfl-evidence-dialog" role="dialog" aria-modal="true" aria-label={evidence.name}>
      <header><div><span>{evidence.category} · {team.name}</span><h2>{evidence.name}</h2></div><button type="button" onClick={onClose} aria-label="Close evidence"><ShellIcon name="x" /></button></header>
      <div className="tfl-dialog-body"><div className="tfl-evidence-preview-icon"><ShellIcon name="draft" /></div><dl><div><dt>Status</dt><dd>{evidence.status}</dd></div><div><dt>Attachment ID</dt><dd>{evidence.id}</dd></div><div><dt>Requirement</dt><dd>{evidence.required ? "Required evidence" : "Supporting evidence"}</dd></div></dl><div><span>Evidence summary</span><p>{evidence.summary}</p></div></div>
      <footer><button className="primary" type="button" onClick={onClose}>Done</button></footer>
    </section>
  </div>;
}

export default function TaskForceWorkspace({ user, onLogout, showToast }) {
  const [searchParams] = useSearchParams();
  const [portfolio, setPortfolio] = useState([]);
  const [configuration, setConfiguration] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [selectedTeamId, setSelectedTeamId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [requestTab, setRequestTab] = useState("teams");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState("");
  const [action, setAction] = useState(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [minutesBusy, setMinutesBusy] = useState(false);
  const [evidencePreview, setEvidencePreview] = useState(null);

  const loadPortfolio = useCallback(async (preferredId) => {
    const result = await api("/api/taskforce/portfolio");
    setPortfolio(result.items);
    const requestedId = preferredId || selectedId;
    const nextId = result.items.some((item) => item.id === requestedId) ? requestedId : result.items[0]?.id || null;
    setSelectedId(nextId);
    return result.items;
  }, [selectedId]);

  useEffect(() => {
    document.title = "GovHub Task Force Lead";
    Promise.all([loadPortfolio(), api("/api/taskforce/configuration")])
      .then(([, settings]) => setConfiguration(settings))
      .catch((value) => setError(value.message))
      .finally(() => setLoading(false));
  }, []); // Initial application load only.

  useEffect(() => {
    if (!selectedId) { setDetail(null); return undefined; }
    let cancelled = false;
    setDetailLoading(true);
    api(`/api/taskforce/requests/${encodeURIComponent(selectedId)}`)
      .then((result) => {
        if (cancelled) return;
        setDetail(result);
        setSelectedTeamId((current) => result.teams.some((team) => team.id === current) ? current : result.teams[0]?.id || null);
      })
      .catch((value) => { if (!cancelled) setError(value.message); })
      .finally(() => { if (!cancelled) setDetailLoading(false); });
    return () => { cancelled = true; };
  }, [selectedId]);

  const requestedFilter = searchParams.get("filter");
  const portfolioFilter = ["all", "attention", "held", "overdue"].includes(requestedFilter) ? requestedFilter : "all";
  // The server already scoped this response to exactly one Task Force Lead's
  // portfolio, so re-filtering by the VIEWER's own id is redundant for a lead
  // and actively wrong for a Domain Lead, whose id (USER-DML-*) is never the
  // assigned leadUserId (USER-TFL-*) -- it silently emptied the whole list
  // while the detail pane still rendered. Main's nav filters below are kept
  // as-is; only that redundant identity filter is dropped, so they count and
  // filter over the portfolio the server already scoped.
  const assignedPortfolio = portfolio;
  const scopedPortfolio = useMemo(() => assignedPortfolio.filter((item) => {
    if (portfolioFilter === "attention") {
      return item.flags.some((flag) => ["overdue", "inactive", "repeat"].includes(flag))
        || item.meeting?.status === "NEEDS_SCHEDULING";
    }
    if (portfolioFilter === "held") return item.flags.includes("held");
    if (portfolioFilter === "overdue") return item.flags.includes("overdue");
    return true;
  }), [assignedPortfolio, portfolioFilter]);
  const visiblePortfolio = useMemo(() => scopedPortfolio.filter((item) => {
    const query = search.trim().toLowerCase();
    return !query || `${item.id} ${item.title} ${item.requestType} ${item.lob} ${item.teams.map((team) => team.name).join(" ")}`.toLowerCase().includes(query);
  }), [scopedPortfolio, search]);
  const portfolioCounts = useMemo(() => ({
    all: assignedPortfolio.length,
    attention: assignedPortfolio.filter((item) => item.flags.some((flag) => ["overdue", "inactive", "repeat"].includes(flag)) || item.meeting?.status === "NEEDS_SCHEDULING").length,
    held: assignedPortfolio.filter((item) => item.flags.includes("held")).length,
    overdue: assignedPortfolio.filter((item) => item.flags.includes("overdue")).length,
  }), [assignedPortfolio]);
  const selectedTeam = detail?.teams.find((team) => team.id === selectedTeamId) || null;

  const selectRequest = (id) => {
    setSelectedId(id);
    setSelectedTeamId(null);
    setRequestTab("teams");
    setEvidencePreview(null);
  };

  useEffect(() => {
    if (loading) return;
    if (scopedPortfolio.some((item) => item.id === selectedId)) return;
    setSelectedId(scopedPortfolio[0]?.id || null);
    setSelectedTeamId(null);
    setRequestTab("teams");
    setEvidencePreview(null);
  }, [loading, portfolioFilter, scopedPortfolio, selectedId]);

  const refresh = async () => {
    const items = await loadPortfolio(selectedId);
    const nextId = items.some((item) => item.id === selectedId) ? selectedId : items[0]?.id || null;
    if (nextId) {
      const result = await api(`/api/taskforce/requests/${encodeURIComponent(nextId)}`);
      setDetail(result);
      setSelectedTeamId((current) => result.teams.some((team) => team.id === current) ? current : result.teams[0]?.id || null);
    } else {
      setDetail(null);
      setSelectedTeamId(null);
    }
  };

  const downloadMinutes = async () => {
    if (!detail || minutesBusy) return;
    setMinutesBusy(true);
    try {
      saveMinutesFile(await api(`/api/taskforce/requests/${encodeURIComponent(detail.id)}/minutes/file`));
    } catch (value) {
      showToast?.(value.message || "The minutes file could not be opened.");
    } finally {
      setMinutesBusy(false);
    }
  };

  const submitAction = async (fields) => {
    const completedAction = action;
    const teamName = selectedTeam?.name;
    setActionBusy(true);
    setActionError("");
    try {
      const base = `/api/taskforce/requests/${encodeURIComponent(detail.id)}`;
      if (action === "hold") await post(`${base}/hold`, { reason: fields.reason, note: (fields.note || "").trim() });
      if (action === "release") await post(`${base}/release`, { note: fields.note });
      if (action === "transfer") await post(`${base}/transfer`, { groupId: fields.groupId, reason: fields.note });
      // No summary or attachment on a schedule: those are what "Record
      // minutes" is for, and sending them from here is how a reschedule used
      // to overwrite minutes that were already saved.
      if (action === "meeting") await post(`${base}/meeting`, { scheduledAt: new Date(fields.scheduledAt).toISOString(), meetingType: fields.meetingType, summary: null, attachmentName: null });
      if (action === "minutes") {
        const file = fields.minutesFile;
        await post(`${base}/minutes`, {
          notes: (fields.summary || "").trim() || null,
          attachmentName: file ? file.name : null,
          attachmentBase64: file ? await fileToBase64(file) : null,
        });
      }
      if (action === "status") await post(`${base}/interventions`, { type: "STATUS_REQUEST", team: fields.team, message: (fields.message || "").trim() });
      if (action === "message") await post(`${base}/interventions`, { type: "MESSAGE", team: selectedTeam?.id, message: (fields.message || "").trim() });
      if (action === "nudge") await post(`${base}/interventions`, { type: "NUDGE", team: selectedTeam?.id, message: (fields.message || "").trim() });
      if (action === "cancel") await post(`${base}/cancel`, { reason: fields.reason, note: (fields.note || "").trim() });
      setAction(null);
      await refresh();
      const successMessages = {
        cancel: "Request cancelled and removed from the active portfolio.",
        message: `Message sent to ${teamName}.`,
        nudge: `${teamName} was nudged.`,
      };
      showToast?.(successMessages[completedAction] || "Request updated.");
    } catch (value) {
      setActionError(value.message);
    } finally {
      setActionBusy(false);
    }
  };

  if (loading) return <main className="tfl-loading"><span><ShellIcon name="spark" /></span><strong>Opening your portfolio…</strong></main>;
  if (error && !portfolio.length) return <main className="tfl-loading error"><strong>Task Force workspace unavailable</strong><p>{error}</p><button type="button" onClick={() => window.location.reload()}>Try again</button></main>;

  const readOnly = configuration?.readOnly;
  // undefined, not "", when actionable -- an empty title still renders an
  // (empty) tooltip box in some browsers.
  const readOnlyHint = readOnly
    ? "View only. Domain Leads can see everything on this request but cannot take actions on it."
    : undefined;
  return <AppShell
    showHeader={false}
    crumb="Task Force Lead workspace"
    homePath="/home"
    sidebar={<RoleSidebar
      ariaLabel="Task Force Lead navigation"
      active={requestedFilter ? portfolioFilter : "portfolio"}
      sections={[
        { key: "overview", title: "Overview", items: [
          { key: "home", label: "Command center", icon: <IconHome />, href: "/home" },
          { key: "portfolio", label: "Portfolio", icon: <IconPortfolio />, href: "/taskforce/", count: portfolioCounts.all },
        ] },
        { key: "portfolio-status", title: "Portfolio status", items: [
          { key: "all", label: "All", icon: <IconGrid />, href: "/taskforce/?filter=all", count: portfolioCounts.all },
          { key: "attention", label: "Needs attention", icon: <IconAlert />, href: "/taskforce/?filter=attention", count: portfolioCounts.attention, hot: true },
          { key: "held", label: "Held", icon: <IconPause />, href: "/taskforce/?filter=held", count: portfolioCounts.held, hot: true },
          { key: "overdue", label: "Overdue", icon: <IconClock />, href: "/taskforce/?filter=overdue", count: portfolioCounts.overdue, hot: true },
        ] },
        { key: "insights", title: "Insights", items: [
          { key: "reporting", label: "Reporting", icon: <IconChart />, href: "/home#reporting" },
        ] },
      ]}
    />}
    identity={<RoleIdentity name={user.name} initials={user.initials} roleLabel={user.roleLabel} onLogout={onLogout} />}
  >
    <div className="tfl-app tfl-app-embedded">
      <ShellIcons />
      <main className="tfl-workspace">
      <aside className="tfl-portfolio-pane">
        <header><div><h1>Portfolio</h1></div><span>{visiblePortfolio.length}</span></header>
        <label className="tfl-search"><ShellIcon name="search" /><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search request or team…" /></label>
        <div className="tfl-request-list">{visiblePortfolio.length ? visiblePortfolio.map((item) => <RequestListItem key={item.id} item={item} active={selectedId === item.id} onSelect={() => selectRequest(item.id)} />) : <div className="tfl-list-empty"><ShellIcon name="search" /><strong>No requests found</strong><p>Try another search or request scope.</p></div>}</div>
      </aside>
      <section className={`tfl-request-workspace ${detailLoading ? "loading" : ""}`}>
        {detail ? <>
          <header className="tfl-request-header">
            <div className="tfl-request-heading"><span>{detail.id} · {detail.requestType}</span><h2>{detail.title}</h2><div><span className={`tfl-status-pill ${slug(detail.status)}`}>{detail.status}</span><span>{detail.riskTier} risk</span><span>{detail.complexity} complexity</span><span>{detail.businessUnit}</span><span title="When this request entered governance review">Received {formatDate(detail.dispatchedAt, true)}</span></div></div>
            {/* title on the CONTAINER, not the buttons: a disabled button
                fires no mouse events, so its own title never appears -- the
                browser resolves a tooltip from the nearest ancestor that has
                one, which is what makes the hint show while hovering a
                greyed-out action. */}
            <div className="tfl-request-actions" title={readOnlyHint}>
              {readOnly && <span className="tfl-readonly"><ShellIcon name="lock" /> Read only</span>}
              <button type="button" onClick={() => setAction("status")} disabled={readOnly}><ShellIcon name="message" /> Status request</button>
              <button type="button" onClick={() => setAction("meeting")} disabled={readOnly}><ShellIcon name="calendar" /> Meeting</button>
              <button type="button" onClick={() => setAction("transfer")} disabled={readOnly}><ShellIcon name="transfer" /> Transfer</button>
              <button type="button" className="primary" onClick={() => setAction(detail.hold ? "release" : "hold")} disabled={readOnly}><ShellIcon name={detail.hold ? "arrow" : "pause"} /> {detail.hold ? "Release hold" : "Place on hold"}</button>
              <button type="button" className="danger" onClick={() => setAction("cancel")} disabled={readOnly}><ShellIcon name="x" /> Cancel request</button>
            </div>
          </header>
          <div className="tfl-request-scroll">
            <RequestSummary detail={detail} clockLabel={configuration?.terminology?.request_clock} />
            <RequestCaseContext context={detail.caseContext} />
            <nav className="tfl-request-tabs" aria-label="Request sections">
              <button type="button" className={requestTab === "teams" ? "active" : ""} aria-selected={requestTab === "teams"} onClick={() => setRequestTab("teams")}>Team packages <span>{detail.teams.length}</span></button>
              <button type="button" className={`${requestTab === "meeting" ? "active" : ""} ${detail.meeting?.status === "requested" ? "needs-you" : ""}`} aria-selected={requestTab === "meeting"} onClick={() => setRequestTab("meeting")}>Meeting {detail.meeting && <span>{detail.meeting.status === "requested" ? "asked" : detail.meeting.status === "outcome_recorded" ? "minuted" : "set"}</span>}</button>
              <button type="button" className={requestTab === "activity" ? "active" : ""} aria-selected={requestTab === "activity"} onClick={() => setRequestTab("activity")}>Activity <span>{detail.history.length}</span></button>
            </nav>
            {requestTab === "meeting" && <RequestMeeting
              meeting={detail.meeting}
              readOnly={readOnly}
              downloading={minutesBusy}
              onSchedule={() => setAction("meeting")}
              onRecordMinutes={() => setAction("minutes")}
              onDownload={downloadMinutes}
            />}
            {requestTab === "teams" && <section className="tfl-review-workbench">
              <aside><header><div><span className="tfl-kicker">Parallel review</span><h3>Team packages</h3></div><span>{detail.teams.length}</span></header><TeamList teams={detail.teams} activeId={selectedTeamId} onSelect={(teamId) => { setSelectedTeamId(teamId); setEvidencePreview(null); }} /></aside>
              <TeamDetail team={selectedTeam} terminology={configuration?.terminology} readOnly={readOnly} onAction={setAction} onOpenEvidence={setEvidencePreview} />
            </section>}
            {requestTab === "activity" && <section className="tfl-history"><header><div><span className="tfl-kicker">Append-only record</span><h3>Recent activity</h3></div><span>{detail.history.length} events</span></header><div>{detail.history.map((event, index) => <article key={`${event.time}-${index}`}><i /><div><strong>{event.event}</strong><small>{event.actor} · {formatDate(event.time, true)}</small></div><span>{event.action.replaceAll("_", " ")}</span></article>)}</div></section>}
          </div>
        </> : <div className="tfl-no-request"><ShellIcon name="lead" /><h2>Select a request</h2><p>Your portfolio stays in the left workspace. Choose a request to open its actions, clock, team packages, and activity here.</p></div>}
      </section>
      </main>
      {action && detail && configuration && <ActionDialog action={action} detail={detail} team={selectedTeam} configuration={configuration} busy={actionBusy} error={actionError} onClose={() => { setAction(null); setActionError(""); }} onSubmit={submitAction} />}
      {evidencePreview && selectedTeam && <EvidenceDialog evidence={evidencePreview} team={selectedTeam} onClose={() => setEvidencePreview(null)} />}
      {/* GovAI is an interactive assistant, so it is hidden entirely for a
          read-only Domain Lead rather than rendered and disabled -- a chat box
          you cannot use is worse than no chat box. */}
      {!readOnly && <GovAI user={user} location="task force lead workspace" />}
      {error && <div className="tfl-toast" role="status">{error}<button type="button" onClick={() => setError("")}><ShellIcon name="x" /></button></div>}
    </div>
  </AppShell>;
}
