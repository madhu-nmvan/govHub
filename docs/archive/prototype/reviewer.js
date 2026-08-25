const Core = window.GovHubCore;
const DAY = 24 * 60 * 60 * 1000;
const now = new Date();
const signedInUser = () => window.GovHubCurrentUser || { name: "Demo Rev", initials: "DR" };

function relativeDate(days, hours = 0) {
  return new Date(now.getTime() + (days * DAY) + (hours * 60 * 60 * 1000));
}

const generalQuestionTemplates = [
  {
    key: "approvalScope",
    label: "Approval needed",
    question: "What permission do you need from governance?",
    icon: "route",
  },
  {
    key: "requestName",
    label: "Request name",
    question: "What product, offering, AI capability, or security risk needs approval?",
    icon: "note",
  },
  {
    key: "requestedAction",
    label: "Permission requested now",
    question: "What are you asking permission to do now?",
    icon: "check",
  },
  {
    key: "businessPurpose",
    label: "Purpose and outcome",
    question: "Describe the request, its objectives and expected outcome, and the business or healthcare process it creates or changes. What happens if it fails or is misused?",
    icon: "note",
  },
  {
    key: "businessImpact",
    label: "People and markets affected",
    question: "Identify the lines of business, business units, and/or markets or states in scope. Who is directly affected, and could the change materially benefit or negatively affect members, providers, clients, or associates?",
    icon: "team",
  },
  {
    key: "aiUse",
    label: "AI involvement",
    question: "Does this request involve the use of AI, machine learning, or a large language model?",
    icon: "spark",
  },
  {
    key: "aiProfile",
    label: "AI model and capability",
    question: "What model category, AI models, and capability type are proposed, and are the software and platforms already approved?",
    icon: "spark",
  },
  {
    key: "dataUse",
    label: "Data use",
    question: "Will the request use protected or sensitive data? Name the categories and whether production data will train or fine-tune AI.",
    icon: "shield",
  },
  {
    key: "delivery",
    label: "Hosting, vendor, and location",
    question: "Where will it be hosted or deployed, is a vendor involved, and will anything be internet-facing, externally connected, or accessed offshore?",
    icon: "route",
  },
  {
    key: "securityExposure",
    label: "Access and security risk",
    question: "Who or what will access the solution and its APIs or data, how will access be authenticated, and what security risk needs approval or acceptance?",
    icon: "shield",
  },
  {
    key: "ownershipTiming",
    label: "Owners and target date",
    question: "Who requested this, who are the accountable business, technical, data, and clinical leaders, what part of the organization is driving it, and what is the requested date?",
    icon: "user",
  },
  {
    key: "readiness",
    label: "Architecture and submission readiness",
    question: "What is the architectural impact and expected effort, is enterprise data or non-approved software involved, what are the ESG and DOTS statuses, and are the required diagrams ready?",
    icon: "paperclip",
  },
];

const teamQuestionTemplates = [
  {
    key: "aiGovernance",
    label: "AI oversight and monitoring",
    question: "Name each model, category, version, vendor or open-source source, and hosting platform. Describe the source of truth, decision influence, human oversight, accuracy, monitoring, and exception handling.",
    teams: ["AI Program Office", "Responsible AI", "Legal - Technology-AI"],
    icon: "spark",
  },
  {
    key: "dataPrivacy",
    label: "Privacy and permitted data use",
    question: "Who owns and authorizes the data, what is the permitted purpose, where does it flow, how long is it retained, and what agreement or BAA covers external sharing?",
    teams: ["Privacy - PIA", "Legal - Data Governance & Privacy", "Data Use Enablement"],
    icon: "shield",
  },
  {
    key: "securityControls",
    label: "Security and access controls",
    question: "Describe encryption, SSO/MFA, least privilege, just-in-time privileged access, accountable identities, secrets rotation, audit logging, environment gates, and security testing.",
    teams: ["Information Security Office", "Cloud Security", "IAM", "VSRM"],
    icon: "shield",
  },
  {
    key: "architectureEvidence",
    label: "Architecture and data-flow evidence",
    question: "Describe the production environment, changed process, enterprise-data platforms, ingestion or databases, APIs and MCP/A2A integrations, cloud services, external ingress, and available diagrams.",
    teams: ["Enterprise Architecture", "EDA ARB", "ESG", "Cloud Intake"],
    icon: "route",
  },
  {
    key: "launchRegulatory",
    label: "Launch and regulatory impact",
    question: "Describe delegated or regulated functions; clinical, UM, CM/DM, claims, member, provider, outreach, contract, commercialization, reimbursement, filing, or failure impacts.",
    teams: ["Catalyst-LPAC", "Compliance - Technology", "Clinical", "OCCO", "Legal"],
    icon: "team",
  },
  {
    key: "vendorOffshore",
    label: "Vendor and offshore controls",
    question: "Identify each vendor and work location, accessible data and systems, contracts or BAA status, subcontractors, access reviews, protections, monitoring, and incident obligations.",
    teams: ["Procurement", "Legal - Procurement", "VSRM", "EDOM", "OAGC"],
    icon: "route",
  },
];

const solutionReviewBase = [
  { name: "InfoSec-Office", sla: "30 calendar days", state: "Approved", role: "Approver" },
  { name: "Enterprise Architecture", sla: "21 calendar days", state: "Monitoring", role: "Informed" },
  { name: "InfoSec-VSRM", sla: "30 calendar days", state: "Pending", role: "Approver" },
];

const deepDiveBase = [
  { name: "RAI · Credo assessment", sla: "60 calendar days", state: "In review", role: "Approver" },
  { name: "Compliance-Tech", sla: "15 calendar days", state: "Approved", role: "Approver" },
  { name: "Privacy", sla: "20 business days", state: "Approved", role: "Approver", pairing: "Paired with Legal Data Governance" },
  { name: "Procurement · ESG Request process", sla: "45 calendar days", state: "Pending", role: "Approver" },
  { name: "Catalyst", sla: "30 calendar days", state: "Pending", role: "Approver" },
  { name: "OAGC · Offshore form", sla: "28 business days", state: "Pending", role: "Approver" },
];

const priorAuthAnswers = {
  approvalScope: "Product launch + AI use + security risk",
  requestName: "AI Prior Authorization Assistant",
  requestedAction: "Full production go-live",
  businessPurpose: "Decision support for nurses reviewing prior authorization requests. It summarizes evidence and recommends next steps; misuse could delay or incorrectly influence authorization decisions.",
  businessImpact: "Commercial and Medicare members and providers in New York, Indiana, and Georgia. Utilization Management owns the changed healthcare operation.",
  aiUse: "Yes — AI, ML, or LLM is involved",
  aiProfile: "Generative AI with an approved vendor model, version 4.2, using RAG on the Elevance AI platform. Recommendation and decision-support capability.",
  dataUse: "PHI, PI, claims, provider, and company-confidential data. Production data is not used to train or fine-tune the model.",
  delivery: "Vendor SaaS deployed in the Elevance cloud with controlled external ingress. No offshore access is planned.",
  securityExposure: "Nurses use Okta SSO and MFA. A named service identity calls a claims API. Prompt-injection residual risk is documented for acceptance.",
  ownershipTiming: "Requested by UM Product. Business: Demo Business Owner; Technical: Demo Technical Owner; Data: Claims Data Office; Clinical: Demo Clinical Owner. Go-live requested Aug 18, 2026.",
  readiness: "Broad architectural impact using Snowflake enterprise data. ESG approved, DOTS compliant, and solution and data-flow diagrams are attached.",
};

const priorAuthTeamAnswers = {
  aiGovernance: "Model 4.2 is vendor-hosted on the approved Elevance AI platform. RAG sources approved clinical policy. A licensed nurse reviews every recommendation and owns the final action. Accuracy and overrides are monitored monthly; exceptions route to the clinical product owner.",
  dataPrivacy: "Claims Data Office owns the data and approved the UM purpose. Data remains within approved cloud boundaries, follows the seven-year record policy, and is covered by the executed vendor BAA.",
  securityControls: "AES-256 and TLS 1.3, Okta MFA, least privilege, just-in-time administration, named service identities, vault-managed secrets, SIEM action logging, SAST, DAST, and penetration testing.",
  architectureEvidence: "Elevance cloud deployment behind an API gateway, with Snowflake read-only retrieval and a claims API integration. Solution, sequence, network, and data-flow diagrams are attached.",
  launchRegulatory: "Impacts UM nurses, commercial and Medicare members, and providers. No automated denial is allowed. Required member/provider notice and reimbursement impacts were reviewed by LPAC and Compliance.",
  vendorOffshore: "The approved vendor accesses only platform telemetry under a signed BAA and security addendum. No offshore access. Quarterly access reviews and 24-hour incident notification are required.",
};

function makeReviewRequest(config) {
  const answers = { ...priorAuthAnswers, ...config.answers, requestName: config.title };
  const teamAnswers = { ...priorAuthTeamAnswers, ...config.teamAnswers };
  const currentTeamName = config.currentTeam || "RAI";
  const startedAt = config.startedAt || new Date(config.submittedAt.getTime() - (2 * DAY));
  const assignedAt = config.assignedAt || new Date(config.submittedAt.getTime() + (4 * 60 * 60 * 1000));
  const normalizeRoute = (route, index) => {
    const informed = route.role === "Informed" || /enterprise architecture/i.test(route.name);
    const approved = route.state === "Approved";
    return {
      ...route,
      role: informed ? "Informed" : (route.role || "Approver"),
      state: informed && route.state === "Approved" ? "Monitoring" : route.state,
      engagedAt: route.engagedAt || assignedAt,
      dueAt: route.dueAt || (route.name.toLowerCase().includes(currentTeamName.toLowerCase())
        ? config.dueAt
        : new Date(assignedAt.getTime() + ((index + 5) * DAY))),
      decisionBy: route.decisionBy || (approved ? ["Demo Reviewer", "Demo Decision Owner", "Demo Rev"][index % 3] : null),
      decidedAt: route.decidedAt || (approved ? new Date(config.submittedAt.getTime() + ((index + 1) * 6 * 60 * 60 * 1000)) : null),
    };
  };
  const solutionRoutes = (config.solutionRoutes || solutionReviewBase).map(normalizeRoute);
  const deepDiveRoutes = (config.deepDiveRoutes || deepDiveBase).map((route, index) => normalizeRoute(route, index + solutionRoutes.length));
  const allRoutes = [...solutionRoutes, ...deepDiveRoutes];
  const currentRoute = allRoutes.find((route) => {
    const routeName = route.name.toLowerCase();
    const currentTeam = currentTeamName.toLowerCase();
    return routeName.includes(currentTeam)
      || currentTeam.includes(routeName)
      || (currentTeam === "rai" && /responsible ai|rai/.test(routeName))
      || (currentTeam.includes("occo") && routeName.includes("occo"));
  });
  const currentTeamRole = config.currentTeamRole || currentRoute?.role || "Approver";
  if (config.completed && currentRoute) {
    currentRoute.state = config.decisionValue || "Approved";
    currentRoute.decisionBy = config.decisionBy || "Demo Decision Owner";
    currentRoute.decidedAt = config.decisionAt || relativeDate(-6);
  }
  return {
    id: config.id,
    title: config.title,
    answers,
    type: config.type || "AI Production",
    risk: config.risk || "Moderate",
    status: config.status || "In review",
    currentTeam: currentTeamName,
    currentTeamRole,
    owner: config.owner || "Demo Sub",
    mine: config.mine !== false,
    teamQueue: config.teamQueue !== false,
    completed: Boolean(config.completed),
    decisionBy: config.decisionBy || (config.completed ? "Demo Decision Owner" : null),
    decisionAt: config.decisionAt || (config.completed ? relativeDate(-6) : null),
    decisionValue: config.decisionValue || (config.completed ? "Approved" : null),
    decisionRationale: config.decisionRationale || (config.completed ? "Required controls are documented and the residual risk is acceptable for this team." : null),
    finalDecision: config.finalDecision || null,
    submittedAt: config.submittedAt,
    dueAt: config.dueAt,
    startedAt,
    assignedAt,
    clarificationAt: config.clarificationAt || null,
    clarificationResolvedAt: config.clarificationResolvedAt || null,
    clarificationQuestion: config.clarificationQuestion || null,
    clarificationResponse: config.clarificationResponse || null,
    currentTeamSla: config.currentTeamSla || "60 calendar days",
    qualification: config.qualification || [
      { label: "Full production go-live with business and market scope", detail: "Production · Commercial and Medicare markets", met: true },
      { label: "AI, ML, or LLM involved", detail: "Generative AI · recommendation support", met: true },
      { label: "Protected or sensitive data involved", detail: "PHI, PI, claims, and provider data", met: true },
    ],
    intake: generalQuestionTemplates.map((question, index) => ({
      ...question,
      answer: answers[question.key],
      reviewed: index < (config.intakeReviewed ?? 12),
      provenance: index < 2 ? "Entered in chat" : index === 4 ? "Auto-filled · edited" : "Auto-filled from document",
    })),
    teamQuestions: teamQuestionTemplates.map((question, index) => ({
      ...question,
      answer: teamAnswers[question.key],
      reviewed: index < (config.teamReviewed ?? 5),
      autoPopulated: index === 1 || index === 3,
      provenance: index === 1 || index === 3 ? "Reused from general intake" : index === 4 ? "Entered in chat · edited" : "Entered in chat",
    })),
    evidence: config.evidence || [
      { name: "Solution architecture.pptx", detail: "Architecture · 2.8 MB", status: "Reviewed", required: true },
      { name: "End-to-end data flow.pptx", detail: "Data flow · 1.9 MB", status: "Reviewed", required: true },
      { name: "AI monitoring plan.pdf", detail: "Model controls · 860 KB", status: "Reviewed", required: true },
      { name: "Vendor BAA and security addendum.pdf", detail: "Third party · 1.2 MB", status: "Needs review", required: true },
    ],
    routes: {
      solution: solutionRoutes,
      deepDive: deepDiveRoutes,
    },
    chat: [],
    notes: config.notes || [
      {
        author: signedInUser().name,
        context: "Human oversight",
        text: "Confirm the nurse can override every recommendation before an authorization decision.",
        createdAt: relativeDate(0, -2),
      },
    ],
    activity: config.activity || [],
  };
}

const defaultRequests = [
  makeReviewRequest({
    id: "GOV-2026-0142",
    title: "AI Prior Authorization Assistant",
    risk: "High",
    currentTeam: "RAI",
    currentTeamSla: "60 calendar days",
    submittedAt: relativeDate(-4, -2),
    dueAt: relativeDate(2),
    teamReviewed: 5,
  }),
  makeReviewRequest({
    id: "GOV-2026-0139",
    title: "Claims Denial Prediction Pilot",
    type: "AI pilot",
    risk: "High",
    currentTeam: "Privacy - PIA",
    currentTeamSla: "5 business days",
    submittedAt: relativeDate(-7),
    dueAt: relativeDate(0, 5),
    intakeReviewed: 10,
    teamReviewed: 3,
    answers: {
      approvalScope: "AI use + security risk",
      requestedAction: "Pilot or proof of concept",
      businessPurpose: "Internal pilot predicting claims likely to require additional review. No production action or automatic denial.",
      businessImpact: "Claims Operations associates in Indiana; no member-facing output during the pilot.",
      delivery: "Internal Elevance cloud; no vendor, external ingress, or offshore access.",
    },
    qualification: [
      { label: "Full production go-live with business and market scope", detail: "Not met · pilot only", met: false },
      { label: "AI, ML, or LLM involved", detail: "Predictive machine-learning model", met: true },
      { label: "Protected or sensitive data involved", detail: "Claims and member data", met: true },
    ],
    solutionRoutes: [
      { name: "AI Program Office", sla: "7 business days", state: "Approved" },
      { name: "EDA Architecture Review Board", sla: "10 calendar days", state: "Approved" },
      { name: "InfoSec - IAM", sla: "30 calendar days", state: "Pending" },
    ],
    deepDiveRoutes: [
      { name: "Responsible AI", sla: "60 calendar days", state: "Approved" },
      { name: "Privacy - PIA", sla: "5 business days", state: "In review" },
      { name: "Legal - Data Governance & Privacy", sla: "15 calendar days", state: "Pending" },
      { name: "Data Use Enablement", sla: "10 business days", state: "Pending" },
    ],
  }),
  makeReviewRequest({
    id: "GOV-2026-0136",
    title: "Provider Directory Copilot",
    risk: "Moderate",
    currentTeam: "Enterprise Architecture",
    currentTeamSla: "SLA not specified",
    submittedAt: relativeDate(-9),
    dueAt: relativeDate(4),
    owner: "TM",
    mine: false,
    teamReviewed: 2,
    answers: {
      businessPurpose: "Copilot for provider directory operations that suggests updates for human verification.",
      businessImpact: "Provider Operations associates and participating providers in commercial markets.",
      dataUse: "Provider and company-confidential data; no PHI and no production training.",
      delivery: "Elevance-hosted private cloud with internal APIs; no offshore access.",
    },
  }),
  makeReviewRequest({
    id: "GOV-2026-0133",
    title: "Member Outreach Model",
    risk: "Moderate",
    currentTeam: "Outbound Comm Compliance (OCCO)",
    currentTeamSla: "14 business days",
    submittedAt: relativeDate(-12),
    dueAt: relativeDate(-1),
    teamReviewed: 4,
    answers: {
      businessPurpose: "Selects members for preventive-care phone and SMS outreach using an approved script.",
      businessImpact: "Medicare members in eight states; outreach could affect consent, opt-out, and member experience.",
      dataUse: "Member contact, eligibility, and healthcare-gap data. No model training.",
      delivery: "Approved outreach vendor with onshore access to minimum-necessary campaign files.",
    },
    teamAnswers: {
      launchRegulatory: "Live calls and SMS to Medicare members in eight states, weekly for six weeks. Caller ID, recording disclosure, CPSUI/DNC scrubbing, revocation of consent, text opt-out, vendor TCPA terms, annual training, Privacy review, and scripts are documented.",
    },
    solutionRoutes: [
      { name: "AI Program Office", sla: "7 business days", state: "Approved" },
      { name: "InfoSec - VSRM", sla: "30 calendar days", state: "Approved" },
    ],
    deepDiveRoutes: [
      { name: "Outbound Comm Compliance (OCCO)", sla: "14 business days", state: "In review" },
      { name: "Privacy - PIA", sla: "5 business days", state: "Approved" },
      { name: "Catalyst-LPAC", sla: "30 calendar days", state: "Pending" },
      { name: "Procurement & Legal - Procurement", sla: "TBD", state: "Approved" },
    ],
  }),
  makeReviewRequest({
    id: "GOV-2026-0130",
    title: "Clinical Document Classifier",
    risk: "Low",
    status: "Team decision recorded",
    currentTeam: "RAI",
    submittedAt: relativeDate(-22),
    dueAt: relativeDate(-6),
    completed: true,
    intakeReviewed: 12,
    teamReviewed: 6,
    notes: [],
  }),
];

function normalizeReviewItem(item, index, fallback = {}) {
  const source = Core.object(item);
  return {
    key: Core.id(source.key, Core.id(fallback.key, `review-item-${index + 1}`)),
    label: Core.text(source.label, Core.text(fallback.label, `Review item ${index + 1}`)),
    question: Core.text(source.question, Core.text(fallback.question, "Question not provided")),
    answer: Core.text(source.answer, Core.text(fallback.answer, "No answer provided")),
    icon: Core.id(source.icon, Core.id(fallback.icon, "note")),
    reviewed: Core.boolean(source.reviewed, Core.boolean(fallback.reviewed)),
    provenance: Core.text(source.provenance, Core.text(fallback.provenance, "Entered in intake")),
    autoPopulated: Core.boolean(source.autoPopulated, Core.boolean(fallback.autoPopulated)),
    teams: (Array.isArray(source.teams) ? source.teams : Core.array(fallback.teams)).map((team) => Core.text(team)).filter(Boolean),
  };
}

function normalizeRoute(route, index, fallback = {}, assignedAt, dueAt) {
  const source = Core.object(route);
  const role = Core.text(source.role, Core.text(fallback.role, "Approver"));
  return {
    name: Core.text(source.name, Core.text(fallback.name, `Governance team ${index + 1}`)),
    sla: Core.text(source.sla, Core.text(fallback.sla, "SLA not specified")),
    state: Core.text(source.state, Core.text(fallback.state, "Pending")),
    role: /informed/i.test(role) ? "Informed" : "Approver",
    pairing: Core.text(source.pairing, Core.text(fallback.pairing)),
    engagedAt: Core.date(source.engagedAt, fallback.engagedAt || assignedAt),
    dueAt: Core.date(source.dueAt, fallback.dueAt || dueAt),
    decisionBy: Core.text(source.decisionBy, Core.text(fallback.decisionBy)) || null,
    decidedAt: source.decidedAt || fallback.decidedAt ? Core.date(source.decidedAt, fallback.decidedAt || assignedAt) : null,
  };
}

function normalizeReviewerRequest(value, index) {
  const fallback = defaultRequests[index] || defaultRequests[0];
  const source = Core.object(value);
  const submittedAt = Core.date(source.submittedAt, fallback?.submittedAt || relativeDate(-1));
  const dueAt = Core.date(source.dueAt, fallback?.dueAt || relativeDate(7));
  const startedAt = Core.date(source.startedAt, fallback?.startedAt || new Date(submittedAt.getTime() - DAY));
  const assignedAt = Core.date(source.assignedAt, fallback?.assignedAt || submittedAt);
  const base = source.intake && source.routes
    ? { ...fallback, ...source }
    : makeReviewRequest({
        ...fallback,
        ...source,
        id: Core.text(source.id, fallback?.id || `GOV-${new Date().getFullYear()}-${String(index + 1).padStart(4, "0")}`),
        title: Core.text(source.title, fallback?.title || `Governance request ${index + 1}`),
        submittedAt,
        dueAt,
        startedAt,
        assignedAt,
      });
  const routeSource = Core.object(base.routes);
  const fallbackRoutes = Core.object(fallback?.routes);
  const solutionSource = Array.isArray(routeSource.solution) ? routeSource.solution : Core.array(fallbackRoutes.solution);
  const deepDiveSource = Array.isArray(routeSource.deepDive) ? routeSource.deepDive : Core.array(fallbackRoutes.deepDive);
  const intakeSource = Array.isArray(base.intake) ? base.intake : Core.array(fallback?.intake);
  const teamSource = Array.isArray(base.teamQuestions) ? base.teamQuestions : Core.array(fallback?.teamQuestions);
  const evidenceSource = Array.isArray(base.evidence) ? base.evidence : Core.array(fallback?.evidence);
  const chatSource = Array.isArray(base.chat) ? base.chat : [];
  const notesSource = Array.isArray(base.notes) ? base.notes : [];
  const activitySource = Array.isArray(base.activity) ? base.activity : [];
  const qualificationSource = Array.isArray(base.qualification) ? base.qualification : Core.array(fallback?.qualification);
  const completed = Core.boolean(base.completed);
  const finalDecisionSource = Core.object(base.finalDecision, null);
  return {
    ...base,
    id: Core.text(base.id, `GOV-${new Date().getFullYear()}-${String(index + 1).padStart(4, "0")}`),
    title: Core.text(base.title, `Governance request ${index + 1}`),
    type: Core.text(base.type, "Governance request"),
    risk: Core.text(base.risk, "Moderate"),
    status: Core.text(base.status, completed ? "Team decision recorded" : "In review"),
    currentTeam: Core.text(base.currentTeam, "Governance review"),
    currentTeamRole: /informed/i.test(Core.text(base.currentTeamRole)) ? "Informed" : "Approver",
    currentTeamSla: Core.text(base.currentTeamSla, "SLA not specified"),
    owner: Core.text(base.owner, "Unassigned"),
    mine: Core.boolean(base.mine, true),
    teamQueue: Core.boolean(base.teamQueue, true),
    completed,
    decisionBy: Core.text(base.decisionBy) || null,
    decisionAt: base.decisionAt ? Core.date(base.decisionAt, dueAt) : null,
    decisionValue: Core.text(base.decisionValue, completed ? "Approved" : "") || null,
    decisionRationale: Core.text(base.decisionRationale) || null,
    finalDecision: finalDecisionSource ? { ...finalDecisionSource, createdAt: Core.date(finalDecisionSource.createdAt, dueAt) } : null,
    submittedAt,
    dueAt,
    startedAt,
    assignedAt,
    clarificationAt: base.clarificationAt ? Core.date(base.clarificationAt, submittedAt) : null,
    clarificationResolvedAt: base.clarificationResolvedAt ? Core.date(base.clarificationResolvedAt, submittedAt) : null,
    clarificationQuestion: Core.text(base.clarificationQuestion) || null,
    clarificationResponse: Core.text(base.clarificationResponse) || null,
    answers: Object.entries(Core.object(base.answers)).reduce((answers, [key, answer]) => ({ ...answers, [key]: Core.text(answer) }), {}),
    qualification: qualificationSource.map((criterion, criterionIndex) => ({
      label: Core.text(criterion.label, `Qualification criterion ${criterionIndex + 1}`),
      detail: Core.text(criterion.detail, "No detail provided"),
      met: Core.boolean(criterion.met),
    })),
    intake: intakeSource.map((item, itemIndex) => normalizeReviewItem(item, itemIndex, fallback?.intake?.[itemIndex])),
    teamQuestions: teamSource.map((item, itemIndex) => normalizeReviewItem(item, itemIndex, fallback?.teamQuestions?.[itemIndex])),
    evidence: evidenceSource.map((file, fileIndex) => ({
      name: Core.text(file.name, `Evidence ${fileIndex + 1}`),
      detail: Core.text(file.detail, "Supporting evidence"),
      status: Core.text(file.status, "Needs review"),
      required: Core.boolean(file.required, true),
    })),
    routes: {
      solution: solutionSource.map((route, routeIndex) => normalizeRoute(route, routeIndex, fallbackRoutes.solution?.[routeIndex], assignedAt, dueAt)),
      deepDive: deepDiveSource.map((route, routeIndex) => normalizeRoute(route, routeIndex + solutionSource.length, fallbackRoutes.deepDive?.[routeIndex], assignedAt, dueAt)),
    },
    chat: chatSource.map((message) => ({
      role: ["assistant", "user", "system", "submitter"].includes(message.role) ? message.role : "system",
      text: Core.text(message.text),
      html: Core.sanitizeHtml(message.html),
      action: message.action ? {
        type: Core.id(message.action.type, "action"),
        label: Core.text(message.action.label, "Continue"),
        value: Core.text(message.action.value),
      } : null,
      createdAt: Core.date(message.createdAt, submittedAt),
    })),
    notes: notesSource.map((note) => ({
      author: Core.text(note.author, "Reviewer"),
      context: Core.text(note.context, "Overall request"),
      text: Core.text(note.text),
      createdAt: Core.date(note.createdAt, submittedAt),
    })),
    activity: activitySource.map((event) => ({
      title: Core.text(event.title, "Request activity"),
      copy: Core.text(event.copy, "No detail recorded"),
      actor: Core.text(event.actor, "GovHub"),
      createdAt: Core.date(event.createdAt, submittedAt),
      icon: Core.id(event.icon, "note"),
    })),
  };
}

const requests = Core.collection("reviewer.requests", defaultRequests, normalizeReviewerRequest);

requests.forEach((request) => {
  if (request.activity.length) return;
  request.activity = [
    {
      title: request.completed ? "Team decision recorded" : "Review opened",
      copy: request.completed ? `${request.currentTeam} recorded ${request.decisionValue.toLowerCase()} with rationale; the remaining approver teams continue in parallel.` : `${request.owner} opened the routed ${request.currentTeamRole.toLowerCase()} view.`,
      actor: request.completed ? `${request.decisionBy} · ${request.currentTeam}` : request.owner,
      createdAt: request.completed ? request.decisionAt : relativeDate(0, -1),
      icon: request.completed ? "check" : "user",
    },
    {
      title: `${request.currentTeam} review assigned`,
      copy: `${request.currentTeamRole} role assigned. Team SLA started: ${request.currentTeamSla}.`,
      actor: "GovHub routing",
      createdAt: request.assignedAt,
      icon: "route",
    },
    {
      title: "Request submitted",
      copy: "Questionnaire, derived routing answers, and supporting evidence were locked for review.",
      actor: "Request owner",
      createdAt: request.submittedAt,
      icon: "paperclip",
    },
    {
      title: "Intake started",
      copy: "The submitter began the governance permission request.",
      actor: "Request owner",
      createdAt: request.startedAt,
      icon: "note",
    },
  ];
  if (!request.completed && request.currentTeamRole === "Approver" && daysRemaining(request) <= 2) {
    request.activity.unshift({
      title: daysRemaining(request) < 0 ? "SLA overdue reminder issued" : "SLA approaching reminder issued",
      copy: `${request.currentTeam} reviewers were notified. The team clock is measured from engagement to decision.`,
      actor: "GovHub notifications",
      createdAt: relativeDate(0, -3),
      icon: "clock",
    });
  }
});

const state = {
  workspaceView: "queue",
  navCollapsed: true,
  activeRequestId: requests[0]?.id || null,
  queueView: "assigned",
  activeTab: "overview",
  filters: new Map(),
  search: "",
  notesOpen: false,
  workbenchMode: "chat",
  noteContext: { type: "request", key: null, label: "Overall request" },
  pendingDecision: null,
};

const elements = {
  agentDashboard: document.querySelector("#agent-dashboard"),
  reviewerNavToggle: document.querySelector("#review-nav-toggle"),
  dashboardPriorityList: document.querySelector("#dashboard-priority-list"),
  dashboardTeamHealth: document.querySelector("#dashboard-team-health"),
  dashboardActivityList: document.querySelector("#dashboard-activity-list"),
  dashboardAgentMessages: document.querySelector("#dashboard-agent-messages"),
  dashboardAgentForm: document.querySelector("#dashboard-agent-form"),
  dashboardAgentInput: document.querySelector("#dashboard-agent-input"),
  queueList: document.querySelector("#queue-list"),
  queueEmpty: document.querySelector("#queue-empty"),
  queueTitle: document.querySelector("#queue-title"),
  queueSearch: document.querySelector("#queue-search"),
  filterButton: document.querySelector("#filter-button"),
  filterMenu: document.querySelector("#filter-menu"),
  filterCount: document.querySelector("#filter-count"),
  visibleRequestCount: document.querySelector("#visible-request-count"),
  workloadCount: document.querySelector("#workload-count"),
  navAssignedCount: document.querySelector("#nav-assigned-count"),
  requestTitle: document.querySelector("#request-title"),
  requestId: document.querySelector("#request-id"),
  requestType: document.querySelector("#request-type"),
  requestStatus: document.querySelector("#request-status"),
  requestCurrentTeam: document.querySelector("#request-current-team"),
  requestTeamRole: document.querySelector("#request-team-role"),
  requestSla: document.querySelector("#request-sla"),
  requestDue: document.querySelector("#request-due"),
  slaCard: document.querySelector("#sla-card"),
  overviewPanel: document.querySelector("#overview-panel"),
  intakePanel: document.querySelector("#intake-panel"),
  teamPanel: document.querySelector("#team-panel"),
  evidencePanel: document.querySelector("#evidence-panel"),
  activityPanel: document.querySelector("#activity-panel"),
  notes: document.querySelector("#review-notes"),
  chatToggle: document.querySelector("#chat-toggle"),
  notesToggle: document.querySelector("#notes-toggle"),
  notesClose: document.querySelector("#notes-close"),
  workbenchTitle: document.querySelector("#workbench-title"),
  chatContextTeam: document.querySelector("#chat-context-team"),
  chatContextRequest: document.querySelector("#chat-context-request"),
  chatMessages: document.querySelector("#review-chat-messages"),
  chatSuggestions: document.querySelector("#review-chat-suggestions"),
  chatForm: document.querySelector("#review-chat-form"),
  chatInput: document.querySelector("#review-chat-input"),
  noteContext: document.querySelector("#note-context"),
  noteInput: document.querySelector("#note-input"),
  noteCount: document.querySelector("#note-count"),
  notesList: document.querySelector("#notes-list"),
  notesTotal: document.querySelector("#notes-total"),
  reviewedCount: document.querySelector("#reviewed-count"),
  reviewableCount: document.querySelector("#reviewable-count"),
  progressFill: document.querySelector("#review-progress-fill"),
  decisionBar: document.querySelector("#decision-bar"),
  decisionActions: document.querySelector("#decision-actions"),
  decisionLock: document.querySelector("#decision-lock"),
  dialog: document.querySelector("#decision-dialog"),
  decisionForm: document.querySelector("#decision-form"),
  dialogIcon: document.querySelector("#dialog-icon"),
  dialogEyebrow: document.querySelector("#dialog-eyebrow"),
  dialogTitle: document.querySelector("#dialog-title"),
  dialogCopy: document.querySelector("#dialog-copy"),
  reasonTitle: document.querySelector("#decision-reason-title"),
  reason: document.querySelector("#decision-reason"),
  dialogSummary: document.querySelector("#dialog-summary"),
  confirmDecision: document.querySelector("#confirm-decision"),
  toast: document.querySelector("#review-toast"),
};

function activeRequest() {
  return requests.find((request) => request.id === state.activeRequestId) || requests[0] || null;
}

function persistReviewer(action, request = activeRequest()) {
  Core.save("reviewer.requests", requests);
  Core.emit("reviewer-action", { action, requestId: request?.id || null });
}

function escapeHtml(value) {
  return Core.escapeHtml(value);
}

function icon(name) {
  return `<svg aria-hidden="true"><use href="#icon-${escapeHtml(name)}" /></svg>`;
}

function sameCalendarDay(first, second) {
  if (!(first instanceof Date) || Number.isNaN(first.getTime()) || !(second instanceof Date) || Number.isNaN(second.getTime())) return false;
  return first.getFullYear() === second.getFullYear()
    && first.getMonth() === second.getMonth()
    && first.getDate() === second.getDate();
}

function formatRecordedTimestamp(value, reference = new Date()) {
  const date = Core.date(value, reference);
  if (sameCalendarDay(date, reference)) {
    return new Intl.DateTimeFormat("en-CA", { hour: "numeric", minute: "2-digit" }).format(date);
  }
  const options = { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" };
  if (date.getFullYear() !== reference.getFullYear()) options.year = "numeric";
  return new Intl.DateTimeFormat("en-CA", options).format(date);
}

function timeMarkup(value) {
  const date = Core.date(value);
  return `<time datetime="${date.toISOString()}" title="${escapeHtml(date.toLocaleString())}">${escapeHtml(formatRecordedTimestamp(date))}</time>`;
}

function daysRemaining(request) {
  return Math.ceil((Core.date(request?.dueAt, now).getTime() - now.getTime()) / DAY);
}

function dueLabel(request) {
  const remaining = daysRemaining(request);
  if (request.completed) return "Completed";
  if (remaining < 0) return `${Math.abs(remaining)}d overdue`;
  if (remaining === 0) return "Due today";
  return `${remaining} day${remaining === 1 ? "" : "s"} left`;
}

function timingKey(request) {
  const remaining = daysRemaining(request);
  if (remaining < 0) return "Overdue";
  if (remaining <= 2) return "Due soon";
  return "On track";
}

function riskClass(risk) {
  return Core.text(risk, "moderate").toLowerCase();
}

function statusClass(status) {
  if (/clarification/i.test(status)) return "clarification";
  if (/approved|decision recorded/i.test(status)) return "approved";
  if (/reject/i.test(status)) return "rejected";
  return "";
}

function routeStateClass(routeState) {
  if (/approved/i.test(routeState)) return "approved";
  if (/reject/i.test(routeState)) return "rejected";
  if (/clarification/i.test(routeState)) return "clarification";
  if (/monitor|informed/i.test(routeState)) return "informed";
  if (/review/i.test(routeState)) return "current";
  return "";
}

function allRoutes(request) {
  const routes = Core.object(request?.routes);
  return [...Core.array(routes.solution), ...Core.array(routes.deepDive)];
}

function routeStats(request) {
  const routes = allRoutes(request);
  const approvers = routes.filter((route) => route.role === "Approver");
  const decided = approvers.filter((route) => /approved|rejected/i.test(route.state));
  return {
    total: routes.length,
    approvers: approvers.length,
    informed: routes.length - approvers.length,
    decided: decided.length,
    open: approvers.length - decided.length,
  };
}

function formatShortDate(value) {
  return new Intl.DateTimeFormat("en-CA", { month: "short", day: "numeric" }).format(Core.date(value));
}

function routeDueLabel(route) {
  if (!route.dueAt) return "Due date pending";
  return `Due ${formatShortDate(route.dueAt)}`;
}

function queueScope(request) {
  if (state.queueView === "completed") return request.completed;
  if (state.queueView === "mine") return !request.completed && request.mine;
  if (state.queueView === "team") return !request.completed && request.teamQueue;
  return !request.completed;
}

function matchesFilters(request) {
  const query = state.search.trim().toLowerCase();
  const matchesQuery = !query || `${request.id} ${request.title} ${request.currentTeam}`.toLowerCase().includes(query);
  if (!matchesQuery) return false;
  const filters = [...state.filters.entries()];
  return filters.every(([group, value]) => {
    if (group === "risk") return request.risk === value;
    if (group === "timing") return value === "Attention" ? timingKey(request) !== "On track" : timingKey(request) === value;
    if (group === "status") return value === "Clarification" ? /clarification/i.test(request.status) : request.status === value;
    return true;
  });
}

function filteredRequests() {
  return requests.filter((request) => queueScope(request) && matchesFilters(request));
}

function requestPriorityScore(request) {
  const riskWeight = { High: 34, Moderate: 18, Low: 8 }[request.risk] || 0;
  const remaining = daysRemaining(request);
  const timingWeight = remaining < 0 ? 70 : remaining === 0 ? 58 : remaining <= 2 ? 44 : 8;
  const clarificationWeight = /clarification/i.test(request.status) ? 24 : 0;
  const evidenceWeight = request.evidence.filter((item) => item.status !== "Reviewed").length * 5;
  const progress = reviewProgress(request);
  return riskWeight + timingWeight + clarificationWeight + evidenceWeight + Math.max(0, progress.total - progress.reviewed);
}

function priorityReason(request) {
  const remaining = daysRemaining(request);
  const evidenceOpen = request.evidence.filter((item) => item.status !== "Reviewed").length;
  if (remaining < 0) return `${Math.abs(remaining)} day${Math.abs(remaining) === 1 ? "" : "s"} overdue · escalation recommended`;
  if (/clarification/i.test(request.status)) return "Waiting on submitter clarification · follow-up is ready";
  if (remaining === 0) return "Due today · decision or clarification needed";
  if (remaining <= 2) return `${remaining} day${remaining === 1 ? "" : "s"} left · SLA nudge active`;
  if (evidenceOpen) return `${evidenceOpen} evidence item${evidenceOpen === 1 ? "" : "s"} still need review`;
  return "On track · no immediate intervention needed";
}

function portfolioSnapshot() {
  const active = requests.filter((request) => !request.completed);
  const completed = requests.filter((request) => request.completed);
  const attention = active.filter((request) => daysRemaining(request) <= 2);
  const clarifications = active.filter((request) => /clarification/i.test(request.status));
  const teamMap = new Map();
  active.forEach((request) => {
    allRoutes(request).forEach((route) => {
      const key = route.name.replace(/ ·.*/, "");
      const current = teamMap.get(key) || { name: key, open: 0, atRisk: 0, inReview: 0, decided: 0 };
      if (/approved|rejected/i.test(route.state)) current.decided += 1;
      else if (route.role === "Approver") {
        current.open += 1;
        if (route.dueAt && Math.ceil((route.dueAt.getTime() - now.getTime()) / DAY) <= 2) current.atRisk += 1;
        if (/review|clarification/i.test(route.state)) current.inReview += 1;
      }
      teamMap.set(key, current);
    });
  });
  const teamHealth = [...teamMap.values()].sort((a, b) => (b.atRisk * 10 + b.open) - (a.atRisk * 10 + a.open));
  const readiness = active.reduce((summary, request) => {
    const stats = routeStats(request);
    summary.decided += stats.decided;
    summary.approvers += stats.approvers;
    return summary;
  }, { decided: 0, approvers: 0 });
  return { active, completed, attention, clarifications, teamHealth, readiness };
}

function renderDashboard() {
  const snapshot = portfolioSnapshot();
  const ranked = [...snapshot.active].sort((a, b) => requestPriorityScore(b) - requestPriorityScore(a));
  const overdue = snapshot.active.filter((request) => daysRemaining(request) < 0);
  const signal = Math.max(58, 100 - (overdue.length * 13) - (snapshot.attention.length * 5) - (snapshot.clarifications.length * 4));
  document.querySelector("#dashboard-active-count").textContent = snapshot.active.length;
  document.querySelector("#dashboard-sla-count").textContent = snapshot.attention.length;
  document.querySelector("#dashboard-clarification-count").textContent = snapshot.clarifications.length;
  document.querySelector("#dashboard-completed-count").textContent = snapshot.completed.length;
  document.querySelector("#dashboard-signal-score").textContent = signal;
  document.querySelector(".agent-brief-signal div i").style.width = `${signal}%`;
  document.querySelector(".agent-brief-copy h2").textContent = snapshot.attention.length
    ? `Good morning, ${signedInUser().name}. ${snapshot.attention.length} item${snapshot.attention.length === 1 ? " needs" : "s need"} attention.`
    : `Good morning, ${signedInUser().name}. Your governance portfolio is on track.`;
  document.querySelector("#dashboard-agent-brief").textContent = overdue.length
    ? `${overdue.length} request${overdue.length === 1 ? " is" : "s are"} overdue. I ranked the queue using SLA position, risk, evidence gaps and clarification state.`
    : "I ranked today’s work using SLA position, risk, evidence gaps and clarification state.";

  elements.dashboardPriorityList.innerHTML = ranked.slice(0, 4).map((request, index) => {
    const remaining = daysRemaining(request);
    const urgency = remaining < 0 ? "critical" : remaining <= 2 ? "attention" : "stable";
    return `
      <button class="priority-item" type="button" data-dashboard-request="${escapeHtml(request.id)}">
        <span class="priority-rank">${String(index + 1).padStart(2, "0")}</span>
        <span class="priority-copy">
          <span class="priority-topline"><strong>${escapeHtml(request.title)}</strong><small>${escapeHtml(request.id)}</small></span>
          <span class="priority-meta">${escapeHtml(request.currentTeam)} · ${escapeHtml(request.currentTeamRole)} · ${escapeHtml(request.risk)} risk</span>
          <span class="priority-reason ${urgency}">${escapeHtml(priorityReason(request))}</span>
        </span>
        <span class="priority-due ${urgency}"><small>Team clock</small><strong>${escapeHtml(dueLabel(request))}</strong></span>
        <svg><use href="#icon-chevron" /></svg>
      </button>`;
  }).join("") || '<p class="dashboard-empty-state">No active requests need review.</p>';

  const maxTeamLoad = Math.max(1, ...snapshot.teamHealth.map((team) => team.open + team.atRisk));
  elements.dashboardTeamHealth.innerHTML = snapshot.teamHealth.slice(0, 6).map((team) => {
    const load = Math.round(((team.open + team.atRisk) / maxTeamLoad) * 100);
    return `
      <button class="team-health-row" type="button" data-agent-prompt="Show ${escapeHtml(team.name)} workload">
        <span><strong>${escapeHtml(team.name)}</strong><small>${team.open} open · ${team.atRisk} at risk</small></span>
        <span class="team-load-track"><i class="${team.atRisk ? "at-risk" : ""}" style="width:${load}%"></i></span>
        <em>${team.inReview ? `${team.inReview} reviewing` : team.decided ? `${team.decided} decided` : "Queued"}</em>
      </button>`;
  }).join("") || '<p class="dashboard-empty-state">Team workload will appear when requests are routed.</p>';

  const readinessPercent = snapshot.readiness.approvers
    ? Math.round((snapshot.readiness.decided / snapshot.readiness.approvers) * 100)
    : 0;
  document.querySelector("#dashboard-readiness-percent").textContent = `${readinessPercent}%`;
  document.querySelector(".readiness-ring").style.setProperty("--readiness", `${readinessPercent * 3.6}deg`);
  document.querySelector("#dashboard-readiness-legend").innerHTML = `
    <span><i class="decided"></i><small>Decided</small><strong>${snapshot.readiness.decided}</strong></span>
    <span><i class="open"></i><small>Open approvers</small><strong>${Math.max(0, snapshot.readiness.approvers - snapshot.readiness.decided)}</strong></span>
    <span><i class="informed"></i><small>Informed routes</small><strong>${snapshot.active.reduce((sum, request) => sum + routeStats(request).informed, 0)}</strong></span>`;

  const activity = requests.flatMap((request) => request.activity.map((event) => ({ ...event, request })))
    .sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime())
    .slice(0, 5);
  elements.dashboardActivityList.innerHTML = activity.map((event) => `
    <button class="dashboard-activity-item" type="button" data-dashboard-request="${escapeHtml(event.request.id)}">
      <span>${icon(event.icon)}</span>
      <span><strong>${escapeHtml(event.title)}</strong><small>${escapeHtml(event.request.title)} · ${escapeHtml(event.actor)}</small></span>
      ${timeMarkup(event.createdAt)}
    </button>`).join("") || '<p class="dashboard-empty-state">No governance activity has been recorded.</p>';

  document.querySelector("#flow-intake-count").textContent = requests.filter((request) => /draft|intake/i.test(request.status)).length;
  document.querySelector("#flow-review-count").textContent = snapshot.active.filter((request) => !/clarification/i.test(request.status)).length;
  document.querySelector("#flow-clarification-count").textContent = snapshot.clarifications.length;
  document.querySelector("#flow-decision-count").textContent = snapshot.completed.length;
}

function syncQueueFilterControls() {
  elements.filterMenu.querySelectorAll("[data-filter-group]").forEach((item) => {
    item.classList.toggle("active", state.filters.get(item.dataset.filterGroup) === item.dataset.filterValue);
  });
  elements.filterCount.textContent = state.filters.size;
  elements.filterCount.hidden = state.filters.size === 0;
}

function setWorkspaceView(view) {
  state.workspaceView = view;
  document.body.classList.toggle("dashboard-mode", view === "dashboard");
  document.querySelectorAll("[data-workspace-view]").forEach((button) => {
    const active = view === "dashboard"
      ? button.dataset.workspaceView === "dashboard"
      : button.dataset.workspaceView === "queue" && button.dataset.queueView === state.queueView;
    button.classList.toggle("active", active);
  });
  document.body.classList.remove("mobile-nav-open");
  if (view === "dashboard") renderDashboard();
  else renderQueue();
}

function openDashboardQueue({ view = "assigned", timing = null, status = null } = {}) {
  state.queueView = view;
  state.search = "";
  state.filters.clear();
  if (timing) state.filters.set("timing", timing);
  if (status) state.filters.set("status", status);
  elements.queueSearch.value = "";
  syncQueueFilterControls();
  setWorkspaceView("queue");
}

function dashboardAgentResponse(prompt) {
  const normalized = prompt.toLowerCase();
  const snapshot = portfolioSnapshot();
  const ranked = [...snapshot.active].sort((a, b) => requestPriorityScore(b) - requestPriorityScore(a));
  const attention = ranked.filter((request) => daysRemaining(request) <= 2);
  if (/prioriti|today|brief/.test(normalized)) {
    const top = ranked.slice(0, 3);
    return `<p><strong>Here’s the order I recommend:</strong></p><ol>${top.map((request) => `<li><strong>${escapeHtml(request.title)}</strong> — ${escapeHtml(priorityReason(request))}</li>`).join("")}</ol>${top[0] ? `<button type="button" data-dashboard-request="${escapeHtml(top[0].id)}">Open highest-priority request</button>` : ""}`;
  }
  if (/sla|overdue|late|risk/.test(normalized)) {
    return attention.length
      ? `<p><strong>${attention.length} request${attention.length === 1 ? " needs" : "s need"} SLA attention.</strong></p><ul>${attention.map((request) => `<li>${escapeHtml(request.title)} — ${escapeHtml(dueLabel(request))}</li>`).join("")}</ul><button type="button" data-dashboard-agent-filter="Attention">Open SLA-risk queue</button>`
      : "<p>No active request is currently inside the SLA attention window.</p>";
  }
  if (/team|bottleneck|capacity|workload/.test(normalized)) {
    const team = snapshot.teamHealth[0];
    return team
      ? `<p><strong>${escapeHtml(team.name)}</strong> has the strongest bottleneck signal with ${team.open} open review${team.open === 1 ? "" : "s"} and ${team.atRisk} at risk.</p><p>I’d address its at-risk request first, then rebalance the remaining queue.</p>`
      : "<p>No team bottleneck is visible in the current portfolio.</p>";
  }
  if (/approval|decision|block/.test(normalized)) {
    const blocked = ranked.map((request) => ({ request, stats: routeStats(request) })).sort((a, b) => b.stats.open - a.stats.open).slice(0, 3);
    return `<p><strong>Largest decision gaps:</strong></p><ul>${blocked.map(({ request, stats }) => `<li>${escapeHtml(request.title)} — ${stats.open} approver team${stats.open === 1 ? "" : "s"} still open</li>`).join("")}</ul>`;
  }
  if (/clarif/.test(normalized)) {
    return snapshot.clarifications.length
      ? `<p>${snapshot.clarifications.length} request${snapshot.clarifications.length === 1 ? " is" : "s are"} waiting on submitter clarification.</p><ul>${snapshot.clarifications.map((request) => `<li>${escapeHtml(request.title)}</li>`).join("")}</ul><button type="button" data-dashboard-agent-status="Clarification">Open clarification queue</button>`
      : "<p>No request is currently waiting on clarification.</p>";
  }
  return `<p>The portfolio has <strong>${snapshot.active.length} active reviews</strong>, ${snapshot.attention.length} inside the SLA attention window, ${snapshot.clarifications.length} clarifications and ${snapshot.completed.length} recorded team decisions.</p><p>Ask me to prioritize work, find bottlenecks, explain approval blockers, or show SLA risk.</p>`;
}

function sendDashboardAgent(prompt) {
  const text = prompt.trim();
  if (!text) return;
  elements.dashboardAgentMessages.insertAdjacentHTML("beforeend", `
    <article class="dashboard-agent-message user"><p>${escapeHtml(text)}</p></article>
    <article class="dashboard-agent-message assistant"><span>${icon("spark")}</span><div>${dashboardAgentResponse(text)}</div></article>`);
  elements.dashboardAgentInput.value = "";
  elements.dashboardAgentInput.style.height = "auto";
  elements.dashboardAgentMessages.scrollTop = elements.dashboardAgentMessages.scrollHeight;
}

function renderQueue() {
  const visible = filteredRequests();
  const queueTitles = {
    assigned: "Review queue",
    mine: "My reviews",
    team: "Team queue",
    completed: "Completed",
  };
  elements.queueTitle.textContent = queueTitles[state.queueView];
  elements.visibleRequestCount.textContent = visible.length;
  elements.workloadCount.textContent = requests.filter((request) => request.mine && !request.completed).length;
  elements.navAssignedCount.textContent = requests.filter((request) => !request.completed).length;
  elements.queueList.innerHTML = visible.map((request) => {
    const timing = timingKey(request);
    return `
      <button class="queue-card ${request.id === state.activeRequestId ? "active" : ""}" type="button" data-request-id="${escapeHtml(request.id)}">
        <h2>${escapeHtml(request.title)}</h2>
        <span class="queue-card-meta">
          <span>${escapeHtml(request.currentTeam)} · ${escapeHtml(request.currentTeamRole)}</span>
          <span class="queue-tag ${request.completed ? "complete" : timing === "Overdue" ? "overdue" : "due"}">${escapeHtml(dueLabel(request))}</span>
        </span>
      </button>`;
  }).join("");
  elements.queueEmpty.hidden = visible.length !== 0;
  elements.queueList.hidden = visible.length === 0;
}

function reviewProgress(request) {
  const reviewable = [...request.intake, ...request.teamQuestions];
  return {
    total: reviewable.length,
    reviewed: reviewable.filter((item) => item.reviewed).length,
  };
}

function renderHeader(request) {
  elements.requestTitle.textContent = request.title;
  elements.requestId.textContent = request.id;
  elements.requestType.textContent = request.type;
  elements.requestStatus.textContent = request.status;
  elements.requestStatus.className = `status-chip ${statusClass(request.status)}`;
  elements.requestCurrentTeam.textContent = `${request.currentTeam} review`;
  elements.requestTeamRole.textContent = request.currentTeamRole;
  elements.requestTeamRole.className = `team-role-chip ${request.currentTeamRole === "Informed" ? "informed" : "approver"}`;
  elements.requestSla.textContent = dueLabel(request);
  elements.requestDue.textContent = `Due ${formatShortDate(request.dueAt)} · ${request.currentTeamSla}`;
  elements.slaCard.classList.toggle("urgent", daysRemaining(request) <= 2 && !request.completed);
  document.querySelector("#intake-count").textContent = request.intake.length;
  document.querySelector("#team-count").textContent = request.teamQuestions.length;
  document.querySelector("#evidence-count").textContent = request.evidence.length;
}

function timelineFor(request) {
  const steps = [
    {
      title: "Intake started",
      detail: "Shared permission and routing questions opened.",
      time: request.startedAt,
      state: "complete",
    },
    {
      title: "Request submitted",
      detail: "Questionnaire and evidence locked for routed review.",
      time: request.submittedAt,
      state: "complete",
    },
  ];
  if (request.clarificationAt) {
    steps.push({
      title: "Request clarification",
      detail: request.clarificationResolvedAt ? "Submitter response attached to the request; team review resumed." : "Focused question sent through the hub; awaiting submitter response.",
      time: request.clarificationResolvedAt || request.clarificationAt,
      state: request.clarificationResolvedAt ? "complete" : "active",
    });
  }
  steps.push({
    title: "Team reviews",
    detail: request.completed ? `${request.currentTeam} decision recorded; other approver teams continue in parallel.` : "All activated teams review in parallel; only approver teams must record a decision.",
    time: request.assignedAt,
    state: request.finalDecision ? "complete" : request.clarificationAt && !request.clarificationResolvedAt ? "" : "active",
  });
  steps.push({
    title: "Approval decision",
    detail: request.finalDecision ? `Final outcome: ${request.finalDecision}.` : "Final outcome is recorded only after every approver team has decided.",
    time: request.finalDecision?.createdAt || null,
    state: request.finalDecision ? "complete" : "",
  });
  return steps;
}

function routeMarkup(routes) {
  return routes.map((route) => `
    <article class="route-item ${route.role === "Informed" ? "is-informed" : ""}">
      <div class="route-name">
        <strong title="${escapeHtml(route.name)}">${escapeHtml(route.name)}</strong>
        ${route.pairing ? `<small>${escapeHtml(route.pairing)}</small>` : ""}
      </div>
      <span class="route-role ${route.role === "Informed" ? "informed" : ""}">${route.role === "Informed" ? icon("eye") : icon("check")}${escapeHtml(route.role)}</span>
      <span class="route-state ${routeStateClass(route.state)}">${escapeHtml(route.state)}</span>
      <span class="route-sla"><strong>${escapeHtml(route.sla)}</strong><small>${escapeHtml(routeDueLabel(route))}</small></span>
      ${route.decisionBy
        ? `<span class="route-owner">Decided by <strong>${escapeHtml(route.decisionBy)}</strong>${route.decidedAt ? ` · ${escapeHtml(formatRecordedTimestamp(route.decidedAt))}` : ""}</span>`
        : route.role === "Informed"
          ? '<span class="route-owner">Visibility only · no decision required</span>'
          : ""}
    </article>`).join("");
}

function renderOverview(request) {
  const progress = reviewProgress(request);
  const percent = Core.percentage(progress.reviewed, progress.total);
  const stats = routeStats(request);
  const missingEvidence = request.evidence.filter((item) => item.status !== "Reviewed").length;
  elements.overviewPanel.innerHTML = `
    <section class="review-overview-card">
      <div class="review-overview-primary">
        <span class="eyebrow">Your assignment</span>
        <div class="review-overview-title">
          <h3>${escapeHtml(request.currentTeam)}</h3>
          <span class="team-role-chip ${request.currentTeamRole === "Informed" ? "informed" : "approver"}">${escapeHtml(request.currentTeamRole)}</span>
        </div>
        <p>Review the submitted answers and record your team decision.</p>
        <div class="review-overview-progress">
          <span><strong>${progress.reviewed} of ${progress.total}</strong> answers reviewed</span>
          <span>${percent}%</span>
          <div><i style="width:${percent}%"></i></div>
        </div>
      </div>
      <div class="review-overview-metrics">
        <article>
          <strong>${stats.decided} / ${stats.approvers}</strong>
          <span>Approver decisions</span>
        </article>
        <article class="${missingEvidence ? "attention" : "complete"}">
          <strong>${missingEvidence || "Done"}</strong>
          <span>${missingEvidence ? `Evidence item${missingEvidence === 1 ? "" : "s"} open` : "Evidence complete"}</span>
        </article>
      </div>
    </section>

    <details class="overview-disclosure" open>
      <summary>
        <span><strong>AI Production qualification</strong><small>${request.qualification.filter((criterion) => criterion.met).length} of ${request.qualification.length} criteria met</small></span>
        <span class="section-badge">${request.qualification.every((criterion) => criterion.met) ? "Qualified" : "Not qualified"}</span>
        ${icon("chevron")}
      </summary>
      <div class="overview-disclosure-body qualification-list">
        ${request.qualification.map((criterion) => `
          <div class="qualification-item">
            <span style="${criterion.met ? "" : "background:#fff6df;color:#915e0c"}">${criterion.met ? icon("check") : "!"}</span>
            <div>
              <strong>${escapeHtml(criterion.label)}</strong>
              <small>${escapeHtml(criterion.detail)}</small>
            </div>
          </div>`).join("")}
      </div>
    </details>

    <details class="overview-disclosure" open>
      <summary><span><strong>Approval process</strong><small>${request.finalDecision ? "Final decision recorded" : "Team reviews in progress"}</small></span>${icon("chevron")}</summary>
      <div class="overview-disclosure-body approval-timeline">
        ${timelineFor(request).map((step) => `
          <div class="timeline-step ${step.state}">
            <span class="timeline-marker">${step.state === "complete" ? icon("check") : ""}</span>
            <span class="timeline-copy"><strong>${escapeHtml(step.title)}</strong><small>${escapeHtml(step.detail)}</small></span>
            ${step.time ? timeMarkup(step.time) : "<time>Pending</time>"}
          </div>`).join("")}
      </div>
    </details>

    <details class="overview-disclosure" open>
      <summary><span><strong>Team routing</strong><small>${stats.total} routed · ${stats.open} approver decision${stats.open === 1 ? "" : "s"} remaining</small></span>${icon("chevron")}</summary>
      <div class="overview-disclosure-body">
        <div class="route-column-head"><span>Team</span><span>Role</span><span>Status</span><span>SLA</span></div>
        <div class="route-list">${routeMarkup(allRoutes(request))}</div>
      </div>
    </details>

    `;
}

function reviewItemMarkup(item, type) {
  const provenanceClass = /edited/i.test(item.provenance)
    ? "edited"
    : /auto-filled/i.test(item.provenance)
      ? "auto"
      : /reused/i.test(item.provenance)
        ? "reused"
        : "typed";
  return `
    <article class="review-item ${item.reviewed ? "reviewed" : ""}" data-review-type="${escapeHtml(type)}" data-review-key="${escapeHtml(item.key)}">
      <button class="review-item-summary" type="button" data-review-toggle>
        <span class="review-item-icon">${icon(item.icon)}</span>
        <span class="review-question"><strong>${escapeHtml(item.label)}</strong></span>
        <span class="review-answer"><span>${escapeHtml(item.answer)}</span><small class="answer-provenance ${provenanceClass}">${escapeHtml(item.provenance)}</small></span>
        <span class="review-state">${icon("check")}</span>
        <svg class="review-chevron" aria-hidden="true"><use href="#icon-chevron" /></svg>
      </button>
      <div class="review-item-detail">
        <div>
          <span class="review-detail-heading"><strong class="review-full-question">${escapeHtml(item.question)}</strong><span class="team-auto ${provenanceClass}">${escapeHtml(item.provenance)}</span></span>
          <p>${escapeHtml(item.answer)}</p>
          ${item.teams ? `<div class="team-question-teams">${item.teams.map((team) => `<span>${escapeHtml(team)}</span>`).join("")}</div>` : ""}
        </div>
        <div class="review-item-detail-actions">
          <button type="button" data-add-note>Add note</button>
          <button class="${item.reviewed ? "mark-reviewed" : ""}" type="button" data-mark-reviewed>${item.reviewed ? "Reviewed" : "Mark reviewed"}</button>
        </div>
      </div>
    </article>`;
}

function renderIntake(request) {
  elements.intakePanel.innerHTML = `
    <div class="panel-intro">
      <h3>Submitted intake</h3>
      <p>${request.intake.length} answers · Select one to see the exact question or add a note.</p>
    </div>
    <div class="review-list">${request.intake.map((item) => reviewItemMarkup(item, "intake")).join("")}</div>`;
}

function renderTeam(request) {
  elements.teamPanel.innerHTML = `
    <div class="panel-intro">
      <h3>Team review questions</h3>
      <p>${request.teamQuestions.length} answers · Select one to inspect its source and full question.</p>
    </div>
    <div class="review-list">${request.teamQuestions.map((item) => reviewItemMarkup(item, "team")).join("")}</div>`;
}

function renderEvidence(request) {
  const requiredNames = [
    "Solution architecture and system context",
    "End-to-end data-flow diagram",
    "AI monitoring and exception plan",
    request.title.includes("Outreach") ? "Outbound scripts and TCPA controls" : "Vendor agreement, BAA, and security evidence",
  ];
  elements.evidencePanel.innerHTML = `
    <div class="panel-intro">
      <h3>Supporting evidence</h3>
      <p>${request.evidence.length} files attached to this request.</p>
    </div>
    <div class="evidence-grid">
      ${request.evidence.map((file) => `
        <article class="evidence-card">
          <span class="file-icon">${icon("paperclip")}</span>
          <span><strong title="${escapeHtml(file.name)}">${escapeHtml(file.name)}</strong><small>${escapeHtml(file.detail)}</small></span>
          <span class="evidence-status ${file.status === "Reviewed" ? "" : "pending"}">${escapeHtml(file.status)}</span>
          <button type="button" data-file-name="${escapeHtml(file.name)}">Open evidence</button>
        </article>`).join("")}
    </div>
    <details class="overview-disclosure evidence-requirements">
      <summary><span><strong>Evidence requirements</strong><small>${requiredNames.length} required checks</small></span>${icon("chevron")}</summary>
      <div class="overview-disclosure-body requirement-list">
        ${requiredNames.map((name, index) => {
          const missing = index === requiredNames.length - 1 && request.evidence.some((file) => file.status !== "Reviewed");
          return `<div class="requirement-row ${missing ? "missing" : ""}"><span>${missing ? "!" : icon("check")}</span><strong>${escapeHtml(name)}</strong><small>${missing ? "Review needed" : "Available"}</small></div>`;
        }).join("")}
      </div>
    </details>`;
}

function renderActivity(request) {
  elements.activityPanel.innerHTML = `
    <div class="panel-intro">
      <h3>Request activity</h3>
      <p>A timestamped audit trail of intake, routing, team work, clarifications, notes, and decisions.</p>
    </div>
    <div class="activity-list">
      ${request.activity.map((event) => `
        <article class="activity-item">
          <span class="activity-icon">${icon(event.icon)}</span>
          <span class="activity-copy"><strong>${escapeHtml(event.title)}</strong><p>${escapeHtml(event.copy)}</p><small>${escapeHtml(event.actor)}</small></span>
          ${timeMarkup(event.createdAt)}
        </article>`).join("")}
    </div>`;
}

function renderProgress(request) {
  const progress = reviewProgress(request);
  const percent = Core.percentage(progress.reviewed, progress.total);
  elements.reviewedCount.textContent = progress.reviewed;
  elements.reviewableCount.textContent = progress.total;
  elements.progressFill.style.width = `${percent}%`;
}

function renderDecisionBar(request) {
  let lockMarkup = "";
  if (request.currentTeamRole === "Informed") {
    lockMarkup = `${icon("eye")}<span><strong>Informed team · no action required</strong><small>You have full request visibility, but approve, reject, and clarification actions are disabled for this role.</small></span>`;
  } else if (request.completed) {
    lockMarkup = `${icon("lock")}<span><strong>${escapeHtml(request.currentTeam)} ${escapeHtml(request.decisionValue.toLowerCase())} this review</strong><small>Recorded by ${escapeHtml(request.decisionBy)} · ${escapeHtml(formatRecordedTimestamp(request.decisionAt))}. First action wins; the decision is now locked for other team reviewers.</small></span>`;
  } else if (request.clarificationAt && !request.clarificationResolvedAt) {
    lockMarkup = `${icon("chat")}<span><strong>Awaiting submitter clarification</strong><small>The question is in the hub chat and audit trail. Decision actions reopen after the submitter responds.</small></span>`;
  }
  elements.decisionActions.hidden = Boolean(lockMarkup);
  elements.decisionLock.hidden = !lockMarkup;
  elements.decisionLock.innerHTML = lockMarkup;
  elements.decisionBar.classList.toggle("locked", Boolean(lockMarkup));
}

function renderNotes(request) {
  elements.noteContext.innerHTML = `<span>Note attached to</span><strong>${escapeHtml(state.noteContext.label)}</strong>`;
  elements.notesTotal.textContent = request.notes.length;
  elements.notesList.innerHTML = request.notes.length
    ? request.notes.map((note) => `
        <article class="note-history-item">
          <span class="note-history-avatar">${escapeHtml(note.author)}</span>
          <span>
            <span class="note-history-meta"><strong>${escapeHtml(note.author)}</strong>${timeMarkup(note.createdAt)}</span>
            <span class="note-history-context">${escapeHtml(note.context)}</span>
          </span>
          <p>${escapeHtml(note.text)}</p>
        </article>`).join("")
    : '<p class="notes-empty">No private reviewer notes yet. Add one to preserve context for your team.</p>';
}

function chatGreeting(request) {
  const progress = reviewProgress(request);
  const openEvidence = request.evidence.filter((item) => item.status !== "Reviewed").length;
  const stats = routeStats(request);
  return `
    <p>You’re reviewing <strong>${escapeHtml(request.title)}</strong> for ${escapeHtml(request.currentTeam)} as an <strong>${escapeHtml(request.currentTeamRole)}</strong>.</p>
    <p>${stats.total} teams are active in parallel. I can summarize the request, show every team’s role and live status, explain your routing, surface the ${progress.total - progress.reviewed} unreviewed ${progress.total - progress.reviewed === 1 ? "item" : "items"}${openEvidence ? ` and ${openEvidence} open evidence ${openEvidence === 1 ? "item" : "items"}` : ""}, or draft a focused clarification.</p>`;
}

function ensureReviewChat(request) {
  if (request.chat.length) return;
  request.chat.push({
    role: "assistant",
    html: chatGreeting(request),
    createdAt: new Date(),
  });
  persistReviewer("chat-initialized", request);
}

function routingReason(request) {
  const team = request.currentTeam.toLowerCase();
  if (team.includes("responsible ai") || team === "rai") {
    return "The request proposes a production AI capability that uses protected data and influences a regulated utilization-management workflow. RAI review is needed for human authority, model performance, fairness, monitoring, and exception controls.";
  }
  if (team.includes("privacy")) {
    return "The request uses PHI, PI, claims, and provider data and shares governed information with a vendor. Privacy review is needed for permitted use, ownership, retention, data flows, and agreement coverage.";
  }
  if (team.includes("architecture")) {
    return "The request changes the production architecture, introduces model and vendor connectivity, and reads enterprise data through new integrations. Architecture review validates the target pattern and supporting diagrams.";
  }
  if (team.includes("security") || team.includes("infosec") || team.includes("vsrm")) {
    return "The request introduces a production service, external vendor connectivity, protected data, and privileged support paths. Security review validates access, encryption, logging, testing, and third-party controls.";
  }
  if (team.includes("compliance") || team.includes("occo")) {
    return "The request changes a regulated healthcare or communications process. Compliance review confirms the applicable obligations, operational safeguards, notices, and failure impacts.";
  }
  return `The answers matched ${request.currentTeam} routing criteria for this request type, data scope, deployment model, and affected business process.`;
}

function clarificationDraft(request) {
  const openEvidence = request.evidence.find((item) => item.status !== "Reviewed");
  if (openEvidence) {
    return `Please confirm the accountable owner and approval status for ${openEvidence.name}, and provide the final version showing how the identified control is implemented before production go-live.`;
  }
  const unreviewed = [...request.intake, ...request.teamQuestions].find((item) => !item.reviewed);
  if (unreviewed) {
    return `Please clarify your response to “${unreviewed.question}” and identify the supporting evidence and accountable owner for the control described.`;
  }
  return "Please confirm the accountable owner, operating cadence, escalation threshold, and evidence retained for ongoing production monitoring and exception handling.";
}

function reviewChatResponse(message, request) {
  const normalized = message.toLowerCase();
  const progress = reviewProgress(request);
  const unreviewed = [...request.intake, ...request.teamQuestions].filter((item) => !item.reviewed);
  const openEvidence = request.evidence.filter((item) => item.status !== "Reviewed");

  if (/summar|overview|what is this|request about/.test(normalized)) {
    return {
      html: `
        <p><strong>${escapeHtml(request.title)}</strong> is a ${escapeHtml(request.type.toLowerCase())} request for ${escapeHtml(request.answers?.requestedAction || "governance approval")}.</p>
        <p>It supports a human-led healthcare workflow, uses ${escapeHtml(request.intake.find((item) => item.key === "dataUse")?.answer || "governed data")}, and is currently in <strong>${escapeHtml(request.currentTeam)}</strong> review with ${escapeHtml(dueLabel(request))}.</p>`,
    };
  }

  if (/still|remain|open|needs? review|what.*review/.test(normalized)) {
    const unreviewedList = unreviewed.length
      ? `<ul>${unreviewed.slice(0, 4).map((item) => `<li>${escapeHtml(item.label)}</li>`).join("")}</ul>`
      : "<p>All questionnaire items are marked reviewed.</p>";
    const evidenceCopy = openEvidence.length
      ? `<p><strong>Evidence:</strong> ${openEvidence.map((item) => escapeHtml(item.name)).join(", ")} still ${openEvidence.length === 1 ? "needs" : "need"} review.</p>`
      : "<p>All required evidence is marked reviewed.</p>";
    return {
      html: `<p><strong>${progress.reviewed} of ${progress.total}</strong> questionnaire items are reviewed.</p>${unreviewedList}${evidenceCopy}`,
    };
  }

  if (/why|rout|trigger/.test(normalized)) {
    return {
      html: `<p><strong>Why ${escapeHtml(request.currentTeam)} was routed</strong></p><p>${escapeHtml(routingReason(request))}</p><p>Role: <strong>${escapeHtml(request.currentTeamRole)}</strong> · Team SLA: ${escapeHtml(request.currentTeamSla)}.</p>`,
    };
  }

  if (/cross.?team|team status|all teams|other teams/.test(normalized)) {
    const stats = routeStats(request);
    return {
      html: `<p><strong>${stats.total} activated teams · ${stats.decided}/${stats.approvers} approver decisions recorded</strong></p><ul>${allRoutes(request).map((route) => `<li>${escapeHtml(route.name)} — ${escapeHtml(route.role)} · ${escapeHtml(route.state)} · ${escapeHtml(routeDueLabel(route))}</li>`).join("")}</ul><p>All reviews run in parallel. Informed teams do not hold up the final decision.</p>`,
    };
  }

  if (/evidence|document|attachment|diagram/.test(normalized)) {
    return {
      html: `<p><strong>${request.evidence.length} evidence items are attached.</strong></p><ul>${request.evidence.map((item) => `<li>${escapeHtml(item.name)} — ${escapeHtml(item.status)}</li>`).join("")}</ul>`,
    };
  }

  if (/clarif|question.*submitter|ask.*owner/.test(normalized)) {
    const draft = clarificationDraft(request);
    return {
      html: `<p>Here is a focused clarification based on the open review item:</p><p><strong>${escapeHtml(draft)}</strong></p>`,
      action: {
        type: "clarification",
        label: "Use this clarification",
        value: draft,
      },
    };
  }

  if (/note|remember|flag/.test(normalized)) {
    return {
      html: "<p>Private notes are visible only to reviewers. I can open the notes workspace and keep the note attached to this request.</p>",
      action: {
        type: "notes",
        label: "Open private notes",
      },
    };
  }

  if (/approve|reject|decision|ready/.test(normalized)) {
    if (request.currentTeamRole === "Informed") {
      return { html: "<p>Your team is <strong>Informed</strong>. You can see the full request and live team status, but no decision action is required or available.</p>" };
    }
    if (request.completed) {
      return { html: `<p>This team decision is locked. <strong>${escapeHtml(request.decisionBy)}</strong> recorded ${escapeHtml(request.decisionValue.toLowerCase())} at ${escapeHtml(formatRecordedTimestamp(request.decisionAt))}; first action wins for the team.</p>` };
    }
    if (request.clarificationAt && !request.clarificationResolvedAt) {
      return { html: "<p>A clarification is awaiting the submitter’s response in the hub. Decision actions reopen when that response attaches to the request.</p>" };
    }
    return {
      html: `<p>The team decision bar remains available below the request. Before deciding, confirm the rationale, review progress (${progress.reviewed}/${progress.total}), and ${openEvidence.length ? `${openEvidence.length} open evidence ${openEvidence.length === 1 ? "item" : "items"}` : "that required evidence is complete"}.</p>`,
    };
  }

  return {
    html: "<p>I can help you summarize this request, identify what still needs review, explain why your team was routed, review the evidence list, or draft a clarification for the submitter.</p>",
  };
}

function renderReviewChat(request) {
  ensureReviewChat(request);
  elements.chatContextTeam.textContent = request.currentTeam;
  elements.chatContextRequest.textContent = `${request.id} · ${request.type}`;
  elements.chatMessages.innerHTML = request.chat.map((message) => `
    <article class="review-chat-message ${message.role}">
      ${message.role === "assistant" ? `<span class="review-chat-avatar">${icon("spark")}</span>` : ""}
      <div class="review-chat-bubble">
        ${message.role === "assistant" ? Core.sanitizeHtml(message.html || `<p>${escapeHtml(message.text)}</p>`) : `<p>${escapeHtml(message.text)}</p>`}
        ${message.action ? `<button class="chat-inline-action" type="button" data-chat-action="${escapeHtml(message.action.type)}" data-chat-value="${escapeHtml(message.action.value || "")}">${escapeHtml(message.action.label)}</button>` : ""}
        <span class="review-chat-meta">${message.role === "assistant" ? "Governance guide" : message.role === "system" ? "Hub record" : message.role === "submitter" ? "Demo Sub · Submitter" : "You"} · ${escapeHtml(formatRecordedTimestamp(message.createdAt))}</span>
      </div>
    </article>`).join("");
  elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
}

function sendReviewChat(message) {
  const text = message.trim();
  if (!text) return;
  const request = activeRequest();
  request.chat.push({ role: "user", text, createdAt: new Date() });
  const response = reviewChatResponse(text, request);
  request.chat.push({
    role: "assistant",
    html: response.html,
    action: response.action,
    createdAt: new Date(),
  });
  elements.chatInput.value = "";
  elements.chatInput.style.height = "auto";
  renderReviewChat(request);
  persistReviewer("chat-message", request);
}

function renderActiveTab() {
  document.querySelectorAll("[data-panel]").forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.panel === state.activeTab);
  });
  document.querySelectorAll("[data-tab]").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.tab === state.activeTab);
  });
  document.querySelector("#tab-scroll").scrollTop = 0;
}

function renderRequest() {
  const request = activeRequest();
  if (!request) {
    document.querySelector("#review-detail").innerHTML = '<section class="shell-empty shell-empty-page"><strong>No review selected</strong><span>Requests will appear here after governance routing assigns them to this reviewer or team.</span></section>';
    renderQueue();
    return;
  }
  renderHeader(request);
  renderOverview(request);
  renderIntake(request);
  renderTeam(request);
  renderEvidence(request);
  renderActivity(request);
  renderProgress(request);
  renderDecisionBar(request);
  renderNotes(request);
  renderReviewChat(request);
  renderActiveTab();
  renderQueue();
}

function selectRequest(requestId) {
  const request = requests.find((item) => item.id === requestId);
  if (!request) return;
  state.queueView = request.completed ? "completed" : "assigned";
  setWorkspaceView("queue");
  state.activeRequestId = requestId;
  state.activeTab = "overview";
  state.noteContext = { type: "request", key: null, label: "Overall request" };
  elements.noteInput.value = "";
  elements.noteCount.textContent = "0";
  renderRequest();
  setWorkbenchMode("chat", false);
  if (!window.matchMedia("(max-width: 760px)").matches) setReviewerNavCollapsed(true);
  document.body.classList.add("mobile-detail-open");
}

function setWorkbenchOpen(open) {
  state.notesOpen = open;
  document.querySelector(".detail-body").classList.toggle("notes-closed", !open);
  elements.chatToggle.setAttribute("aria-expanded", String(open && state.workbenchMode === "chat"));
  elements.chatToggle.setAttribute("aria-label", open ? "Review chat is open" : "Open review chat");
  elements.chatToggle.classList.toggle("popup-open", open);
  elements.notesToggle.setAttribute("aria-expanded", String(open && state.workbenchMode === "notes"));
}

function setWorkbenchMode(mode, open = true) {
  state.workbenchMode = mode;
  document.querySelectorAll("[data-workbench-mode]").forEach((button) => {
    const active = button.dataset.workbenchMode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll("[data-workbench-pane]").forEach((pane) => {
    pane.classList.toggle("active", pane.dataset.workbenchPane === mode);
  });
  elements.workbenchTitle.textContent = mode === "chat" ? "Review chat" : "Private notes";
  setWorkbenchOpen(open);
  if (open && mode === "chat") {
    const request = activeRequest();
    if (!request) return;
    renderReviewChat(request);
    if (state.workspaceView !== "dashboard") elements.chatInput.focus();
  }
}

function setNotesOpen(open) {
  if (open) {
    setWorkbenchMode("notes", true);
  } else {
    setWorkbenchOpen(false);
  }
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => {
    elements.toast.hidden = true;
  }, 2600);
}

function itemForElement(element) {
  const request = activeRequest();
  const itemElement = element.closest("[data-review-type]");
  if (!itemElement) return null;
  const collection = itemElement.dataset.reviewType === "team" ? request.teamQuestions : request.intake;
  return {
    itemElement,
    item: collection.find((candidate) => candidate.key === itemElement.dataset.reviewKey),
    type: itemElement.dataset.reviewType,
  };
}

function updateReviewItem(element, reviewed) {
  const match = itemForElement(element);
  if (!match?.item) return;
  match.item.reviewed = reviewed;
  renderProgress(activeRequest());
  match.itemElement.classList.toggle("reviewed", reviewed);
  const button = match.itemElement.querySelector("[data-mark-reviewed]");
  button.classList.toggle("mark-reviewed", reviewed);
  button.textContent = reviewed ? "Reviewed" : "Mark reviewed";
  renderOverview(activeRequest());
  persistReviewer("review-progress", activeRequest());
}

function openNoteForItem(element) {
  const match = itemForElement(element);
  if (!match?.item) return;
  state.noteContext = {
    type: match.type,
    key: match.item.key,
    label: match.item.label,
  };
  renderNotes(activeRequest());
  setNotesOpen(true);
  elements.noteInput.focus();
}

function openDecision(decision) {
  const request = activeRequest();
  if (request.currentTeamRole === "Informed") {
    showToast("Informed teams have visibility but do not record a decision");
    return;
  }
  if (request.completed) {
    showToast(`Decision already recorded by ${request.decisionBy}`);
    return;
  }
  if (request.clarificationAt && !request.clarificationResolvedAt) {
    showToast("Decision actions reopen after the submitter responds");
    return;
  }
  state.pendingDecision = decision;
  const config = {
    Approved: {
      eyebrow: "Team decision",
      title: "Accept this team review?",
      copy: `This records an approval from ${request.currentTeam}. Other routed reviews continue before the final governance decision.`,
      reason: "Approval rationale or conditions",
      button: "Accept team review",
      className: "",
      icon: "check",
    },
    Rejected: {
      eyebrow: "Team decision",
      title: "Reject this team review?",
      copy: "Record the governed rule, control, or unresolved risk that prevents this team from accepting the request.",
      reason: "Required rejection rationale",
      button: "Reject team review",
      className: "reject",
      icon: "shield",
    },
    "Clarification requested": {
      eyebrow: "Return to submitter",
      title: "Request clarification?",
      copy: "A clarification step will be inserted into the approval timeline. The request returns to this team after the submitter responds.",
      reason: "Question for the submitter",
      button: "Send clarification",
      className: "clarify",
      icon: "note",
    },
  }[decision];
  elements.dialogEyebrow.textContent = config.eyebrow;
  elements.dialogTitle.textContent = config.title;
  elements.dialogCopy.textContent = config.copy;
  elements.reasonTitle.textContent = config.reason;
  elements.reason.value = "";
  elements.reason.placeholder = decision === "Clarification requested"
    ? "Ask one clear, answerable question and identify any supporting evidence needed…"
    : "Record the rationale and any conditions or required remediation…";
  elements.confirmDecision.textContent = config.button;
  elements.confirmDecision.className = `confirm-decision ${config.className}`;
  elements.dialogIcon.className = `dialog-icon ${config.className}`;
  elements.dialogIcon.innerHTML = icon(config.icon);
  const progress = reviewProgress(request);
  elements.dialogSummary.innerHTML = `
    <span>Review team<strong>${escapeHtml(request.currentTeam)}</strong></span>
    <span>Items reviewed<strong>${progress.reviewed} of ${progress.total}</strong></span>`;
  elements.dialog.showModal();
  setTimeout(() => elements.reason.focus(), 50);
}

function applyDecision(decision, rationale) {
  const request = activeRequest();
  const recordedAt = new Date();
  if (decision === "Clarification requested") {
    request.status = "Clarification requested";
    request.clarificationAt = recordedAt;
    request.clarificationResolvedAt = null;
    request.clarificationQuestion = rationale;
    request.clarificationResponse = null;
    const route = allRoutes(request).find((item) => item.name.toLowerCase().includes(request.currentTeam.toLowerCase())
      || request.currentTeam.toLowerCase().includes(item.name.toLowerCase())
      || (request.currentTeam.toLowerCase() === "rai" && /responsible ai|rai/.test(item.name.toLowerCase())));
    if (route) route.state = "Clarification requested";
    request.activity.unshift({
      title: "Clarification requested",
      copy: rationale,
      actor: `${signedInUser().name} · ${request.currentTeam}`,
      createdAt: recordedAt,
      icon: "note",
    });
    request.chat.push({
      role: "system",
      text: `Clarification sent to the submitter: “${rationale}”`,
      action: {
        type: "submitter-response",
        label: "Record submitter response",
      },
      createdAt: recordedAt,
    });
  } else {
    request.status = "Team review";
    request.completed = true;
    request.decisionBy = signedInUser().name;
    request.decisionAt = recordedAt;
    request.decisionValue = decision;
    request.decisionRationale = rationale;
    const route = allRoutes(request).find((item) => item.name.toLowerCase().includes(request.currentTeam.toLowerCase())
      || request.currentTeam.toLowerCase().includes(item.name.toLowerCase())
      || (request.currentTeam.toLowerCase() === "rai" && /responsible ai|rai/.test(item.name.toLowerCase())));
    if (route) {
      route.state = decision;
      route.decisionBy = signedInUser().name;
      route.decidedAt = recordedAt;
    }
    request.activity.unshift({
      title: `${request.currentTeam} ${decision.toLowerCase()} the review`,
      copy: rationale,
      actor: `${signedInUser().name} · ${request.currentTeam}`,
      createdAt: recordedAt,
      icon: decision === "Approved" ? "check" : "shield",
    });
    request.chat.push({
      role: "system",
      text: `${request.currentTeam} ${decision.toLowerCase()} recorded by ${signedInUser().name}. Other approver teams continue in parallel.`,
      createdAt: recordedAt,
    });
  }
  request.notes.unshift({
    author: signedInUser().name,
    context: decision,
    text: rationale,
    createdAt: recordedAt,
  });
  persistReviewer("team-decision", request);
  renderRequest();
  showToast(decision === "Clarification requested" ? "Clarification sent to the request owner" : `${request.currentTeam} decision recorded`);
}

document.querySelectorAll("[data-workspace-view]").forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.workspaceView === "dashboard") {
      setWorkspaceView("dashboard");
      return;
    }
    const nextQueueView = button.dataset.queueView || "assigned";
    if (!window.matchMedia("(max-width: 760px)").matches && state.queueView === nextQueueView && !state.navCollapsed) {
      setReviewerNavCollapsed(true);
      return;
    }
    state.queueView = nextQueueView;
    state.filters.clear();
    state.search = "";
    elements.queueSearch.value = "";
    syncQueueFilterControls();
    setWorkspaceView("queue");
    if (!window.matchMedia("(max-width: 760px)").matches) setReviewerNavCollapsed(false);
  });
});

elements.queueList.addEventListener("click", (event) => {
  const card = event.target.closest("[data-request-id]");
  if (card) selectRequest(card.dataset.requestId);
});

elements.queueSearch.addEventListener("input", () => {
  state.search = elements.queueSearch.value;
  renderQueue();
});

elements.filterButton.addEventListener("click", () => {
  const open = elements.filterMenu.hidden;
  elements.filterMenu.hidden = !open;
  elements.filterButton.setAttribute("aria-expanded", String(open));
});

elements.filterMenu.addEventListener("click", (event) => {
  const button = event.target.closest("[data-filter-group]");
  if (!button) return;
  const { filterGroup, filterValue } = button.dataset;
  if (state.filters.get(filterGroup) === filterValue) {
    state.filters.delete(filterGroup);
  } else {
    state.filters.set(filterGroup, filterValue);
  }
  elements.filterMenu.querySelectorAll("[data-filter-group]").forEach((item) => {
    item.classList.toggle("active", state.filters.get(item.dataset.filterGroup) === item.dataset.filterValue);
  });
  syncQueueFilterControls();
  renderQueue();
});

document.querySelector("#clear-filters").addEventListener("click", () => {
  state.filters.clear();
  syncQueueFilterControls();
  renderQueue();
});

function setReviewerNavCollapsed(collapsed) {
  state.navCollapsed = collapsed;
  document.body.classList.toggle("nav-collapsed", collapsed);
  elements.reviewerNavToggle.setAttribute("aria-expanded", String(!collapsed));
  elements.reviewerNavToggle.setAttribute("aria-label", collapsed ? "Show review queue" : "Hide review queue");
}

elements.reviewerNavToggle.addEventListener("click", () => {
  if (window.matchMedia("(max-width: 760px)").matches) {
    document.body.classList.remove("mobile-nav-open");
    return;
  }
  setReviewerNavCollapsed(!state.navCollapsed);
});

document.querySelector("#dashboard-mobile-nav-toggle").addEventListener("click", () => {
  document.body.classList.add("mobile-nav-open");
});

document.addEventListener("click", (event) => {
  const requestButton = event.target.closest("[data-dashboard-request]");
  if (requestButton) {
    selectRequest(requestButton.dataset.dashboardRequest);
    return;
  }
  const queueButton = event.target.closest("[data-dashboard-open-queue]");
  if (queueButton) {
    openDashboardQueue({ view: queueButton.dataset.dashboardOpenQueue || "assigned" });
    return;
  }
  const filterButton = event.target.closest("[data-dashboard-filter]");
  if (filterButton) {
    openDashboardQueue({ timing: filterButton.dataset.dashboardFilter === "Due soon" ? "Due soon" : "Attention" });
    return;
  }
  const statusButton = event.target.closest("[data-dashboard-status]");
  if (statusButton) {
    openDashboardQueue({ status: statusButton.dataset.dashboardStatus === "clarification" ? "Clarification" : statusButton.dataset.dashboardStatus });
    return;
  }
  const stageButton = event.target.closest("[data-dashboard-stage]");
  if (stageButton) {
    const stage = stageButton.dataset.dashboardStage;
    if (stage === "decision") openDashboardQueue({ view: "completed" });
    else if (stage === "clarification") openDashboardQueue({ status: "Clarification" });
    else openDashboardQueue({ view: "assigned" });
    return;
  }
  const agentFilterButton = event.target.closest("[data-dashboard-agent-filter]");
  if (agentFilterButton) {
    openDashboardQueue({ timing: agentFilterButton.dataset.dashboardAgentFilter });
    return;
  }
  const agentStatusButton = event.target.closest("[data-dashboard-agent-status]");
  if (agentStatusButton) {
    openDashboardQueue({ status: agentStatusButton.dataset.dashboardAgentStatus });
    return;
  }
  const promptButton = event.target.closest("[data-agent-prompt]");
  if (promptButton) sendDashboardAgent(promptButton.dataset.agentPrompt);
});

elements.dashboardAgentForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendDashboardAgent(elements.dashboardAgentInput.value);
});

elements.dashboardAgentInput.addEventListener("input", () => {
  elements.dashboardAgentInput.style.height = "auto";
  elements.dashboardAgentInput.style.height = `${Math.min(elements.dashboardAgentInput.scrollHeight, 90)}px`;
});

elements.dashboardAgentInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    elements.dashboardAgentForm.requestSubmit();
  }
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".filter-wrap")) {
    elements.filterMenu.hidden = true;
    elements.filterButton.setAttribute("aria-expanded", "false");
  }
  if (!event.target.closest(".reviewer-profile") && !event.target.closest(".reviewer-profile-menu")) {
    document.querySelector("#reviewer-profile-menu").hidden = true;
    document.querySelector("#reviewer-profile").setAttribute("aria-expanded", "false");
  }
});

document.querySelector("#review-tabs").addEventListener("click", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (!tab) return;
  state.activeTab = tab.dataset.tab;
  renderActiveTab();
});

document.querySelector("#tab-scroll").addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-review-toggle]");
  if (toggle) {
    toggle.closest(".review-item").classList.toggle("open");
    return;
  }
  const mark = event.target.closest("[data-mark-reviewed]");
  if (mark) {
    const match = itemForElement(mark);
    updateReviewItem(mark, !match.item.reviewed);
    return;
  }
  const note = event.target.closest("[data-add-note]");
  if (note) {
    openNoteForItem(note);
    return;
  }
  const evidenceButton = event.target.closest("[data-file-name]");
  if (evidenceButton) showToast(`${evidenceButton.dataset.fileName} opened in evidence preview`);
});

elements.chatToggle.addEventListener("click", () => {
  const shouldClose = state.notesOpen && state.workbenchMode === "chat";
  if (shouldClose) setWorkbenchOpen(false);
  else setWorkbenchMode("chat", true);
});
elements.notesToggle.addEventListener("click", () => {
  const shouldClose = state.notesOpen && state.workbenchMode === "notes";
  if (shouldClose) setWorkbenchOpen(false);
  else setWorkbenchMode("notes", true);
});
elements.notesClose.addEventListener("click", () => setWorkbenchOpen(false));

document.querySelector(".workbench-tabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-workbench-mode]");
  if (button) setWorkbenchMode(button.dataset.workbenchMode, true);
});

elements.chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendReviewChat(elements.chatInput.value);
});

elements.chatInput.addEventListener("input", () => {
  elements.chatInput.style.height = "auto";
  elements.chatInput.style.height = `${Math.min(elements.chatInput.scrollHeight, 84)}px`;
});

elements.chatInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    elements.chatForm.requestSubmit();
  }
});

elements.chatSuggestions.addEventListener("click", (event) => {
  const button = event.target.closest("[data-chat-prompt]");
  if (button) sendReviewChat(button.dataset.chatPrompt);
});

elements.chatMessages.addEventListener("click", (event) => {
  const action = event.target.closest("[data-chat-action]");
  if (!action) return;
  if (action.dataset.chatAction === "clarification") {
    openDecision("Clarification requested");
    elements.reason.value = action.dataset.chatValue;
    return;
  }
  if (action.dataset.chatAction === "notes") {
    setWorkbenchMode("notes", true);
    elements.noteInput.focus();
    return;
  }
  if (action.dataset.chatAction === "submitter-response") {
    const request = activeRequest();
    const respondedAt = new Date();
    const response = "The final monitoring plan is attached. Demo Sub owns monthly override and drift reviews; thresholds above 5% trigger escalation to the clinical product owner and RAI.";
    request.status = "Team review";
    request.clarificationResolvedAt = respondedAt;
    request.clarificationResponse = response;
    request.chat.forEach((message) => {
      if (message.action?.type === "submitter-response") message.action = null;
    });
    const route = allRoutes(request).find((item) => item.name.toLowerCase().includes(request.currentTeam.toLowerCase())
      || request.currentTeam.toLowerCase().includes(item.name.toLowerCase())
      || (request.currentTeam.toLowerCase() === "rai" && /responsible ai|rai/.test(item.name.toLowerCase())));
    if (route) route.state = "In review";
    request.chat.push({ role: "submitter", text: response, createdAt: respondedAt });
    request.activity.unshift({
      title: "Clarification response received",
      copy: response,
      actor: "Demo Sub · Submitter",
      createdAt: respondedAt,
      icon: "chat",
    });
    persistReviewer("clarification-response", request);
    renderRequest();
    setWorkbenchMode("chat", true);
    showToast("Submitter response attached and team review reopened");
  }
});

elements.noteInput.addEventListener("input", () => {
  if (elements.noteInput.value.length > 800) elements.noteInput.value = elements.noteInput.value.slice(0, 800);
  elements.noteCount.textContent = elements.noteInput.value.length;
});

document.querySelector("#save-note").addEventListener("click", () => {
  const text = elements.noteInput.value.trim();
  if (!text) {
    showToast("Write a note before saving");
    elements.noteInput.focus();
    return;
  }
  activeRequest().notes.unshift({
    author: signedInUser().name,
    context: state.noteContext.label,
    text,
    createdAt: new Date(),
  });
  activeRequest().activity.unshift({
    title: "Reviewer note added",
    copy: text,
    actor: signedInUser().name,
    createdAt: new Date(),
    icon: "note",
  });
  persistReviewer("private-note", activeRequest());
  elements.noteInput.value = "";
  elements.noteCount.textContent = "0";
  renderNotes(activeRequest());
  renderActivity(activeRequest());
  showToast("Reviewer note saved");
});

document.querySelectorAll("[data-decision]").forEach((button) => {
  button.addEventListener("click", () => openDecision(button.dataset.decision));
});

elements.dialog.querySelector(".dialog-close").addEventListener("click", () => elements.dialog.close());
elements.dialog.querySelector(".secondary-button").addEventListener("click", () => elements.dialog.close());

elements.decisionForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const rationale = elements.reason.value.trim();
  if (!rationale) {
    elements.reason.focus();
    return;
  }
  elements.dialog.close();
  applyDecision(state.pendingDecision, rationale);
});

document.querySelector("#reviewer-profile").addEventListener("click", () => {
  const menu = document.querySelector("#reviewer-profile-menu");
  const open = menu.hidden;
  menu.hidden = !open;
  document.querySelector("#reviewer-profile").setAttribute("aria-expanded", String(open));
});

document.querySelector("#mobile-nav-toggle").addEventListener("click", () => {
  document.body.classList.toggle("mobile-nav-open");
});

document.querySelector("#mobile-back")?.addEventListener("click", () => {
  document.body.classList.remove("mobile-detail-open");
});

window.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    document.body.classList.remove("mobile-nav-open");
    elements.filterMenu.hidden = true;
    elements.filterButton.setAttribute("aria-expanded", "false");
  }
});

Core.guardedRender(document.querySelector("#review-detail"), "Reviewer workspace unavailable", () => {
  renderRequest();
  if (activeRequest()) setWorkbenchMode("chat", false);
  setReviewerNavCollapsed(true);
  setWorkspaceView(requests.length ? "queue" : "dashboard");
});
