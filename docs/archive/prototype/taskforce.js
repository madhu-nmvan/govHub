const { escapeHtml, icon, showToast, openModal, closeModal } = window.GovHubUI;
const Core = window.GovHubCore;
const portfolioLoadedAt = new Date();

function portfolioTimestamp(dayOffset = 0, hourOffset = 0) {
  return Core.formatTimestamp(new Date(portfolioLoadedAt.getTime() + ((dayOffset * 24 + hourOffset) * 60 * 60 * 1000)), portfolioLoadedAt);
}

function localDateInput(value) {
  const date = Core.date(value);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

const defaultRequests = [
  {
    id: "GOV-2026-0142",
    title: "AI Prior Authorization Assistant",
    lob: "Government",
    bu: "Health Solutions",
    lead: "Carol Haupt",
    age: 26,
    inactive: 3,
    daysDue: -1,
    status: "In review",
    holding: { label: "Responsible AI", duration: "6 days", type: "team" },
    flags: ["overdue"],
    meeting: null,
    teams: [
      { name: "AI Program Office", role: "Approver", status: "Approved", clock: "Closed in 4 days" },
      { name: "Responsible AI", role: "Approver", status: "In review", clock: "Overdue by 1 day" },
      { name: "Privacy", role: "Approver", status: "Approved", clock: "Closed in 3 days" },
      { name: "Legal – Data Governance", role: "Approver", status: "In review", clock: "2 days left" },
      { name: "InfoSec Office", role: "Approver", status: "Approved", clock: "Closed in 5 days" },
      { name: "Enterprise Architecture", role: "Informed", status: "Informed", clock: "No clock" },
    ],
    history: [
      { event: "Responsible AI review started", actor: "Priya Shah", time: portfolioTimestamp(-1, -2) },
      { event: "Privacy approved", actor: "Morgan Lee", time: portfolioTimestamp(-2) },
      { event: "Request dispatched to six teams", actor: "GovHub", time: portfolioTimestamp(-8) },
    ],
  },
  {
    id: "GOV-2026-0181",
    title: "Claims Coding Automation",
    lob: "Commercial",
    bu: "Cost of Care",
    lead: "Carol Haupt",
    age: 41,
    inactive: 12,
    daysDue: 6,
    status: "Waiting on submitter",
    holding: { label: "Submitter", duration: "12 days", type: "submitter" },
    flags: ["inactive"],
    meeting: null,
    teams: [
      { name: "Responsible AI", role: "Approver", status: "Waiting on submitter", clock: "Paused · 9 days used" },
      { name: "Privacy", role: "Approver", status: "Approved", clock: "Closed in 4 days" },
      { name: "Compliance – Technology", role: "Approver", status: "Not started", clock: "6 days left" },
      { name: "Corporate Communications", role: "Informed", status: "Informed", clock: "No clock" },
    ],
    history: [
      { event: "Clarification sent to submitter", actor: "Responsible AI", time: portfolioTimestamp(-12) },
      { event: "Privacy approved", actor: "Morgan Lee", time: portfolioTimestamp(-13) },
      { event: "Request dispatched", actor: "GovHub", time: "Jun 26 · 8:47 AM" },
    ],
  },
  {
    id: "GOV-2026-0169",
    title: "Member Outreach Modernization",
    lob: "Carelon",
    bu: "Carelon Services",
    lead: "Jennifer Hartman",
    age: 19,
    inactive: 2,
    daysDue: 8,
    status: "In review",
    holding: { label: "Task Force Lead scheduling", duration: "2 days", type: "lead" },
    flags: [],
    meeting: { required: true, date: "Not scheduled", type: "Governance Task Force Deep Dive" },
    teams: [
      { name: "Legal – Technology AI", role: "Approver", status: "In review", clock: "8 days left" },
      { name: "Privacy", role: "Approver", status: "In review", clock: "4 days left" },
      { name: "OAGC", role: "Approver", status: "Not started", clock: "12 days left" },
      { name: "Data Use Enablement", role: "Informed", status: "Informed", clock: "No clock" },
    ],
    history: [
      { event: "Live review requested", actor: "Legal – Technology AI", time: portfolioTimestamp(-2) },
      { event: "Request dispatched", actor: "GovHub", time: portfolioTimestamp(-19) },
    ],
  },
  {
    id: "GOV-2026-0154",
    title: "Provider Directory Data Expansion",
    lob: "Government",
    bu: "Risk Adjustment",
    lead: "Carol Haupt",
    age: 34,
    inactive: 7,
    daysDue: 3,
    status: "In review",
    holding: { label: "OAGC", duration: "7 days", type: "team" },
    flags: ["inactive", "repeat"],
    meeting: null,
    teams: [
      { name: "OAGC", role: "Approver", status: "In review · Cycle 2", clock: "3 days left" },
      { name: "Privacy", role: "Approver", status: "Approved", clock: "Closed in 5 days" },
      { name: "Data Use Enablement", role: "Approver", status: "Approved", clock: "Closed in 4 days" },
      { name: "EDOM", role: "Informed", status: "Informed", clock: "No clock" },
    ],
    history: [
      { event: "OAGC re-review cycle opened", actor: "GovHub", time: portfolioTimestamp(-7) },
      { event: "Submitter returned remediation", actor: "Dana Brooks", time: portfolioTimestamp(-8) },
      { event: "OAGC rejected cycle 1", actor: "Ravi Menon", time: portfolioTimestamp(-13) },
    ],
  },
  {
    id: "GOV-2026-0190",
    title: "Benefits Knowledge Search",
    lob: "Enterprise",
    bu: "Corporate Applications",
    lead: "Carol Haupt",
    age: 9,
    inactive: 1,
    daysDue: 11,
    status: "In review",
    holding: { label: "Information Security", duration: "1 day", type: "team" },
    flags: [],
    meeting: null,
    teams: [
      { name: "Information Security", role: "Approver", status: "In review", clock: "11 days left" },
      { name: "Responsible AI", role: "Approver", status: "Not started", clock: "18 days left" },
      { name: "Enterprise Architecture", role: "Approver", status: "Not started", clock: "14 days left" },
    ],
    history: [
      { event: "InfoSec note added", actor: "Alex Kim", time: portfolioTimestamp(0, -1) },
      { event: "Request dispatched", actor: "GovHub", time: portfolioTimestamp(-9) },
    ],
  },
  {
    id: "GOV-2026-0133",
    title: "Vendor Contact Center Copilot",
    lob: "Commercial",
    bu: "HOO",
    lead: "Lysa Rowe",
    age: 48,
    inactive: 4,
    daysDue: 0,
    status: "On hold",
    holding: { label: "Task Force Lead · scope not locked", duration: "4 days", type: "lead" },
    flags: ["held"],
    meeting: { required: true, date: portfolioTimestamp(6, 2), type: "Vendor governance review" },
    teams: [
      { name: "VSRM", role: "Approver", status: "On hold", clock: "Paused · 18 days used" },
      { name: "Legal – Procurement", role: "Approver", status: "On hold", clock: "Paused · 12 days used" },
      { name: "Privacy", role: "Approver", status: "On hold", clock: "Paused · 7 days used" },
    ],
    history: [
      { event: "Request placed on hold: scope not locked", actor: "Lysa Rowe", time: portfolioTimestamp(-4) },
      { event: "Vendor governance review scheduled", actor: "Lysa Rowe", time: portfolioTimestamp(-5) },
      { event: "Request dispatched", actor: "GovHub", time: "Jun 19 · 8:05 AM" },
    ],
  },
];

function normalizeTeam(team, index) {
  return {
    name: Core.text(team.name, `Governance team ${index + 1}`),
    role: Core.text(team.role, "Approver"),
    status: Core.text(team.status, "Not started"),
    clock: Core.text(team.clock, "SLA not available"),
  };
}

function normalizeTaskforceRequest(request, index) {
  const holding = Core.object(request.holding);
  const meeting = request.meeting ? Core.object(request.meeting) : null;
  return {
    id: Core.text(request.id, `GOV-${String(index + 1).padStart(4, "0")}`),
    title: Core.text(request.title, "Untitled governance request"),
    lob: Core.text(request.lob, "Unassigned LOB"),
    bu: Core.text(request.bu, "Unassigned business unit"),
    lead: Core.text(request.lead, "Unassigned"),
    age: Core.number(request.age, 0, 0),
    inactive: Core.number(request.inactive, 0, 0),
    daysDue: Core.number(request.daysDue, 0),
    status: Core.text(request.status, "In review"),
    holding: {
      label: Core.text(holding.label, "Not assigned"),
      duration: Core.text(holding.duration, "Just now"),
      type: Core.text(holding.type, "team"),
    },
    flags: Core.array(request.flags).map((flag) => Core.id(flag, "")).filter(Boolean),
    meeting: meeting ? {
      required: Core.boolean(meeting.required, true),
      date: Core.text(meeting.date, "Not scheduled"),
      type: Core.text(meeting.type, "Governance review"),
    } : null,
    teams: Core.array(request.teams).map(normalizeTeam),
    history: Core.array(request.history).map((entry) => ({
      event: Core.text(entry.event, "Request updated"),
      actor: Core.text(entry.actor, "GovHub"),
      time: Core.text(entry.time, "Just now"),
    })),
  };
}

const requests = Core.collection("taskforce.requests", defaultRequests, normalizeTaskforceRequest);

const state = { filter: "all", teamState: "all", sort: "due", search: "", selectedId: null };
const elements = {
  body: document.querySelector("#portfolio-body"),
  title: document.querySelector("#portfolio-title"),
  subtitle: document.querySelector("#portfolio-subtitle"),
  search: document.querySelector("#portfolio-search"),
  stateSelect: document.querySelector("#portfolio-state"),
  sort: document.querySelector("#portfolio-sort"),
  signalList: document.querySelector("#signal-list"),
  notificationList: document.querySelector("#notification-list"),
  notificationCount: document.querySelector("#notification-count"),
  slaChart: document.querySelector("#team-sla-chart"),
  drawer: document.querySelector("#request-drawer"),
  backdrop: document.querySelector("#request-backdrop"),
  drawerId: document.querySelector("#drawer-request-id"),
  drawerTitle: document.querySelector("#drawer-request-title"),
  drawerBody: document.querySelector("#drawer-body"),
  drawerActions: document.querySelector("#drawer-actions"),
  chatLauncher: document.querySelector("#tfl-chat-launcher"),
  chatPanel: document.querySelector("#tfl-chat-panel"),
  chatClose: document.querySelector("#tfl-chat-close"),
  chatMessages: document.querySelector("#tfl-chat-messages"),
  chatForm: document.querySelector("#tfl-chat-form"),
  chatInput: document.querySelector("#tfl-chat-input"),
};

function activeRequests() {
  return requests.filter((request) => request.status !== "Cancelled");
}

function completedTeams(request) {
  return request.teams.filter((team) => /Approved|Informed|Rejected/.test(team.status)).length;
}

function isOverdue(request) {
  return request.flags.includes("overdue") || request.teams.some((team) => /Overdue/.test(team.clock));
}

function visibleRequests() {
  const query = state.search.trim().toLowerCase();
  return activeRequests().filter((request) => {
    const filterMatch = state.filter === "all"
      || (state.filter === "inactive" && request.flags.includes("inactive"))
      || (state.filter === "overdue" && isOverdue(request))
      || (state.filter === "meetings" && request.meeting?.required);
    const stateMatch = state.teamState === "all" || request.status === state.teamState;
    const searchMatch = !query || `${request.id} ${request.title} ${request.lob} ${request.bu} ${request.lead} ${request.holding.label} ${request.teams.map((team) => team.name).join(" ")}`.toLowerCase().includes(query);
    return filterMatch && stateMatch && searchMatch;
  }).sort((a, b) => {
    if (state.sort === "inactive") return b.inactive - a.inactive;
    if (state.sort === "age") return b.age - a.age;
    return a.daysDue - b.daysDue;
  });
}

function statusClass(request) {
  if (request.status === "On hold") return "muted";
  if (request.status === "Waiting on submitter") return "info";
  if (isOverdue(request)) return "danger";
  if (request.flags.includes("inactive")) return "alert";
  return "good";
}

function dueText(request) {
  if (request.status === "On hold") return "All clocks paused";
  if (request.daysDue < 0) return `${Math.abs(request.daysDue)} day overdue`;
  if (request.daysDue === 0) return "Due today";
  return `${request.daysDue} days left`;
}

function renderMetrics() {
  const active = activeRequests();
  const values = {
    active: active.length,
    inactive: active.filter((request) => request.flags.includes("inactive")).length,
    overdue: active.filter(isOverdue).length,
    meetings: active.filter((request) => request.meeting?.required).length,
  };
  Object.entries(values).forEach(([key, value]) => {
    document.querySelector(`#metric-${key}`).textContent = value;
  });
  document.querySelector("#nav-active-count").textContent = values.active;
  document.querySelector("#nav-inactive-count").textContent = values.inactive;
}

function renderPortfolio() {
  const visible = visibleRequests();
  const labels = {
    all: ["My portfolio", "Sorted by nearest team due date."],
    inactive: ["Inactive requests", "No recent recorded activity at the current holding point."],
    overdue: ["Overdue team reviews", "Only team cycle clocks that have exceeded their configured SLA."],
    meetings: ["Live reviews", "Requests requiring Task Force Lead scheduling and recorded outcomes."],
  };
  [elements.title.textContent, elements.subtitle.textContent] = labels[state.filter];
  elements.body.innerHTML = visible.length ? visible.map((request) => {
    const complete = completedTeams(request);
    const percentage = Core.percentage(complete, request.teams.length);
    const timingClass = isOverdue(request) ? "danger" : "";
    return `<tr data-request-id="${escapeHtml(request.id)}">
      <td><span class="table-title"><strong>${escapeHtml(request.title)}</strong><small>${escapeHtml(request.id)} · ${escapeHtml(request.lob)} / ${escapeHtml(request.bu)}</small><span>${escapeHtml(request.lead)}</span></span></td>
      <td><span class="status-pill ${statusClass(request)}">${escapeHtml(request.holding.label)}</span><div class="time-cell"><small>Here for ${escapeHtml(request.holding.duration)}</small></div></td>
      <td><div class="progress-cell"><span><b>${complete} of ${request.teams.length}</b><small>${percentage}%</small></span><div class="progress-track"><i style="width:${percentage}%"></i></div></div></td>
      <td><span class="time-cell ${timingClass}"><strong>${escapeHtml(dueText(request))}</strong><small>${request.status === "On hold" ? "Request level" : "Nearest team clock"}</small></span></td>
      <td><span class="time-cell ${request.inactive >= 7 ? "danger" : ""}"><strong>${request.inactive} day${request.inactive === 1 ? "" : "s"}</strong><small>${request.flags.includes("repeat") ? "Cycle alert" : "Since activity"}</small></span></td>
      <td>${icon("chevron")}</td>
    </tr>`;
  }).join("") : '<tr><td class="table-empty" colspan="6">No requests match this view.</td></tr>';
}

function renderSignals() {
  const signals = activeRequests().flatMap((request) => {
    const entries = [];
    if (isOverdue(request)) entries.push({ iconName: "alert", title: dueText(request), detail: `${request.title} · ${request.holding.label}`, id: request.id, action: "Open" });
    if (request.inactive >= 7) entries.push({ iconName: "clock", title: `No activity for ${request.inactive} days`, detail: `${request.title} · ${request.holding.label}`, id: request.id, action: "Nudge" });
    if (request.flags.includes("repeat")) entries.push({ iconName: "route", title: "Repeat review cycle", detail: request.title, id: request.id, action: "Inspect" });
    if (request.meeting?.required && request.meeting.date === "Not scheduled") entries.push({ iconName: "calendar", title: "Live review needs scheduling", detail: request.title, id: request.id, action: "Schedule" });
    return entries;
  }).slice(0, 6);
  elements.signalList.innerHTML = signals.length ? signals.map((signal) => `<article class="signal-item"><span>${icon(signal.iconName)}</span><div><strong>${escapeHtml(signal.title)}</strong><small>${escapeHtml(signal.detail)}</small></div><button type="button" data-open-request="${escapeHtml(signal.id)}">${escapeHtml(signal.action)}</button></article>`).join("") : '<div class="shell-empty">No intervention signals in the current portfolio.</div>';
}

function interventionSignals() {
  return activeRequests().flatMap((request) => {
    const signals = [];
    if (isOverdue(request)) signals.push({ title: `${request.holding.label} is overdue`, detail: request.title, id: request.id });
    if (request.inactive >= 7) signals.push({ title: `Request inactive for ${request.inactive} days`, detail: request.title, id: request.id });
    if (request.meeting?.required && request.meeting.date === "Not scheduled") signals.push({ title: "Live review needs scheduling", detail: request.title, id: request.id });
    return signals;
  });
}

function renderNotifications() {
  const signals = interventionSignals();
  elements.notificationCount.textContent = `${signals.length} new`;
  elements.notificationList.innerHTML = signals.length
    ? signals.slice(0, 6).map((signal) => `<button type="button" data-open-request="${escapeHtml(signal.id)}"><b>${escapeHtml(signal.title)}</b><small>${escapeHtml(signal.detail)}</small></button>`).join("")
    : '<div class="shell-empty shell-empty-compact">No active alerts</div>';
}

function renderSlaHealth() {
  const teams = new Map();
  activeRequests().forEach((request) => request.teams.filter((team) => /approver/i.test(team.role)).forEach((team) => {
    const current = teams.get(team.name) || { name: team.name, total: 0, healthy: 0 };
    current.total += 1;
    if (!/overdue/i.test(team.clock)) current.healthy += 1;
    teams.set(team.name, current);
  }));
  const ranked = [...teams.values()].map((team) => ({ ...team, percentage: Core.percentage(team.healthy, team.total) })).sort((first, second) => second.total - first.total || second.percentage - first.percentage).slice(0, 6);
  elements.slaChart.innerHTML = ranked.length
    ? ranked.map((team) => `<div class="chart-row"><span>${escapeHtml(team.name)}</span><div><i style="width:${team.percentage}%"></i></div><strong>${team.percentage}%</strong></div>`).join("")
    : '<div class="shell-empty">No decision-bearing team routes in the current portfolio.</div>';
}

function teamStatusClass(team) {
  if (/Approved/.test(team.status)) return "good";
  if (/Waiting/.test(team.status)) return "info";
  if (/On hold/.test(team.status)) return "muted";
  if (/In review/.test(team.status) && /Overdue/.test(team.clock)) return "danger";
  if (/Informed/.test(team.status)) return "muted";
  return "alert";
}

function renderDrawer(request) {
  const complete = completedTeams(request);
  elements.drawerId.textContent = `${request.id} · ${request.lob} / ${request.bu}`;
  elements.drawerTitle.textContent = request.title;
  elements.drawerBody.innerHTML = `
    <div class="request-facts">
      <div class="request-fact"><small>Task Force Lead</small><strong>${escapeHtml(request.lead)}</strong></div>
      <div class="request-fact"><small>Request age</small><strong>${request.age} days</strong></div>
      <div class="request-fact"><small>Holding point</small><strong>${escapeHtml(request.holding.label)}</strong></div>
      <div class="request-fact"><small>Team progress</small><strong>${complete} of ${request.teams.length} complete</strong></div>
    </div>
    ${request.meeting?.required ? `<section class="drawer-section"><h3>Live review</h3><p class="field-note ${request.meeting.date === "Not scheduled" ? "warning" : ""}"><strong>${escapeHtml(request.meeting.type)}</strong><br>${escapeHtml(request.meeting.date)}</p></section>` : ""}
    <section class="drawer-section"><h3>Governance teams</h3><div class="team-state-list">${request.teams.map((team) => `<div class="team-state"><div><strong>${escapeHtml(team.name)}</strong><small>${escapeHtml(team.role)} · ${escapeHtml(team.clock)}</small></div><span class="status-pill ${teamStatusClass(team)}">${escapeHtml(team.status)}</span></div>`).join("")}</div></section>
    <section class="drawer-section"><h3>Activity</h3><div class="timeline-list">${request.history.map((entry) => `<div class="timeline-item"><i></i><div><strong>${escapeHtml(entry.event)}</strong><small>${escapeHtml(entry.actor)}</small></div><time>${escapeHtml(entry.time)}</time></div>`).join("")}</div></section>
    <section class="drawer-section"><p class="field-note"><strong>Your role:</strong> coordinate and intervene. You may not approve, reject, or change a governance team’s decision.</p></section>`;
  const held = request.status === "On hold";
  elements.drawerActions.innerHTML = `
    <button class="role-button" type="button" data-request-action="transfer">${icon("transfer")} Transfer</button>
    <button class="role-button" type="button" data-request-action="nudge">${icon("message")} Nudge</button>
    <button class="role-button" type="button" data-request-action="escalate">${icon("alert")} Escalate</button>
    <button class="role-button" type="button" data-request-action="${held ? "resume" : "hold"}">${icon(held ? "check" : "pause")} ${held ? "Resume" : "Hold"}</button>
    <button class="role-button" type="button" data-request-action="meeting">${icon("calendar")} Meeting</button>
    <button class="role-button" type="button" data-request-action="comment">${icon("message")} Comment</button>
    <button class="role-button danger" type="button" data-request-action="cancel">${icon("x")} Cancel request</button>`;
}

function openRequest(id) {
  const request = requests.find((candidate) => candidate.id === id);
  if (!request) return;
  state.selectedId = id;
  renderDrawer(request);
  elements.drawer.hidden = false;
  elements.backdrop.hidden = false;
}

function closeRequest() {
  elements.drawer.hidden = true;
  elements.backdrop.hidden = true;
  state.selectedId = null;
}

function selectedRequest() {
  return requests.find((request) => request.id === state.selectedId);
}

function addHistory(request, event, actor = "Carol Haupt") {
  request.history.unshift({ event, actor, time: Core.formatTimestamp(new Date()) });
}

function teamOptions(request) {
  const options = request.teams.filter((team) => /approver/i.test(team.role)).map((team) => `<option value="${escapeHtml(team.name)}">${escapeHtml(team.name)}</option>`).join("");
  return options || '<option value="" disabled>No approver teams available</option>';
}

function refreshAfterAction(request, message) {
  Core.save("taskforce.requests", requests);
  Core.emit("taskforce-action", { requestId: request.id, status: request.status, message });
  renderMetrics();
  renderPortfolio();
  renderSignals();
  renderNotifications();
  renderSlaHealth();
  if (request.status !== "Cancelled") {
    state.selectedId = request.id;
    renderDrawer(request);
  } else {
    closeRequest();
  }
  showToast(message);
}

function handleRequestAction(action) {
  const request = selectedRequest();
  if (!request) return;
  if (action === "transfer") {
    openModal({
      title: `Transfer ${request.id}`,
      body: `<label class="field"><span>New Task Force Lead</span><select name="lead" required>${[...new Set([...requests.map((item) => item.lead), "Jennifer Hartman", "Lysa Rowe", "Carol Haupt"])].filter(Boolean).map((lead) => `<option value="${escapeHtml(lead)}" ${lead === request.lead ? "selected" : ""}>${escapeHtml(lead)}</option>`).join("")}</select></label><label class="field"><span>Reason</span><textarea name="reason" required placeholder="Why is this request being transferred?"></textarea></label><p class="field-note">The new lead will be notified and the assignment change will be added to the immutable history.</p>`,
      submitLabel: "Transfer request",
      onSubmit: (data) => { const prior = request.lead; request.lead = data.get("lead"); addHistory(request, `Task Force Lead transferred from ${prior} to ${request.lead}`); refreshAfterAction(request, `${request.id} transferred to ${request.lead}.`); },
    });
  }
  if (action === "nudge") {
    openModal({
      title: "Send a reminder",
      body: `<label class="field"><span>Recipient</span><select name="team" required>${teamOptions(request)}<option value="Submitter">Submitter</option></select></label><label class="field"><span>Message</span><textarea name="message" required>Could you share a status update on this request?</textarea></label><p class="field-note">This reminder is recorded on the request. It does not change a team’s state or decision.</p>`,
      submitLabel: "Send reminder",
      onSubmit: (data) => { request.inactive = 0; request.flags = request.flags.filter((flag) => flag !== "inactive"); addHistory(request, `Reminder sent to ${data.get("team")}`); refreshAfterAction(request, `Reminder sent to ${data.get("team")}.`); },
    });
  }
  if (action === "escalate") {
    openModal({
      title: "Escalate an overdue review",
      body: `<label class="field"><span>Governance team</span><select name="team" required>${teamOptions(request)}</select></label><label class="field"><span>Escalation note</span><textarea name="note" required placeholder="Context for the reviewer’s manager"></textarea></label><p class="field-note warning">Escalation requests status from the team’s manager. You cannot decide or modify the team’s decision.</p>`,
      submitLabel: "Escalate",
      onSubmit: (data) => { addHistory(request, `${data.get("team")} review escalated to its manager`); refreshAfterAction(request, `${data.get("team")} escalation sent.`); },
    });
  }
  if (action === "hold") {
    openModal({
      title: "Place the entire request on hold",
      body: `<label class="field"><span>Material blocker</span><select name="reason" required><option>Funding not approved</option><option>Scope not locked down</option><option>Significant scope change</option><option>Project descoped</option></select></label><label class="field"><span>Note</span><textarea name="note" required placeholder="Explain what must happen before work resumes"></textarea></label><p class="field-note warning">Every activated team’s clock will pause. Held time is excluded from team SLA performance and reported separately.</p>`,
      submitLabel: "Pause all clocks",
      onSubmit: (data) => { request.status = "On hold"; request.holding = { label: `Task Force Lead · ${String(data.get("reason")).toLowerCase()}`, duration: "Just now", type: "lead" }; if (!request.flags.includes("held")) request.flags.push("held"); request.teams.forEach((team) => { if (team.role === "Approver" && !/Approved|Rejected/.test(team.status)) { team.status = "On hold"; team.clock = "Paused"; } }); addHistory(request, `Request placed on hold: ${data.get("reason")}`); refreshAfterAction(request, `${request.id} is on hold. All team clocks are paused.`); },
    });
  }
  if (action === "resume") {
    openModal({
      title: "Resume governance review",
      body: `<p class="field-note">All unfinished team clocks will resume from their paused elapsed time. The hold period remains in history.</p><label class="field"><span>Resume note</span><textarea name="note" required placeholder="What blocker was resolved?"></textarea></label>`,
      submitLabel: "Resume request",
      onSubmit: () => { request.status = "In review"; request.holding = { label: "Next active governance team", duration: "Just now", type: "team" }; request.flags = request.flags.filter((flag) => flag !== "held"); request.teams.forEach((team) => { if (team.status === "On hold") { team.status = "In review"; team.clock = "Resumed just now"; } }); addHistory(request, "Request-level hold released; team clocks resumed"); refreshAfterAction(request, `${request.id} resumed.`); },
    });
  }
  if (action === "cancel") {
    const reasons = ["Access Request Only", "Cannot Determine", "Deprioritized", "Duplicate", "EA Support Only", "Inactivity", "Incorrect Submission", "No Solution Required", "Not Architecturally Significant", "Replaced by Another Request", "Resubmit as AI Request", "Resubmit as Non-AI Request", "Test Ticket", "Other"];
    openModal({
      title: "Cancel request",
      body: `<label class="field"><span>Canonical cancellation reason</span><select name="reason" required>${reasons.map((reason) => `<option>${escapeHtml(reason)}</option>`).join("")}</select></label><label class="field"><span>Explanation</span><textarea name="note" required placeholder="Add enough context for the permanent record"></textarea></label><p class="field-note warning">The request will close but will never be erased. Every party will be notified. Cancellation is never automatic.</p>`,
      submitLabel: "Cancel and notify",
      onSubmit: (data) => { request.status = "Cancelled"; addHistory(request, `Request cancelled: ${data.get("reason")}`); refreshAfterAction(request, `${request.id} cancelled. The record remains in history.`); },
    });
  }
  if (action === "meeting") {
    const suggestedDate = new Date();
    suggestedDate.setDate(suggestedDate.getDate() + 7);
    openModal({
      title: request.meeting?.date && request.meeting.date !== "Not scheduled" ? "Update live review" : "Schedule live review",
      body: `<div class="modal-grid"><label class="field"><span>Date</span><input type="date" name="date" value="${localDateInput(suggestedDate)}" required /></label><label class="field"><span>Time</span><input type="time" name="time" value="14:00" required /></label></div><label class="field"><span>Meeting type</span><select name="type"><option>Governance Task Force Deep Dive</option><option>Vendor governance review</option><option>Solution review</option></select></label><label class="field"><span>Outcome summary</span><textarea name="summary" placeholder="Add after the meeting; attachments stay on the request"></textarea></label>`,
      submitLabel: "Save meeting",
      onSubmit: (data) => { const scheduledAt = Core.date(`${data.get("date")}T${data.get("time")}`); request.meeting = { required: true, date: Core.formatTimestamp(scheduledAt), type: Core.text(data.get("type"), "Governance review") }; request.holding = { label: "Task Force Lead scheduling", duration: "Just now", type: "lead" }; addHistory(request, `${request.meeting.type} scheduled`); refreshAfterAction(request, `Live review saved for ${request.id}.`); },
    });
  }
  if (action === "comment") {
    openModal({
      title: "Add coordination comment",
      body: `<label class="field"><span>Comment</span><textarea name="comment" required placeholder="Add context for everyone following the request"></textarea></label><p class="field-note">Comments are visible on the shared request and do not change review state or clocks.</p>`,
      submitLabel: "Add comment",
      onSubmit: (data) => { addHistory(request, `Task Force Lead comment: ${data.get("comment")}`); refreshAfterAction(request, "Comment added to the request."); },
    });
  }
}

function setFilter(filter) {
  state.filter = filter;
  document.querySelectorAll("[data-tfl-filter]").forEach((button) => button.classList.toggle("active", button.dataset.tflFilter === filter));
  document.querySelectorAll(".role-metric").forEach((button) => button.classList.toggle("active", button.dataset.tflFilter === filter));
  renderPortfolio();
  document.querySelector("#portfolio-section").scrollIntoView({ behavior: "smooth", block: "start" });
}

function openChat() {
  elements.chatPanel.hidden = false;
  elements.chatLauncher.setAttribute("aria-expanded", "true");
  elements.chatInput.focus();
}

function closeChat() {
  elements.chatPanel.hidden = true;
  elements.chatLauncher.setAttribute("aria-expanded", "false");
}

function agentResponse(query) {
  const normalized = query.toLowerCase();
  const active = activeRequests();
  const overdue = active.filter(isOverdue);
  const inactive = active.filter((request) => request.inactive >= 7);
  const meetings = active.filter((request) => request.meeting?.required);
  if (/attention|today|brief/.test(normalized)) {
    const priority = [...new Map([...overdue, ...inactive, ...meetings.filter((request) => request.meeting.date === "Not scheduled")].map((request) => [request.id, request])).values()];
    return priority.length ? `<strong>${priority.length} ${priority.length === 1 ? "intervention deserves" : "interventions deserve"} attention.</strong><br>${priority.map((request) => `${escapeHtml(request.id)} · ${escapeHtml(request.title)} — ${escapeHtml(isOverdue(request) ? dueText(request) : request.inactive >= 7 ? `${request.inactive} inactive days` : "live review not scheduled")}`).join("<br>")}` : "No portfolio interventions are required in the current data.";
  }
  if (/inactive|stuck/.test(normalized)) return inactive.length ? `<strong>${inactive.length} ${inactive.length === 1 ? "request is" : "requests are"} inactive.</strong><br>${inactive.map((request) => `${escapeHtml(request.title)} — ${request.inactive} days at ${escapeHtml(request.holding.label)}`).join("<br>")}` : "No request has crossed the seven-day inactivity threshold.";
  if (/sla|performance|team/.test(normalized)) return overdue.length ? `<strong>${overdue.length} ${overdue.length === 1 ? "request has" : "requests have"} an overdue team clock.</strong><br>${overdue.map((request) => `${escapeHtml(request.title)} — ${escapeHtml(dueText(request))}`).join("<br>")}<br>Submitter waits and request-level holds remain excluded from team-cycle measures.` : "No team-cycle SLA is overdue in the current portfolio.";
  if (/volume|month|request type/.test(normalized)) {
    const byLob = Object.entries(active.reduce((totals, request) => ({ ...totals, [request.lob]: (totals[request.lob] || 0) + 1 }), {})).sort((a, b) => b[1] - a[1]);
    return `<strong>${active.length} active ${active.length === 1 ? "request" : "requests"} across ${byLob.length} lines of business.</strong><br>${byLob.map(([lob, count]) => `${escapeHtml(lob)}: ${count}`).join(" · ") || "No active request data."}`;
  }
  if (/meeting|schedule/.test(normalized)) return meetings.length ? `<strong>${meetings.length} ${meetings.length === 1 ? "request requires" : "requests require"} live-review coordination.</strong><br>${meetings.map((request) => `${escapeHtml(request.title)} — ${escapeHtml(request.meeting.date)}`).join("<br>")}` : "No live reviews are required in the current data.";
  return `I can summarize ${active.length} active requests, inactivity, overdue team clocks, live-review scheduling, and portfolio volume. Governance decisions remain with the assigned teams.`;
}

function sendAgentQuery(query) {
  const text = query.trim();
  if (!text) return;
  openChat();
  elements.chatMessages.insertAdjacentHTML("beforeend", `<div class="chat-message user">${escapeHtml(text)}</div><div class="chat-message">${agentResponse(text)}</div>`);
  elements.chatInput.value = "";
  elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
}

elements.search.addEventListener("input", () => { state.search = elements.search.value; renderPortfolio(); });
elements.stateSelect.addEventListener("change", () => { state.teamState = elements.stateSelect.value; renderPortfolio(); });
elements.sort.addEventListener("change", () => { state.sort = elements.sort.value; renderPortfolio(); });
document.querySelector("#drawer-close").addEventListener("click", closeRequest);
elements.backdrop.addEventListener("click", closeRequest);
elements.chatLauncher.addEventListener("click", () => elements.chatPanel.hidden ? openChat() : closeChat());
elements.chatClose.addEventListener("click", closeChat);
elements.chatForm.addEventListener("submit", (event) => { event.preventDefault(); sendAgentQuery(elements.chatInput.value); });

document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); elements.search.focus(); }
});

document.addEventListener("click", (event) => {
  const row = event.target.closest("[data-request-id]");
  if (row) openRequest(row.dataset.requestId);
  const open = event.target.closest("[data-open-request]");
  if (open) openRequest(open.dataset.openRequest);
  const filter = event.target.closest("[data-tfl-filter]");
  if (filter) setFilter(filter.dataset.tflFilter);
  const report = event.target.closest("[data-tfl-view='reports']");
  if (report) { document.querySelector("#reports-section").scrollIntoView({ behavior: "smooth", block: "center" }); document.querySelectorAll(".dashboard-nav-link").forEach((link) => link.classList.remove("active")); report.classList.add("active"); }
  const action = event.target.closest("[data-request-action]");
  if (action) handleRequestAction(action.dataset.requestAction);
  const query = event.target.closest("[data-agent-query]");
  if (query) sendAgentQuery(query.dataset.agentQuery);
});

Core.guardedRender(elements.body, "Task Force Lead workspace unavailable", () => {
  renderMetrics();
  renderPortfolio();
  renderSignals();
  renderNotifications();
  renderSlaHealth();
});
