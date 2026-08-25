const Core = window.GovHubCore;

const defaultWorkItems = [
  {
    id: "GOV-2026-0142",
    title: "AI Prior Authorization Assistant",
    portal: "reviewer",
    stage: "reviewer",
    meta: "Responsible AI · Approver · High risk",
    detail: "Evidence review is incomplete",
    tag: "SLA attention",
    tagClass: "attention",
    timing: "Due tomorrow",
    attention: true,
  },
  {
    id: "GOV-2026-0158",
    title: "Offshore support expansion",
    portal: "submitter",
    stage: "clarification",
    meta: "OAGC · Request owner",
    detail: "Clarification response received",
    tag: "Continue request",
    tagClass: "clarification",
    timing: "Updated 9:18 AM",
    attention: true,
  },
  {
    id: "GOV-2026-0164",
    title: "Vendor model production request",
    portal: "reviewer",
    stage: "reviewer",
    meta: "Information Security · Approver · Moderate risk",
    detail: "Two evidence items remain",
    tag: "Review assigned",
    tagClass: "",
    timing: "2 days left",
    attention: true,
  },
  {
    id: "GOV-2026-0139",
    title: "Clinical data pilot",
    portal: "submitter",
    stage: "submitted",
    meta: "9 governance teams · Request owner",
    detail: "Questionnaire complete and routed",
    tag: "Track request",
    tagClass: "",
    timing: "On track",
    attention: false,
  },
  {
    id: "GOV-2026-0161",
    title: "Member communications assistant",
    portal: "reviewer",
    stage: "reviewer",
    meta: "Privacy · Informed · Moderate risk",
    detail: "No reviewer action required yet",
    tag: "Monitor",
    tagClass: "",
    timing: "4 days left",
    attention: false,
  },
  {
    id: "GOV-2026-0167",
    title: "Benefit Policy Search",
    portal: "submitter",
    stage: "intake",
    meta: "General intake · Request owner",
    detail: "8 of 12 answers complete",
    tag: "Resume intake",
    tagClass: "",
    timing: "Draft",
    attention: false,
  },
];

function normalizeWorkItem(item, index) {
  const allowedPortals = ["submitter", "reviewer", "taskforce", "admin"];
  const portal = allowedPortals.includes(item.portal) ? item.portal : "submitter";
  return {
    id: Core.text(item.id, `GOV-${String(index + 1).padStart(4, "0")}`),
    title: Core.text(item.title, "Untitled governance request"),
    portal,
    stage: Core.text(item.stage, portal === "reviewer" ? "reviewer" : "intake"),
    meta: Core.text(item.meta, "Governance request"),
    detail: Core.text(item.detail, "No additional detail recorded"),
    tag: Core.text(item.tag, "Open"),
    tagClass: Core.id(item.tagClass, ""),
    timing: Core.text(item.timing, "No due date"),
    attention: Core.boolean(item.attention),
  };
}

const workItems = Core.collection("dashboard.workItems", defaultWorkItems, normalizeWorkItem);
const dashboardSummary = Core.resolve("dashboard.summary", { decidedThisMonth: 12, adminDrafts: 2 }, (value) => ({
  decidedThisMonth: Core.number(value.decidedThisMonth, 0, 0),
  adminDrafts: Core.number(value.adminDrafts, 0, 0),
}));

const state = {
  scope: "all",
  filter: "all",
  search: "",
  navCollapsed: true,
};

const elements = {
  navToggle: document.querySelector("#dashboard-nav-toggle"),
  mobileNavButton: document.querySelector("#mobile-nav-button"),
  profile: document.querySelector("#dashboard-profile"),
  profileMenu: document.querySelector("#dashboard-profile-menu"),
  notificationButton: document.querySelector("#notification-button"),
  notificationPanel: document.querySelector("#notification-panel"),
  globalSearch: document.querySelector("#global-search"),
  scopeSwitch: document.querySelector("#scope-switch"),
  workList: document.querySelector("#work-list"),
  agentMessages: document.querySelector("#agent-messages"),
  agentForm: document.querySelector("#agent-form"),
  agentInput: document.querySelector("#agent-input"),
  toast: document.querySelector("#dashboard-toast"),
};

function escapeHtml(value) {
  return Core.escapeHtml(value);
}

function icon(name) {
  return `<svg aria-hidden="true"><use href="#icon-${Core.id(name, "grid")}" /></svg>`;
}

function portalHref(portal) {
  const routes = { submitter: "submitter.html", reviewer: "reviewer.html", taskforce: "taskforce.html", admin: "admin.html" };
  return Core.route(routes[portal] || routes.submitter);
}

function filteredWork() {
  const query = state.search.trim().toLowerCase();
  return workItems.filter((item) => {
    const scopeMatch = state.scope === "all" || item.portal === state.scope;
    const filterMatch = state.filter === "all"
      || (state.filter === "attention" && item.attention)
      || (state.filter === "decided" && false)
      || item.stage === state.filter
      || item.portal === state.filter;
    const searchMatch = !query || `${item.id} ${item.title} ${item.meta} ${item.detail}`.toLowerCase().includes(query);
    return scopeMatch && filterMatch && searchMatch;
  });
}

function renderWork() {
  const visible = filteredWork();
  elements.workList.innerHTML = visible.length ? visible.map((item) => `
    <button class="work-item" type="button" data-open-work="${escapeHtml(item.id)}">
      <span class="work-type ${escapeHtml(item.portal)}">${icon(item.portal === "reviewer" ? "review" : "plus")}</span>
      <span class="work-copy">
        <span><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.id)}</small></span>
        <em>${escapeHtml(item.meta)}</em>
        <span class="work-tag ${escapeHtml(item.tagClass)}">${escapeHtml(item.tag)}</span>
      </span>
      <span class="work-time ${item.attention ? "attention" : ""}"><small>${item.portal === "reviewer" ? "Team clock" : "Status"}</small><strong>${escapeHtml(item.timing)}</strong></span>
      ${icon("chevron")}
    </button>`).join("") : '<p class="empty-work">No work matches this view. Clear the filter or search to see everything.</p>';
}

function renderSummary() {
  const submitter = workItems.filter((item) => item.portal === "submitter" && item.stage !== "decided");
  const reviewer = workItems.filter((item) => item.portal === "reviewer" && item.stage !== "decided");
  const attention = workItems.filter((item) => item.attention);
  const clarifications = workItems.filter((item) => item.stage === "clarification");
  const decided = Math.max(dashboardSummary.decidedThisMonth, workItems.filter((item) => item.stage === "decided").length);
  const values = {
    "portal-submitter-count": submitter.length,
    "portal-reviewer-count": reviewer.length,
    "portal-taskforce-count": attention.length,
    "portal-admin-count": dashboardSummary.adminDrafts,
    "metric-active-count": workItems.filter((item) => item.stage !== "decided").length,
    "metric-attention-count": attention.length,
    "metric-clarification-count": clarifications.length,
    "metric-decided-count": decided,
    "flow-intake-count": workItems.filter((item) => item.stage === "intake").length,
    "flow-submitted-count": workItems.filter((item) => item.stage === "submitted").length,
    "flow-review-count": reviewer.length,
    "flow-clarification-count": clarifications.length,
    "flow-decision-count": decided,
  };
  Object.entries(values).forEach(([id, value]) => {
    const element = document.getElementById(id);
    if (element) element.textContent = value;
  });
  const notificationPanel = document.querySelector("#notification-panel");
  const notificationItems = attention.slice(0, 3);
  notificationPanel.innerHTML = `<div><strong>Notifications</strong><span>${notificationItems.length} new</span></div>${notificationItems.length ? notificationItems.map((item) => `<button type="button" data-open-work="${escapeHtml(item.id)}"><b>${escapeHtml(item.tag)}</b><small>${escapeHtml(item.title)} · ${escapeHtml(item.timing)}</small></button>`).join("") : '<p class="empty-work">No new notifications.</p>'}`;
}

function setNavCollapsed(collapsed) {
  state.navCollapsed = collapsed;
  document.body.classList.toggle("dashboard-nav-collapsed", collapsed);
  elements.navToggle.setAttribute("aria-expanded", String(!collapsed));
  elements.navToggle.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation");
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.hidden = false;
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => { elements.toast.hidden = true; }, 2300);
}

function setScope(scope) {
  state.scope = scope;
  state.filter = "all";
  elements.scopeSwitch.querySelectorAll("[data-scope]").forEach((button) => {
    button.classList.toggle("active", button.dataset.scope === scope);
  });
  renderWork();
}

function setWorkFilter(filter) {
  state.filter = filter;
  if (filter === "reviewer") state.scope = "reviewer";
  else if (filter === "intake" || filter === "submitted") state.scope = "submitter";
  else state.scope = "all";
  elements.scopeSwitch.querySelectorAll("[data-scope]").forEach((button) => {
    button.classList.toggle("active", button.dataset.scope === state.scope);
  });
  renderWork();
  document.querySelector(".work-card").scrollIntoView({ behavior: "smooth", block: "center" });
  if (filter === "decided") showToast("Decision history opens from the reviewer workspace.");
}

function agentResponse(prompt) {
  const normalized = prompt.toLowerCase();
  const attention = workItems.filter((item) => item.attention);
  const clarifications = workItems.filter((item) => item.stage === "clarification");
  const reviews = workItems.filter((item) => item.portal === "reviewer" && item.stage !== "decided");
  if (/prioriti|today|needs me|brief/.test(normalized)) {
    if (!attention.length) return "<p>No work is currently marked for attention.</p>";
    return `<p><strong>Start with ${attention.length === 1 ? "this item" : `these ${attention.length} items`}:</strong></p><ol>${attention.slice(0, 5).map((item) => `<li><strong>${escapeHtml(item.title)}</strong> — ${escapeHtml(item.detail)} · ${escapeHtml(item.timing)}</li>`).join("")}</ol><button type="button" data-work-filter="attention">Show priority work</button>`;
  }
  if (/sla|overdue|risk/.test(normalized)) {
    const atRisk = attention.filter((item) => /sla|due|day|overdue/i.test(`${item.tag} ${item.timing}`));
    if (!atRisk.length) return "<p>No SLA risk is present in the current data.</p>";
    return `<p><strong>${atRisk.length} ${atRisk.length === 1 ? "item needs" : "items need"} SLA attention.</strong></p><ul>${atRisk.map((item) => `<li>${escapeHtml(item.title)} — ${escapeHtml(item.timing)}</li>`).join("")}</ul><button type="button" data-open-work="${escapeHtml(atRisk[0].id)}">Open highest priority</button>`;
  }
  if (/route|routing|team/.test(normalized)) {
    const teams = [...new Set(reviews.map((item) => item.meta.split("·")[0].trim()).filter(Boolean))];
    return `<p><strong>${reviews.length} active ${reviews.length === 1 ? "review is" : "reviews are"} assigned.</strong>${teams.length ? ` Current teams: ${teams.map(escapeHtml).join(", ")}.` : ""}</p><button type="button" data-open-portal="reviewer">Open review routing</button>`;
  }
  if (/clarif/.test(normalized)) {
    if (!clarifications.length) return "<p>No clarification responses are waiting in the current data.</p>";
    return `<p><strong>${clarifications.length} clarification ${clarifications.length === 1 ? "response is" : "responses are"} ready.</strong></p><ul>${clarifications.map((item) => `<li>${escapeHtml(item.title)} — ${escapeHtml(item.detail)}</li>`).join("")}</ul><button type="button" data-open-work="${escapeHtml(clarifications[0].id)}">Open clarification</button>`;
  }
  if (/responsible ai|rai/.test(normalized)) {
    const rai = reviews.filter((item) => /responsible ai|rai/i.test(item.meta));
    return `<p>Responsible AI has <strong>${rai.length} active ${rai.length === 1 ? "review" : "reviews"}</strong> in the current workspace.${rai.some((item) => item.attention) ? " At least one needs attention." : " None are marked for attention."}</p><button type="button" data-open-portal="reviewer">Open RAI reviews</button>`;
  }
  return `<p>You currently have <strong>${workItems.filter((item) => item.portal === "submitter" && item.stage !== "decided").length} active requests</strong> and <strong>${reviews.length} assigned reviews</strong>. ${attention.length} ${attention.length === 1 ? "item needs" : "items need"} attention and ${clarifications.length} ${clarifications.length === 1 ? "clarification is" : "clarifications are"} ready.</p><p>Ask me to prioritize the work, explain routing, or show SLA risk.</p>`;
}

function sendAgentMessage(prompt) {
  const text = prompt.trim();
  if (!text) return;
  elements.agentMessages.insertAdjacentHTML("beforeend", `
    <article class="agent-message user"><p>${escapeHtml(text)}</p></article>
    <article class="agent-message assistant"><span>${icon("spark")}</span><div>${agentResponse(text)}</div></article>`);
  elements.agentInput.value = "";
  elements.agentInput.style.height = "auto";
  elements.agentMessages.scrollTop = elements.agentMessages.scrollHeight;
}

function openWork(id) {
  const item = workItems.find((candidate) => candidate.id === id);
  if (!item) return;
  window.location.href = portalHref(item.portal);
}

elements.navToggle.addEventListener("click", () => {
  if (window.matchMedia("(max-width: 720px)").matches) {
    document.body.classList.remove("mobile-dashboard-nav-open");
    return;
  }
  setNavCollapsed(!state.navCollapsed);
});

elements.mobileNavButton.addEventListener("click", () => {
  document.body.classList.add("mobile-dashboard-nav-open");
});

elements.profile.addEventListener("click", () => {
  const open = elements.profileMenu.hidden;
  elements.profileMenu.hidden = !open;
  elements.profile.setAttribute("aria-expanded", String(open));
});

elements.notificationButton.addEventListener("click", () => {
  const open = elements.notificationPanel.hidden;
  elements.notificationPanel.hidden = !open;
  elements.notificationButton.setAttribute("aria-expanded", String(open));
});

elements.scopeSwitch.addEventListener("click", (event) => {
  const button = event.target.closest("[data-scope]");
  if (button) setScope(button.dataset.scope);
});

elements.globalSearch.addEventListener("input", () => {
  state.search = elements.globalSearch.value;
  state.filter = "all";
  renderWork();
});

elements.globalSearch.addEventListener("keydown", (event) => {
  if (event.key === "Enter") document.querySelector(".work-card").scrollIntoView({ behavior: "smooth", block: "center" });
});

elements.agentForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendAgentMessage(elements.agentInput.value);
});

elements.agentInput.addEventListener("input", () => {
  elements.agentInput.style.height = "auto";
  elements.agentInput.style.height = `${Math.min(elements.agentInput.scrollHeight, 100)}px`;
});

elements.agentInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    elements.agentForm.requestSubmit();
  }
});

document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    elements.globalSearch.focus();
  }
  if (event.key === "Escape") {
    elements.notificationPanel.hidden = true;
    elements.profileMenu.hidden = true;
    document.body.classList.remove("mobile-dashboard-nav-open");
  }
});

document.addEventListener("click", (event) => {
  const prompt = event.target.closest("[data-agent-prompt]");
  if (prompt) sendAgentMessage(prompt.dataset.agentPrompt);

  const filter = event.target.closest("[data-work-filter]");
  if (filter) setWorkFilter(filter.dataset.workFilter);

  const work = event.target.closest("[data-open-work]");
  if (work) openWork(work.dataset.openWork);

  const portal = event.target.closest("[data-open-portal]");
  if (portal) window.location.href = portalHref(portal.dataset.openPortal);

  if (!event.target.closest("#notification-panel, #notification-button")) {
    elements.notificationPanel.hidden = true;
    elements.notificationButton.setAttribute("aria-expanded", "false");
  }
  if (!event.target.closest("#dashboard-profile-menu, #dashboard-profile")) {
    elements.profileMenu.hidden = true;
    elements.profile.setAttribute("aria-expanded", "false");
  }
});

Core.guardedRender(elements.workList, "Command center unavailable", () => {
  renderSummary();
  renderWork();
  setNavCollapsed(true);
});
