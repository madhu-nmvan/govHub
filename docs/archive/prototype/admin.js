const { escapeHtml, icon, showToast, openModal } = window.GovHubUI;
const Core = window.GovHubCore;
const adminLoadedAt = new Date();
const signedInAdmin = () => window.GovHubCurrentUser?.name || "Demo Admin";

function adminTimestamp(daysAgo = 0, hoursAgo = 0) {
  return Core.formatTimestamp(new Date(adminLoadedAt.getTime() - ((daysAgo * 24 + hoursAgo) * 60 * 60 * 1000)), adminLoadedAt);
}

const defaultPeople = [];

const defaultTeams = [
  { id: "rai", name: "Responsible AI", owner: "Demo Rev", model: "Designated approval assignee", assignee: "Demo Rev", members: ["Demo Rev"], defaultSla: 60, questions: 18, controls: "#", version: "v3.2" },
  { id: "privacy", name: "Privacy", owner: "Unassigned", model: "Assignment group · first in wins", assignee: "None", members: [], defaultSla: 20, questions: 24, controls: "#", version: "v4.1" },
  { id: "infosec", name: "Information Security", owner: "Unassigned", model: "Assignment group · first in wins", assignee: "None", members: [], defaultSla: 30, questions: 31, controls: "#", version: "v2.8" },
  { id: "oagc", name: "OAGC", owner: "Unassigned", model: "Designated approval assignee", assignee: "None", members: [], defaultSla: 28, questions: 15, controls: "#", version: "v2.3" },
  { id: "legal-data", name: "Legal – Data Governance", owner: "Unassigned", model: "Assignment group · first in wins", assignee: "None", members: [], defaultSla: 15, questions: 13, controls: "#", version: "v3.0" },
  { id: "ea", name: "Enterprise Architecture", owner: "Unassigned", model: "Assignment group · first in wins", assignee: "None", members: [], defaultSla: 15, questions: 9, controls: "#", version: "v1.9" },
  { id: "apo", name: "AI Program Office", owner: "Demo Admin", model: "Designated approval assignee", assignee: "Demo Admin", members: ["Demo Admin"], defaultSla: 7, questions: 12, controls: "#", version: "v2.6" },
];

const defaultBundles = [
  { id: "rai", team: "Responsible AI", questions: 18, triggers: 5, defaultSla: 60, version: "v3.2", status: "Published", author: signedInAdmin(), updated: adminTimestamp(1, 2) },
  { id: "privacy", team: "Privacy", questions: 24, triggers: 7, defaultSla: 20, version: "v4.2-draft", status: "Draft", author: signedInAdmin(), updated: adminTimestamp(0, 1) },
  { id: "infosec", team: "Information Security", questions: 31, triggers: 9, defaultSla: 30, version: "v2.9-draft", status: "Draft", author: signedInAdmin(), updated: adminTimestamp(0, 2) },
  { id: "oagc", team: "OAGC", questions: 15, triggers: 4, defaultSla: 28, version: "v2.3", status: "Published", author: signedInAdmin(), updated: adminTimestamp(4) },
  { id: "legal-data", team: "Legal – Data Governance", questions: 13, triggers: 6, defaultSla: 15, version: "v3.0", status: "Published", author: signedInAdmin(), updated: adminTimestamp(7) },
  { id: "ea", team: "Enterprise Architecture", questions: 9, triggers: 5, defaultSla: 15, version: "v1.9", status: "Published", author: signedInAdmin(), updated: adminTimestamp(9) },
];

const defaultComplexitySlas = [
  { tier: "Low", days: 30, note: "Request-level clock" },
  { tier: "Medium", days: 60, note: "Request-level clock" },
  { tier: "High", days: 90, note: "Request-level clock" },
];

const defaultSlaRules = [
  { id: 1, team: "Responsible AI", requestType: "Production AI", risk: "Default", days: 60 },
  { id: 2, team: "Responsible AI", requestType: "Pilot AI", risk: "Default", days: 30 },
  { id: 3, team: "Privacy", requestType: "All request types", risk: "High", days: 20 },
  { id: 4, team: "Information Security", requestType: "Production", risk: "Default", days: 30 },
  { id: 5, team: "OAGC", requestType: "All request types", risk: "Default", days: 28 },
  { id: 6, team: "AI Program Office", requestType: "All AI", risk: "Default", days: 7 },
];

const defaultAudits = [
  { time: adminTimestamp(0, 1), actor: signedInAdmin(), action: "Configuration draft saved", target: "Privacy · v4.2-draft", detail: "Question set and trigger criteria updated" },
  { time: adminTimestamp(0, 2), actor: signedInAdmin(), action: "Configuration draft saved", target: "Information Security · v2.9-draft", detail: "Production SLA override added" },
  { time: adminTimestamp(1, 2), actor: signedInAdmin(), action: "Configuration published", target: "Responsible AI · v3.2", detail: "18 questions, 5 triggers, 60-day default SLA" },
  { time: adminTimestamp(1, 4), actor: signedInAdmin(), action: "Role assignment changed", target: "Demo Rev", detail: "Reviewer → Approver · Responsible AI" },
  { time: adminTimestamp(2), actor: "System", action: "Unauthorized access blocked", target: "Admin configuration", detail: "Attempt logged; no configuration exposed" },
  { time: adminTimestamp(4), actor: signedInAdmin(), action: "Controls link updated", target: "OAGC", detail: "Repository reference changed centrally" },
];

let people = defaultPeople.map((person, index) => ({
  id: Core.number(person.id, index + 1, 1),
  name: Core.text(person.name, `Person ${index + 1}`),
  email: Core.text(person.email, "Email not recorded"),
  team: Core.text(person.team, "Unassigned"),
  role: Core.text(person.role, "Reviewer"),
  open: Core.number(person.open, 0, 0),
  status: Core.text(person.status, "Active"),
}));

const teams = Core.collection("admin.teams", defaultTeams, (team, index) => ({
  id: Core.id(team.id, `team-${index + 1}`),
  name: Core.text(team.name, `Governance team ${index + 1}`),
  owner: Core.text(team.owner, "Unassigned"),
  model: Core.text(team.model, "Assignment group · first in wins"),
  assignee: Core.text(team.assignee, "None"),
  members: Core.array(team.members).map((member) => Core.text(member)).filter(Boolean),
  defaultSla: Core.number(team.defaultSla, 30, 1),
  questions: Core.number(team.questions, 0, 0),
  controls: Core.safeUrl(team.controls, "#"),
  version: Core.text(team.version, "Unversioned"),
}));

const bundles = Core.collection("admin.bundles", defaultBundles, (bundle, index) => ({
  id: Core.id(bundle.id, teams[index]?.id || `bundle-${index + 1}`),
  team: Core.text(bundle.team, teams[index]?.name || `Governance team ${index + 1}`),
  questions: Core.number(bundle.questions, 0, 0),
  triggers: Core.number(bundle.triggers, 0, 0),
  defaultSla: Core.number(bundle.defaultSla, 30, 1),
  version: Core.text(bundle.version, "v1.0-draft"),
  status: Core.text(bundle.status, "Draft"),
  author: Core.text(bundle.author, "Unknown author"),
  updated: Core.text(bundle.updated, "Not recorded"),
  questionSet: Core.text(bundle.questionSet),
  triggerRule: Core.text(bundle.triggerRule),
}));

const complexitySlas = Core.collection("admin.complexitySlas", defaultComplexitySlas, (rule, index) => ({
  tier: Core.text(rule.tier, `Tier ${index + 1}`),
  days: Core.number(rule.days, 30, 1),
  note: Core.text(rule.note, "Request-level clock"),
}));

const slaRules = Core.collection("admin.slaRules", defaultSlaRules, (rule, index) => ({
  id: Core.number(rule.id, index + 1, 1),
  team: Core.text(rule.team, "Unassigned"),
  requestType: Core.text(rule.requestType, "All request types"),
  risk: Core.text(rule.risk, "Default"),
  days: Core.number(rule.days, 30, 1),
}));

const audits = Core.collection("admin.audits", defaultAudits, (event) => ({
  time: Core.text(event.time, "Not recorded"),
  actor: Core.text(event.actor, "System"),
  action: Core.text(event.action, "Configuration changed"),
  target: Core.text(event.target, "Administration"),
  detail: Core.text(event.detail, "No detail recorded"),
}));

const state = { view: "overview", search: "", selectedTeam: teams[0]?.id || null };
const elements = {
  content: document.querySelector("#admin-content"),
  pageTitle: document.querySelector("#admin-page-title"),
  pageDescription: document.querySelector("#admin-page-description"),
  pageActions: document.querySelector("#admin-page-actions"),
  headerTitle: document.querySelector("#admin-header-title"),
  search: document.querySelector("#admin-search"),
  draftCount: document.querySelector("#nav-draft-count"),
};

const viewMeta = {
  overview: ["Administration overview", "Manage who can act, how work routes, which questions are asked, and the clocks used to measure it."],
  people: ["People and roles", "Assign people to governance teams and make sign-off authority explicit."],
  teams: ["Team routing", "Choose designated assignees or first-in-wins assignment groups for each governance team."],
  configuration: ["Questions and routing rules", "Maintain versioned question sets, trigger criteria, and published configuration without a development cycle."],
  sla: ["SLA configuration", "Resolve clocks by team, request type, and risk tier, with request-level complexity clocks kept separate."],
  controls: ["Controls repositories", "Keep each governance team’s policy and controls reference current from one place."],
  audit: ["Immutable audit history", "Every material configuration and access action is retained with actor, time, target, and reason."],
};

function teamById(id) { return teams.find((team) => team.id === id); }
function persistAdmin() {
  Core.save("admin.teams", teams);
  Core.save("admin.bundles", bundles);
  Core.save("admin.complexitySlas", complexitySlas);
  Core.save("admin.slaRules", slaRules);
  Core.save("admin.audits", audits);
}
function addAudit(action, target, detail) { audits.unshift({ time: Core.formatTimestamp(new Date()), actor: signedInAdmin(), action: Core.text(action, "Configuration changed"), target: Core.text(target, "Administration"), detail: Core.text(detail, "No detail recorded") }); persistAdmin(); Core.emit("admin-change", { action, target }); }
function teamOptions(selected = "") { return teams.length ? teams.map((team) => `<option value="${escapeHtml(team.name)}" ${team.name === selected ? "selected" : ""}>${escapeHtml(team.name)}</option>`).join("") : '<option value="" disabled>No governance teams configured</option>'; }
function assigneeOptions(team, selected = "") { return team.members.length ? team.members.map((name) => `<option value="${escapeHtml(name)}" ${name === selected ? "selected" : ""}>${escapeHtml(name)}</option>`).join("") : '<option value="" disabled>No members configured</option>'; }

function renderOverview() {
  const activePeople = people.filter((person) => person.status === "Active").length;
  const drafts = bundles.filter((bundle) => bundle.status === "Draft").length;
  elements.pageActions.innerHTML = `<button class="role-button" type="button" data-admin-view="audit">${icon("audit")} View audit</button><button class="role-button primary" type="button" data-admin-view="configuration">${icon("draft")} Review drafts</button>`;
  elements.content.innerHTML = `
    <section class="role-metrics">
      <button class="role-metric" type="button" data-admin-view="teams"><span>${icon("team")}</span><span><small>Governance teams</small><strong>${teams.length}</strong><em>Configured</em></span></button>
      <button class="role-metric info" type="button" data-admin-view="people"><span>${icon("user")}</span><span><small>Active people</small><strong>${activePeople}</strong><em>Across team rosters</em></span></button>
      <button class="role-metric alert" type="button" data-admin-view="configuration"><span>${icon("draft")}</span><span><small>Draft changes</small><strong>${drafts}</strong><em>Not used by the engine</em></span></button>
      <button class="role-metric" type="button" data-admin-view="audit"><span>${icon("audit")}</span><span><small>Audit events</small><strong>${audits.length}</strong><em>Append-only record</em></span></button>
    </section>
    <div class="role-secondary-grid">
      <section class="role-card"><header class="role-card-header"><div><h2>Configuration health</h2><p>The engine always runs the published version.</p></div></header><div class="signal-list">
        <article class="signal-item"><span>${icon("check")}</span><div><strong>${bundles.filter((bundle) => bundle.status === "Published").length} published team bundles</strong><small>Version, author and timestamp retained</small></div><button type="button" data-admin-view="configuration">Open</button></article>
        <article class="signal-item"><span>${icon("draft")}</span><div><strong>${drafts} drafts awaiting publication</strong><small>Open requests remain pinned to their starting version</small></div><button type="button" data-admin-view="configuration">Review</button></article>
        ${people.filter((person) => person.status === "Departure pending").slice(0, 1).map((person) => `<article class="signal-item"><span>${icon("alert")}</span><div><strong>Reviewer departure pending</strong><small>${person.open} open ${person.open === 1 ? "assignment needs" : "assignments need"} a new owner</small></div><button type="button" data-edit-person="${person.id}">Resolve</button></article>`).join("")}
      </div></section>
      <section class="role-card"><header class="role-card-header"><div><h2>Recent changes</h2><p>Append-only configuration activity.</p></div><button class="inline-action" type="button" data-admin-view="audit">Full history</button></header><div class="signal-list">${audits.length ? audits.slice(0,4).map((event) => `<article class="signal-item"><span>${icon("audit")}</span><div><strong>${escapeHtml(event.action)}</strong><small>${escapeHtml(event.target)} · ${escapeHtml(event.time)}</small></div></article>`).join("") : '<div class="shell-empty">No configuration activity recorded.</div>'}</div></section>
    </div>`;
}

function renderPeople() {
  const query = state.search.toLowerCase();
  const visible = people.filter((person) => !query || `${person.name} ${person.email} ${person.team} ${person.role} ${person.status}`.toLowerCase().includes(query));
  elements.pageActions.innerHTML = `<span class="status-pill info">PostgreSQL user directory</span>`;
  elements.content.innerHTML = `<section class="role-card portfolio-section"><header class="role-card-header"><div><h2>User directory</h2><p>Names, usernames, and persona assignments come from the authenticated database.</p></div><span class="status-pill info">${visible.length} users</span></header><div class="data-table-wrap"><table class="data-table"><thead><tr><th>User</th><th>Username</th><th>Workspace team</th><th>Role</th><th>Status</th></tr></thead><tbody>${visible.length ? visible.map((person) => `<tr><td><strong>${escapeHtml(person.name)}</strong></td><td>${escapeHtml(person.email)}</td><td>${escapeHtml(person.team)}</td><td><span class="status-pill info">${escapeHtml(person.role)}</span></td><td><span class="status-pill good">${escapeHtml(person.status)}</span></td></tr>`).join("") : '<tr><td class="table-empty" colspan="5">No database users match this view.</td></tr>'}</tbody></table></div></section>`;
}

function renderTeams() {
  const query = state.search.toLowerCase();
  const visible = teams.filter((team) => !query || `${team.name} ${team.owner} ${team.model} ${team.assignee}`.toLowerCase().includes(query));
  if (!visible.some((team) => team.id === state.selectedTeam)) state.selectedTeam = visible[0]?.id || teams[0]?.id || null;
  const team = teamById(state.selectedTeam);
  if (!team) {
    elements.pageActions.innerHTML = `<button class="role-button" type="button" data-admin-view="people">${icon("user")} Manage roster</button>`;
    elements.content.innerHTML = '<section class="role-card shell-empty">No governance teams match this view.</section>';
    return;
  }
  elements.pageActions.innerHTML = `<button class="role-button" type="button" data-admin-view="people">${icon("user")} Manage roster</button><button class="role-button primary" type="button" data-edit-team="${escapeHtml(team.id)}">${icon("settings")} Edit team routing</button>`;
  elements.content.innerHTML = `<div class="admin-two-pane"><section class="role-card"><header class="role-card-header"><div><h2>Governance teams</h2><p>${visible.length} matching teams</p></div></header><div class="admin-list">${visible.map((candidate) => `<button class="${candidate.id === team.id ? "active" : ""}" type="button" data-select-team="${escapeHtml(candidate.id)}"><span><strong>${escapeHtml(candidate.name)}</strong><small>${escapeHtml(candidate.model)}</small></span><span class="status-pill good">${candidate.members.length}</span></button>`).join("")}</div></section><section class="role-card config-detail"><header class="config-detail-header"><div><h2>${escapeHtml(team.name)}</h2><p>Configuration ${escapeHtml(team.version)} · published</p></div><button class="role-button" type="button" data-edit-team="${escapeHtml(team.id)}">Edit routing</button></header><div class="config-grid"><div class="config-block"><small>Administrative owner</small><strong>${escapeHtml(team.owner)}</strong><span>Maintains the team’s operating configuration.</span></div><div class="config-block"><small>Routing model</small><strong>${escapeHtml(team.model)}</strong><span>${team.assignee === "None" ? "Any active group member may act; first in wins." : `Primary assignee: ${escapeHtml(team.assignee)}.`}</span></div><div class="config-block"><small>Assignment group</small><strong>${team.members.length} people</strong><span>${team.members.map(escapeHtml).join(" · ")}</span></div><div class="config-block"><small>Default SLA</small><strong>${team.defaultSla} business days</strong><span>Finer request-type or risk-tier values override this fallback.</span></div><div class="config-block"><small>Question set</small><strong>${team.questions} questions</strong><span>Stored with triggers and SLA values in the team bundle.</span></div><div class="config-block"><small>Controls repository</small><strong>${team.controls === "#" ? "Not configured" : "Current link maintained"}</strong><span>${team.controls === "#" ? "Add the approved repository URL before publication." : escapeHtml(team.controls)}</span></div></div></section></div>`;
}

function renderConfiguration() {
  const query = state.search.toLowerCase();
  const visible = bundles.filter((bundle) => !query || `${bundle.team} ${bundle.version} ${bundle.status} ${bundle.author}`.toLowerCase().includes(query));
  const drafts = bundles.filter((bundle) => bundle.status === "Draft").length;
  elements.pageActions.innerHTML = `<button class="role-button" type="button" data-config-history="all">${icon("audit")} Version history</button>${bundles[0] ? `<button class="role-button primary" type="button" data-edit-bundle="${escapeHtml(bundles[0].id)}">${icon("draft")} Create draft</button>` : ""}`;
  elements.content.innerHTML = `<section class="role-card portfolio-section"><header class="role-card-header"><div><h2>Team configuration bundles</h2><p>Criteria, questions, and SLA values publish together as one attributed version.</p></div><span class="status-pill ${drafts ? "alert" : "good"}">${drafts} drafts</span></header><div class="data-table-wrap"><table class="data-table"><thead><tr><th>Governance team</th><th>Questions</th><th>Triggers</th><th>Default SLA</th><th>Version</th><th>Updated</th><th></th></tr></thead><tbody>${visible.length ? visible.map((bundle) => `<tr><td><span class="table-title"><strong>${escapeHtml(bundle.team)}</strong><small>${escapeHtml(bundle.author)}</small></span></td><td>${bundle.questions}</td><td>${bundle.triggers}</td><td>${bundle.defaultSla} days</td><td><span class="status-pill ${bundle.status === "Draft" ? "alert" : "good"}">${escapeHtml(bundle.version)} · ${escapeHtml(bundle.status)}</span></td><td>${escapeHtml(bundle.updated)}</td><td><div class="table-actions"><button class="inline-action" type="button" data-edit-bundle="${escapeHtml(bundle.id)}">Edit</button>${bundle.status === "Draft" ? `<button class="inline-action primary" type="button" data-publish-bundle="${escapeHtml(bundle.id)}">Publish</button>` : `<button class="inline-action" type="button" data-config-history="${escapeHtml(bundle.id)}">History</button>`}</div></td></tr>`).join("") : '<tr><td class="table-empty" colspan="7">No configuration bundles match this view.</td></tr>'}</tbody></table></div></section><section class="admin-banner"><span>${icon("lock")}</span><div><strong>Version pinning is enforced:</strong> publishing changes only affects new requests. Every in-flight request keeps the question, trigger, and SLA version captured when it started.</div></section>`;
}

function renderSla() {
  const query = state.search.toLowerCase();
  const visible = slaRules.filter((rule) => !query || `${rule.team} ${rule.requestType} ${rule.risk}`.toLowerCase().includes(query));
  elements.pageActions.innerHTML = `<button class="role-button primary" type="button" data-add-sla>${icon("clock")} Add SLA rule</button>`;
  elements.content.innerHTML = `<section class="role-card"><header class="role-card-header"><div><h2>Request-level SLA by complexity</h2><p>Separate from governance-team cycle clocks. In-flight requests keep their starting value.</p></div><span class="status-pill alert">Derivation in refinement</span></header><div class="config-grid admin-config-padding">${complexitySlas.length ? complexitySlas.map((rule) => `<div class="config-block"><small>${escapeHtml(rule.tier)} complexity</small><strong>${rule.days} business days</strong><span>${escapeHtml(rule.note)}</span><button class="inline-action" type="button" data-edit-complexity="${escapeHtml(rule.tier)}">Edit value</button></div>`).join("") : '<div class="shell-empty">No complexity SLA values configured.</div>'}</div></section><section class="role-card portfolio-section"><header class="role-card-header"><div><h2>Team cycle SLA rules</h2><p>Resolution order: team + request type + risk tier, then team default.</p></div></header><div class="data-table-wrap"><table class="data-table"><thead><tr><th>Governance team</th><th>Request type</th><th>Risk tier</th><th>Business days</th><th></th></tr></thead><tbody>${visible.length ? visible.map((rule) => `<tr><td><strong>${escapeHtml(rule.team)}</strong></td><td>${escapeHtml(rule.requestType)}</td><td>${escapeHtml(rule.risk)}</td><td>${rule.days}</td><td><button class="inline-action" type="button" data-edit-sla="${rule.id}">Edit</button></td></tr>`).join("") : '<tr><td class="table-empty" colspan="5">No SLA rules match this view.</td></tr>'}</tbody></table></div></section>`;
}

function renderControls() {
  const query = state.search.toLowerCase();
  const visible = teams.filter((team) => !query || `${team.name} ${team.controls}`.toLowerCase().includes(query));
  elements.pageActions.innerHTML = "";
  elements.content.innerHTML = `<section class="role-card portfolio-section"><header class="role-card-header"><div><h2>Controls repository links</h2><p>Reviewers always see the centrally maintained reference for their team.</p></div></header><div class="data-table-wrap"><table class="data-table"><thead><tr><th>Governance team</th><th>Controls reference</th><th>Configuration</th><th></th></tr></thead><tbody>${visible.length ? visible.map((team) => `<tr><td><strong>${escapeHtml(team.name)}</strong></td><td>${team.controls === "#" ? '<span>Not configured</span>' : `<a href="${escapeHtml(Core.safeUrl(team.controls))}" target="_blank" rel="noreferrer">${escapeHtml(team.controls)}</a>`}</td><td>${escapeHtml(team.version)}</td><td><button class="inline-action" type="button" data-edit-controls="${escapeHtml(team.id)}">Update</button></td></tr>`).join("") : '<tr><td class="table-empty" colspan="4">No controls references match this view.</td></tr>'}</tbody></table></div></section>`;
}

function renderAudit() {
  const query = state.search.toLowerCase();
  const visible = audits.filter((event) => !query || `${event.time} ${event.actor} ${event.action} ${event.target} ${event.detail}`.toLowerCase().includes(query));
  elements.pageActions.innerHTML = `<button class="role-button" type="button" data-export-audit>${icon("audit")} Export visible history</button>`;
  elements.content.innerHTML = `<section class="role-card"><header class="role-card-header"><div><h2>Append-only event history</h2><p>Nothing here can be edited or erased.</p></div><span class="status-pill good">${visible.length} events</span></header><div>${visible.length ? visible.map((event) => `<article class="audit-event"><time>${escapeHtml(event.time)}</time><strong>${escapeHtml(event.actor)}</strong><div><strong>${escapeHtml(event.action)}</strong><br><span>${escapeHtml(event.detail)}</span></div><span>${escapeHtml(event.target)}</span></article>`).join("") : '<div class="shell-empty">No audit events match this view.</div>'}</div></section>`;
}

function renderCurrent() {
  elements.draftCount.textContent = bundles.filter((bundle) => bundle.status === "Draft").length;
  if (state.view === "overview") renderOverview();
  if (state.view === "people") renderPeople();
  if (state.view === "teams") renderTeams();
  if (state.view === "configuration") renderConfiguration();
  if (state.view === "sla") renderSla();
  if (state.view === "controls") renderControls();
  if (state.view === "audit") renderAudit();
}

function setView(view) {
  state.view = view;
  state.search = "";
  elements.search.value = "";
  const [title, description] = viewMeta[view] || viewMeta.overview;
  elements.pageTitle.textContent = title;
  elements.pageDescription.textContent = description;
  elements.headerTitle.textContent = view === "overview" ? "Administration" : title;
  elements.search.placeholder = view === "overview" ? "Search administration…" : `Search ${title.toLowerCase()}…`;
  document.querySelectorAll("[data-admin-view]").forEach((button) => button.classList.toggle("active", button.dataset.adminView === view && button.classList.contains("dashboard-nav-link")));
  renderCurrent();
  document.querySelector(".workspace-scroll").scrollTo({ top: 0, behavior: "smooth" });
}

function openTeamModal(team) {
  if (!team) return;
  openModal({
    title: `Configure ${team.name}`,
    body: `<label class="field"><span>Administrative owner</span><input name="owner" value="${escapeHtml(team.owner)}" required /></label><label class="field"><span>Routing model</span><select name="model"><option ${team.model.startsWith("Designated") ? "selected" : ""}>Designated approval assignee</option><option ${team.model.startsWith("Assignment") ? "selected" : ""}>Assignment group · first in wins</option></select></label><label class="field"><span>Designated assignee</span><select name="assignee"><option>None</option>${assigneeOptions(team, team.assignee)}</select></label><label class="field"><span>Assignment group members</span><textarea name="members" required>${escapeHtml(team.members.join(", "))}</textarea></label><p class="field-note">A designated assignee is notified first and may reassign within the team. Otherwise every group member is notified and the first person to act wins the lock.</p>`,
    submitLabel: "Save routing model",
    onSubmit: (data) => { team.owner = data.get("owner"); team.model = data.get("model"); team.assignee = data.get("assignee"); team.members = String(data.get("members")).split(",").map((name) => name.trim()).filter(Boolean); addAudit("Team routing updated", team.name, `${team.model}; owner ${team.owner}`); showToast(`${team.name} routing updated.`); renderCurrent(); },
  });
}

function openBundleModal(bundle) {
  if (!bundle) return;
  const questionSample = bundle.questionSet || `Describe the ${bundle.team} impact that applies to this request.\nIdentify the evidence available for review.`;
  const triggerRule = bundle.triggerRule || `Activate ${bundle.team} when the published request criteria match.`;
  openModal({
    title: `Edit ${bundle.team} configuration`,
    body: `<p class="field-note"><strong>${escapeHtml(bundle.version)}</strong> · ${escapeHtml(bundle.status)}. Saving creates or updates a draft; the engine continues using the published version until you publish.</p><div class="modal-grid"><label class="field"><span>Question count</span><input type="number" min="0" name="questions" value="${bundle.questions}" required /></label><label class="field"><span>Trigger criteria count</span><input type="number" min="0" name="triggers" value="${bundle.triggers}" required /></label></div><label class="field"><span>Question set · one question per line</span><textarea name="questionSet" required>${escapeHtml(questionSample)}</textarea></label><label class="field"><span>Trigger rule</span><textarea name="triggerRule" required>${escapeHtml(triggerRule)}</textarea></label><label class="field"><span>Default team SLA · business days</span><input type="number" min="1" name="sla" value="${bundle.defaultSla}" required /></label><label class="field"><span>Change summary</span><textarea name="summary" required placeholder="Describe the questions, trigger logic, or SLA change"></textarea></label>`,
    submitLabel: "Save draft",
    onSubmit: (data) => { bundle.questions = Number(data.get("questions")); bundle.triggers = Number(data.get("triggers")); bundle.questionSet = data.get("questionSet"); bundle.triggerRule = data.get("triggerRule"); bundle.defaultSla = Number(data.get("sla")); if (bundle.status !== "Draft") bundle.version = `${bundle.version}-draft`; bundle.status = "Draft"; bundle.author = signedInAdmin(); bundle.updated = "Just now"; addAudit("Configuration draft saved", bundle.team, data.get("summary")); showToast(`${bundle.team} draft saved. Published routing is unchanged.`); renderCurrent(); },
  });
}

function publishBundle(bundle) {
  if (!bundle) return;
  openModal({
    title: `Publish ${bundle.team} configuration`,
    body: `<p class="field-note warning">New requests will use ${escapeHtml(bundle.version)}. In-flight requests stay pinned to the versions they started with.</p><div class="config-grid"><div class="config-block"><small>Questions</small><strong>${bundle.questions}</strong></div><div class="config-block"><small>Trigger criteria</small><strong>${bundle.triggers}</strong></div><div class="config-block"><small>Default SLA</small><strong>${bundle.defaultSla} business days</strong></div><div class="config-block"><small>Author</small><strong>${escapeHtml(bundle.author)}</strong></div></div><label class="field"><span>Publication note</span><textarea name="note" required placeholder="Why is this version ready?"></textarea></label>`,
    submitLabel: "Publish version",
    onSubmit: (data) => { bundle.status = "Published"; bundle.version = bundle.version.replace("-draft", ""); bundle.updated = "Just now"; const team = teamById(bundle.id); if (team) { team.questions = bundle.questions; team.defaultSla = bundle.defaultSla; team.version = bundle.version; } addAudit("Configuration published", `${bundle.team} · ${bundle.version}`, data.get("note")); showToast(`${bundle.team} ${bundle.version} published for new requests.`); renderCurrent(); },
  });
}

function showBundleHistory(id) {
  const bundle = id === "all" ? null : bundles.find((candidate) => candidate.id === id);
  const label = bundle?.team || "All configuration";
  openModal({ title: `${label} version history`, body: `<div>${[0,1,2].map((offset) => { const base = bundle?.version.replace("-draft", "") || `v${4 - offset}.0`; return `<div class="version-row"><div><strong>${escapeHtml(offset === 0 ? base : `Previous published version ${offset}`)}</strong><small>${offset === 0 ? "Current record" : `Retired ${offset * 18} days ago`} · immutable</small></div><span class="status-pill ${offset === 0 ? "good" : "muted"}">${offset === 0 ? (bundle?.status || "Published") : "Retired"}</span></div>`; }).join("")}</div>`, submitLabel: "" });
}

function openComplexityModal(rule) {
  if (!rule) return;
  openModal({ title: `${rule.tier} complexity SLA`, body: `<label class="field"><span>Business days</span><input name="days" type="number" min="1" value="${rule.days}" required /></label><label class="field"><span>Change reason</span><textarea name="reason" required></textarea></label><p class="field-note warning">The relationship between AI risk tier and cross-request complexity remains under business confirmation. Treat this value as provisional until the policy is approved.</p>`, submitLabel: "Save value", onSubmit: (data) => { const before = rule.days; rule.days = Core.number(data.get("days"), rule.days, 1); addAudit("Request-level SLA changed", `${rule.tier} complexity`, `${before} → ${rule.days} business days`); showToast(`${rule.tier} complexity SLA updated.`); renderCurrent(); } });
}

function openSlaModal(rule = null) {
  const isNew = !rule;
  openModal({ title: isNew ? "Add team SLA rule" : "Edit team SLA rule", body: `<label class="field"><span>Governance team</span><select name="team">${teamOptions(rule?.team)}</select></label><div class="modal-grid"><label class="field"><span>Request type</span><input name="type" value="${escapeHtml(rule?.requestType || "All request types")}" required /></label><label class="field"><span>Risk tier</span><select name="risk"><option ${rule?.risk === "Default" ? "selected" : ""}>Default</option><option ${rule?.risk === "Low" ? "selected" : ""}>Low</option><option ${rule?.risk === "Medium" ? "selected" : ""}>Medium</option><option ${rule?.risk === "High" ? "selected" : ""}>High</option></select></label></div><label class="field"><span>Business days</span><input name="days" type="number" min="1" value="${rule?.days || 30}" required /></label><p class="field-note">The engine selects the most specific matching value, then falls back to the team default.</p>`, submitLabel: isNew ? "Add rule" : "Save rule", onSubmit: (data) => { const target = rule || { id: Math.max(0, ...slaRules.map((item) => item.id)) + 1 }; Object.assign(target, { team: Core.text(data.get("team"), "Unassigned"), requestType: Core.text(data.get("type"), "All request types"), risk: Core.text(data.get("risk"), "Default"), days: Core.number(data.get("days"), 30, 1) }); if (isNew) slaRules.push(target); addAudit(isNew ? "SLA rule added" : "SLA rule changed", target.team, `${target.requestType} · ${target.risk} · ${target.days} business days`); showToast(`SLA rule ${isNew ? "added" : "updated"}.`); renderCurrent(); } });
}

function openControlsModal(team) {
  if (!team) return;
  openModal({ title: `Update ${team.name} controls reference`, body: `<label class="field"><span>Repository URL</span><input type="url" name="url" value="${escapeHtml(team.controls === "#" ? "" : team.controls)}" required /></label><label class="field"><span>Change reason</span><textarea name="reason" required></textarea></label><p class="field-note">The new reference appears centrally on every future reviewer view for this team.</p>`, submitLabel: "Update link", onSubmit: (data) => { const nextUrl = Core.safeUrl(data.get("url"), ""); let secure = false; try { secure = new URL(nextUrl).protocol === "https:"; } catch { secure = false; } if (!secure) { showToast("Enter a valid HTTPS controls URL."); return false; } team.controls = nextUrl; addAudit("Controls link updated", team.name, data.get("reason")); showToast(`${team.name} controls link updated.`); renderCurrent(); } });
}

elements.search.addEventListener("input", () => { state.search = elements.search.value; renderCurrent(); });
document.addEventListener("keydown", (event) => { if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); elements.search.focus(); } });

document.addEventListener("click", (event) => {
  const view = event.target.closest("[data-admin-view]");
  if (view) setView(view.dataset.adminView);
  const selectTeam = event.target.closest("[data-select-team]");
  if (selectTeam) { state.selectedTeam = selectTeam.dataset.selectTeam; renderTeams(); }
  const editTeam = event.target.closest("[data-edit-team]");
  if (editTeam) openTeamModal(teamById(editTeam.dataset.editTeam));
  const editBundle = event.target.closest("[data-edit-bundle]");
  if (editBundle) openBundleModal(bundles.find((bundle) => bundle.id === editBundle.dataset.editBundle));
  const publish = event.target.closest("[data-publish-bundle]");
  if (publish) publishBundle(bundles.find((bundle) => bundle.id === publish.dataset.publishBundle));
  const history = event.target.closest("[data-config-history]");
  if (history) showBundleHistory(history.dataset.configHistory);
  const complexity = event.target.closest("[data-edit-complexity]");
  if (complexity) openComplexityModal(complexitySlas.find((rule) => rule.tier === complexity.dataset.editComplexity));
  if (event.target.closest("[data-add-sla]")) openSlaModal();
  const editSla = event.target.closest("[data-edit-sla]");
  if (editSla) openSlaModal(slaRules.find((rule) => rule.id === Number(editSla.dataset.editSla)));
  const controls = event.target.closest("[data-edit-controls]");
  if (controls) openControlsModal(teamById(controls.dataset.editControls));
  if (event.target.closest("[data-export-audit]")) { const query = state.search.toLowerCase(); const visible = audits.filter((item) => !query || `${item.time} ${item.actor} ${item.action} ${item.target} ${item.detail}`.toLowerCase().includes(query)); Core.downloadJson(`govhub-audit-${new Date().toISOString().slice(0, 10)}.json`, visible); showToast(`${visible.length} audit events exported.`); }
});

Core.guardedRender(elements.content, "Administration unavailable", () => setView("overview"));

fetch("/api/admin/users", { credentials: "same-origin", headers: { accept: "application/json" } })
  .then((response) => response.ok ? response.json() : Promise.reject(new Error("User directory unavailable")))
  .then((payload) => {
    people = Core.array(payload.items).map((user, index) => ({
      id: Core.text(user.username, `user-${index + 1}`),
      name: Core.text(user.name, user.username),
      email: Core.text(user.username, "Unknown username"),
      team: Core.text(user.team, "Unassigned"),
      role: Core.text(user.roleLabel, user.role),
      open: 0,
      status: "Active",
    }));
    renderCurrent();
  })
  .catch((error) => showToast(error.message));
