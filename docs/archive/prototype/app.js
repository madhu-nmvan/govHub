const Core = window.GovHubCore;

const generalQuestions = [
  {
    key: "approvalScope",
    label: "Request type",
    prompt: "Which type of governance request are you submitting?",
    type: "select",
    options: [
      "AI proof of concept",
      "AI pilot",
      "AI production",
      "Non-AI proof of concept",
      "Non-AI pilot",
      "Non-AI production",
      "Expansion of data use",
      "Add non-AI software",
      "Add AI software",
      "Vendor contract renewal or extension",
      "Commercialization",
    ],
    aliases: {
      "ai poc": "AI proof of concept",
      poc: "AI proof of concept",
      "ai prod": "AI production",
      production: "AI production",
      pilot: "AI pilot",
    },
  },
  {
    key: "requestName",
    label: "Project or solution name",
    prompt: "What is the name of the project or solution?",
    type: "text",
    placeholder: "e.g. AI Prior Authorization Assistant",
  },
  {
    key: "requestedAction",
    label: "Development level and requested action",
    prompt: "What development level or action are you requesting now?",
    type: "select",
    options: [
      "Proof of concept",
      "Pilot",
      "Production for go-live deployment",
      "Expansion of data use",
      "Obtain or add software",
      "Vendor contract renewal or extension",
      "Commercialization",
    ],
    aliases: {
      production: "Production for go-live deployment",
      launch: "Production for go-live deployment",
      poc: "Proof of concept",
      pilot: "Pilot",
    },
  },
  {
    key: "businessPurpose",
    label: "Business objective and description",
    prompt: "Describe the business objective or problem statement, the project goals and expected outcome, and the business or healthcare process this request creates or changes.",
    type: "textarea",
    placeholder: "Business objective, current and future process, expected outcome, and why the work is needed",
  },
  {
    key: "businessImpact",
    label: "Business and stakeholder scope",
    prompt: "Which lines of business, business units, markets or states, and Carelon functions are in scope? Identify the members, providers, clients, associates, or other stakeholders directly affected.",
    type: "textarea",
    placeholder: "Lines of business, business units, markets or states, and affected stakeholders",
  },
  {
    key: "aiUse",
    label: "AI involvement",
    prompt: "Does this request involve AI, machine learning, or a large language model?",
    type: "select",
    options: [
      "Yes — AI, ML, or LLM is involved",
      "No — no AI, ML, or LLM is involved",
      "Unsure",
    ],
    aliases: {
      yes: "Yes — AI, ML, or LLM is involved",
      no: "No — no AI, ML, or LLM is involved",
    },
  },
  {
    key: "aiProfile",
    label: "AI model, capability, and decision role",
    prompt: "What model category, AI software or models, and capability type will be used? Explain whether outputs support a human decision or trigger an action without direct human involvement.",
    type: "textarea",
    placeholder: "Model category, model and version, capability type, platform, and human-in-the-loop or automated decision role",
  },
  {
    key: "dataUse",
    label: "Data scope and use",
    prompt: "What data will the solution use? Include the original source, approximate volume, PHI, PI, PFI or other sensitive categories, whether production, synthetic, or de-identified data is involved, and how the data will be used.",
    type: "textarea",
    placeholder: "Data categories, source, volume, environment, recipients, permitted use, and any model-training use",
  },
  {
    key: "delivery",
    label: "Hosting, vendor, and offshore scope",
    prompt: "What is the target hosting or deployment environment? Identify every vendor or third party, any external or internet-facing connection, and all planned nearshore or offshore access.",
    type: "textarea",
    placeholder: "Cloud or on-prem environment, vendor names, external connectivity, and offshore locations",
  },
  {
    key: "securityExposure",
    label: "Access and security controls",
    prompt: "Who or what will access the application, APIs, systems, and data? Describe authentication, MFA, permissions, service or agent identities, external ingress, and any known security risk.",
    type: "textarea",
    placeholder: "Users and services, authentication, access level, APIs, logging, and known risk",
  },
  {
    key: "ownershipTiming",
    label: "Request owners and anticipated date",
    prompt: "Who submitted the request, who are the request, business, and technical owners, and what is the anticipated pilot, production, go-live, or contract date?",
    type: "textarea",
    placeholder: "Submitter, request owner, business owner, technical owner, sponsoring organization, and anticipated date",
  },
  {
    key: "readiness",
    label: "Prior reviews and architecture readiness",
    prompt: "Has this project been submitted to GovHub or another governance process before? Provide relevant GOV, APM, ESG, SIR, CIR, or RAI identifiers, describe the architectural impact, and list the solution, architecture, workflow, or data-flow evidence available.",
    type: "textarea",
    placeholder: "Prior review IDs, architecture impact, assigned architect, approval status, and available diagrams or evidence",
  },
];

const documentAutofillTemplate = {
  fileName: "AI-Prior-Authorization-Request-Brief.docx",
  fields: {
    requestedAction: {
      score: 90,
      answer: "Production for go-live deployment",
    },
    businessPurpose: {
      score: 90,
      answer: "The AI Prior Authorization Assistant will summarize relevant clinical and benefit information and provide recommendation support to utilization-management nurses. A licensed nurse remains responsible for the final action. The intended outcome is faster, more consistent preparation of authorization reviews. Failure or misuse could present incomplete evidence, create delay, or improperly influence a nurse’s review.",
    },
    businessImpact: {
      score: 20,
      answer: "The initial deployment will support utilization management. Stakeholders may include members, providers, and associates in selected markets. Specific lines of business, business units, states, and measurable benefit or adverse impacts are still being confirmed.",
    },
    aiUse: {
      score: 90,
      answer: "Yes — AI, ML, or LLM is involved",
    },
    aiProfile: {
      score: 90,
      answer: "A generative-AI summarization capability using a vendor-hosted large language model in an Elevance-managed Azure environment. The model and orchestration layer are new software and have not previously been approved for this production use. Retrieval-augmented generation grounds responses in approved clinical and benefit sources; the model will not make final authorization decisions.",
    },
    dataUse: {
      score: 90,
      answer: "The solution uses PHI, PI, claims and clinical information, provider information, and company-confidential benefit-policy content. Production data is used only for in-session retrieval and summarization and will not train or fine-tune the model. Approved enterprise sources remain the systems of record.",
    },
    delivery: {
      score: 90,
      answer: "Production deployment in an Elevance-managed Microsoft Azure tenant using a third-party model provider. The nurse application is internally authenticated, while controlled vendor APIs create an external connection. An offshore support team in India will provide monitored operational support and may receive least-privilege system access.",
    },
    securityExposure: {
      score: 90,
      answer: "Utilization-management nurses use SSO and MFA. Service identities authenticate through managed credentials, privileged support uses just-in-time access, and prompts, retrieved sources, generated summaries, overrides, and administrative actions are logged. Approval is requested for the residual risk of inaccurate or incomplete generated summaries despite grounding, human review, monitoring, and rollback controls.",
    },
    ownershipTiming: {
      score: 90,
      answer: "Requester: Demo Sub, Utilization Management Product. Accountable business owner: Demo Business Owner. Technical owner: Demo Technical Owner. Data owner: Demo Data Owner. Clinical accountable leader: Demo Clinical Owner. The Carelon Utilization Management organization is sponsoring the request, with production go-live targeted for October 15, 2026.",
    },
    readiness: {
      score: 90,
      answer: "Broad production architecture impact: new Azure services, vendor-model connectivity, enterprise clinical and claims data retrieval, a new ingestion path, and a new audit store. The software is not previously approved; the ESG Request and DOTS reviews are in progress. Solution architecture, data-flow, threat-model, model-card, and rollback diagrams are ready for review. No prior GovHub production approval exists.",
    },
  },
};

const teamQuestions = [
  {
    key: "aiGovernance",
    routeLabel: "RAI",
    routeRole: "Approver/Rejector",
    label: "AI purpose, capability, and impact",
    prompt: "Is this a new AI solution or an enhancement? If it is an enhancement, provide the Registry model number. Describe the intended purpose, affected stakeholders, primary role, AI capability type, and any regulated areas or decisions the solution will influence.",
    type: "textarea",
    teams: ["RAI"],
    placeholder: "New solution or enhancement, Registry number, intended purpose, stakeholders, capability, and decision impact",
    applies: (flags) => flags.ai,
  },
  {
    key: "aiValidationEvidence",
    routeLabel: "RAI",
    routeRole: "Approver/Rejector",
    label: "AI risk, autonomy, and monitoring",
    prompt: "Will AI outputs make or influence decisions affecting users, members, or providers? Describe potential harm, bias or unfairness, explainability, human oversight, downstream actions, external tools or APIs, monitoring and revalidation triggers, runtime guardrails, logging, and the level of control over autonomous behavior.",
    type: "textarea",
    teams: ["RAI"],
    placeholder: "Decision impact, harm, fairness, explainability, oversight, autonomy, tools, monitoring, guardrails, and logging",
    applies: (flags) => flags.ai,
  },
  {
    key: "raiCredo",
    routeLabel: "Compliance-Tech",
    routeRole: "Approver/Rejector",
    label: "Technology compliance triggers",
    prompt: "Does the request create regulatory or reputational risk, use a vendor, deploy to a hosted environment, collect or maintain PHI, PI, or PFI, involve AI, change a regulated function, or create compliance, audit, or contractual impact if the technology fails or is misused? Explain every applicable trigger.",
    type: "textarea",
    teams: ["Compliance-Tech"],
    placeholder: "Regulatory or reputational risk, vendor, deployment, protected data, AI, regulated function, and failure impact",
    applies: (flags) => flags.regulated || flags.vendor || flags.ai || flags.protectedData,
  },
  {
    key: "dataPrivacy",
    routeLabel: "Privacy",
    routeRole: "Approver/Rejector",
    label: "Privacy impact assessment",
    prompt: "Identify the data types, permitted use, original sources, approximate number of individuals, minimum-necessary limits, non-production use, countries where data is accessed, third parties receiving or housing data, BAA or Data Protection Agreement status, retention, and protections in transit and at rest.",
    type: "textarea",
    teams: ["Privacy"],
    placeholder: "Data types and use, source, volume, minimization, environments, countries, third parties, agreements, retention, and protection",
    applies: (flags) => flags.dataUse,
  },
  {
    key: "securityControls",
    routeLabel: "InfoSec-Office",
    routeRole: "Approver/Rejector",
    label: "Data protection and access controls",
    prompt: "Does the application store, process, or transmit regulated data? Describe data storage and classification, encryption and key management, AD or Okta authentication, MFA, roles and least privilege, service accounts, MCP or A2A authentication, and API authorization and rate limiting.",
    type: "textarea",
    teams: ["InfoSec-Office"],
    placeholder: "Data scope, storage, encryption, keys, authentication, MFA, permissions, service identities, MCP/A2A, and API controls",
    applies: (flags) => flags.security || flags.production || flags.identity || flags.payment || (flags.vendor && flags.protectedData),
  },
  {
    key: "securityOperations",
    routeLabel: "InfoSec-Office",
    routeRole: "Approver/Rejector",
    label: "Application and AI security testing",
    prompt: "Describe tenant and environment isolation, controls for AI agents and autonomous workflows, prevention of prompt injection and data leakage, model input and output monitoring, guardrails for sensitive systems or high-risk actions, security logging and SIEM integration, and completed SAST, DAST, or penetration testing.",
    type: "textarea",
    teams: ["InfoSec-Office"],
    placeholder: "Isolation, agent controls, prompt-injection protection, monitoring, guardrails, logging, SIEM, and security-test results",
    applies: (flags) => flags.security || flags.production || flags.external || flags.vendor,
  },
  {
    key: "architectureEvidence",
    routeLabel: "Enterprise Architecture",
    routeRole: "Informed",
    label: "Architecture ownership and documentation",
    prompt: "Is an architect assigned? Is the solution already documented, where is that documentation stored, and do you need assistance or assignment of architecture resources?",
    type: "textarea",
    teams: ["Enterprise Architecture"],
    placeholder: "Assigned architect, documentation location, and architecture-support needs",
    applies: (flags) => flags.production || flags.cloud || flags.external || flags.architectureChange || flags.enterpriseData || flags.newSoftware || flags.onPrem,
  },
  {
    key: "esgRequest",
    routeLabel: "Procurement",
    routeRole: "Approver/Rejector",
    label: "Procurement and supplier intake",
    prompt: "Identify the business owner, project name, project description and justification, contract start and end dates, category and sourcing objective, estimated contract value and budget status, supplier, sensitive information, offshore services, AI capabilities, system or data access, commercialization plans, and required intellectual-property control.",
    type: "textarea",
    teams: ["Procurement"],
    placeholder: "Owner, project, justification, dates, category, value, supplier, sensitive data, offshore and AI scope, access, commercialization, and IP",
    applies: (flags) => flags.vendor || flags.newSoftware,
  },
  {
    key: "launchRegulatory",
    routeLabel: "Catalyst",
    routeRole: "Approver/Rejector",
    label: "Initiative scope and stakeholder impact",
    prompt: "Provide the project title, accountable business and clinical leads, target go-live date, prior governance reviews, initiative purpose and process, lines of business, states or markets, impacted customers and stakeholders, affected business functions, vendors, pilot status, PHI or PII use, and commercialization plans.",
    type: "textarea",
    teams: ["Catalyst"],
    placeholder: "Title, leaders, date, prior reviews, purpose, markets, stakeholders, functions, vendors, pilot, protected data, and commercialization",
    applies: (flags) => flags.productLaunch || flags.regulated || flags.memberProvider || flags.commercialization || flags.novel || flags.clinical || flags.federalFep || flags.federalFgs || flags.federalNgs || flags.wellpointFederal,
  },
  {
    key: "launchCommunications",
    routeLabel: "Catalyst",
    routeRole: "Approver/Rejector",
    label: "Regulated functions and review materials",
    prompt: "Is Utilization Management involved, which UM functions apply, are claims edits involved, and is the initiative tied to Carelon? Identify the affected Carelon businesses and attach the materials needed to explain the project and support Catalyst review.",
    type: "textarea",
    teams: ["Catalyst"],
    placeholder: "UM and claims functions, Carelon relationship and businesses, and supporting review materials",
    applies: (flags) => flags.productLaunch || flags.memberProvider || flags.outboundCommunication || flags.regulated,
  },
  {
    key: "vendorOffshore",
    routeLabel: "InfoSec-VSRM",
    routeRole: "Approver/Rejector",
    label: "Vendor security review",
    prompt: "Provide the vendor legal name and contacts, services and data flows, business and contract owners, HITRUST or SOC 2 status, employee/member/provider data involved, PHI, PII, PFI or sensitive data accessed and stored, record volume, hosted applications, internet or mobile exposure, fourth parties, network access, data-storage locations, offshore personnel, availability and integrity impact, and breach history.",
    type: "textarea",
    teams: ["InfoSec-VSRM"],
    placeholder: "Vendor identity, contacts, services, certifications, data, volume, applications, fourth parties, connections, locations, resilience, and breaches",
    applies: (flags) => flags.vendor || flags.offshore,
  },
  {
    key: "offshoreForm",
    routeLabel: "OAGC",
    routeRole: "Approver/Rejector",
    label: "Offshore governance details",
    prompt: "Identify the offshore provider and work locations, whether the work is new or transitioned, the functions performed, start date, lines of business, systems and environments accessed, production or non-production data, PHI or PII types, access and data-protection controls, monitoring, workflow diagrams, member or provider interactions, governance and sourcing IDs, business owners, and expected cost savings.",
    type: "textarea",
    teams: ["OAGC"],
    placeholder: "Provider, locations, work, dates, LOBs, systems, environments, data, controls, diagrams, interactions, IDs, owners, and savings",
    applies: (flags) => flags.offshore,
  },
];

const teamQuestionAutofillRules = [
  {
    key: "aiGovernance",
    sourceKeys: ["aiProfile", "dataUse", "securityExposure", "ownershipTiming"],
    derive: (a) => `${a.aiProfile} Source-of-truth content and data restrictions: ${a.dataUse} Oversight and controls: ${a.securityExposure} Accountable ownership and timing: ${a.ownershipTiming}`,
  },
  {
    key: "aiValidationEvidence",
    sourceKeys: ["businessPurpose", "aiProfile", "securityExposure", "readiness", "ownershipTiming"],
    derive: (a) => `Intended outcome and material failure risk: ${a.businessPurpose} Model, grounding, and approval status: ${a.aiProfile} Monitoring, audit, and rollback controls: ${a.securityExposure} Available validation and architecture evidence: ${a.readiness} Accountable approvers and production timing: ${a.ownershipTiming}`,
  },
  {
    key: "dataPrivacy",
    sourceKeys: ["dataUse", "delivery", "ownershipTiming"],
    derive: (a) => `Data scope and permitted use: ${a.dataUse} Hosting, recipients, and external access: ${a.delivery} Accountable owners: ${a.ownershipTiming} Retention and agreement evidence will be confirmed in the linked privacy review.`,
  },
  {
    key: "securityControls",
    sourceKeys: ["delivery", "securityExposure", "ownershipTiming"],
    derive: (a) => `Environment and access boundary: ${a.delivery} Identity, logging, testing, and residual-risk controls: ${a.securityExposure} Control owners and target timing: ${a.ownershipTiming}`,
  },
  {
    key: "securityOperations",
    sourceKeys: ["businessPurpose", "delivery", "securityExposure", "readiness", "ownershipTiming"],
    derive: (a) => `Failure and misuse impact: ${a.businessPurpose} Production, vendor, and offshore operating boundary: ${a.delivery} Detection, logging, access, monitoring, and rollback controls: ${a.securityExposure} Architecture, threat-model, and recovery evidence: ${a.readiness} Operational owners and target date: ${a.ownershipTiming}`,
  },
  {
    key: "architectureEvidence",
    sourceKeys: ["delivery", "readiness", "businessPurpose", "ownershipTiming"],
    derive: (a) => `Solution and changed process: ${a.businessPurpose} Deployment context: ${a.delivery} Architecture impact, prior reviews, and documentation: ${a.readiness} Assigned owners and timing: ${a.ownershipTiming}`,
  },
  {
    key: "esgRequest",
    sourceKeys: ["businessPurpose", "requestedAction", "aiProfile", "dataUse", "delivery", "readiness", "ownershipTiming"],
    derive: (a) => `Project description and justification: ${a.businessPurpose} Requested lifecycle: ${a.requestedAction}. AI or software scope: ${a.aiProfile} Sensitive information: ${a.dataUse} Supplier, environment, and offshore scope: ${a.delivery} Prior approval and evidence status: ${a.readiness} Business ownership and dates: ${a.ownershipTiming}`,
  },
  {
    key: "vendorOffshore",
    sourceKeys: ["delivery", "dataUse", "securityExposure", "ownershipTiming"],
    derive: (a) => `Vendor and work-location scope: ${a.delivery} Data and system scope: ${a.dataUse} Access protections, monitoring, and incident controls: ${a.securityExposure} Business ownership and timing: ${a.ownershipTiming}`,
  },
];

const autoPopulationRules = [
  {
    key: "reviewScope",
    label: "Request type and lifecycle",
    prompt: "What type of governance request is this, and is the requested action a proof of concept, pilot, production deployment, data-use expansion, software request, vendor renewal, or commercialization?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => `${a.approvalScope || "Scope pending"} · ${a.requestedAction || "Action pending"}`,
  },
  {
    key: "requestContext",
    label: "Project name and business objective",
    prompt: "What is the project or solution name, what business objective or problem does it address, and what process and outcome are expected?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => `${a.requestName || "Request name pending"} · ${a.businessPurpose || "Purpose pending"}`,
  },
  {
    key: "actionTiming",
    label: "Owners and anticipated date",
    prompt: "Who submitted and owns the request, which accountable business and technical leaders are assigned, and what pilot, production, go-live, or contract date is anticipated?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => `${a.requestedAction || "Action pending"} · ${a.ownershipTiming || "Owners and timing pending"}`,
  },
  {
    key: "stakeholderScope",
    label: "Business and stakeholder scope",
    prompt: "Which lines of business, business units, Carelon functions, markets or states, members, providers, clients, associates, and other stakeholders are affected?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => a.businessImpact || "Pending",
  },
  {
    key: "aiScope",
    label: "AI model, capability, and decision role",
    prompt: "Does the request use AI, ML, or an LLM, what model category and capability are proposed, and do outputs support a human decision or trigger an automated action?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => `${a.aiUse || "AI involvement pending"} · ${a.aiProfile || "Model profile pending"}`,
  },
  {
    key: "dataScope",
    label: "Data classification, source, and use",
    prompt: "What data categories are used, what is their original source and approximate volume, where are they processed, and are production, synthetic, de-identified, PHI, PI, PFI, or other sensitive data involved?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => a.dataUse || "Pending",
  },
  {
    key: "deploymentScope",
    label: "Hosting, vendor, and offshore scope",
    prompt: "Where is the solution hosted or deployed, which vendors or third parties are involved, and will it be internet-facing, externally connected, or accessed from an offshore or outside-US location?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => a.delivery || "Pending",
  },
  {
    key: "controlReadiness",
    label: "Access, architecture, and evidence readiness",
    prompt: "Who or what can access the solution, which security controls apply, what architectural impact exists, which prior governance identifiers are available, and what solution, workflow, architecture, or data-flow evidence is ready?",
    type: "textarea",
    teams: ["All routed teams"],
    derive: (a) => `${a.securityExposure || "Security controls pending"} · ${a.readiness || "Architecture and evidence pending"}`,
  },
];

const questionnaireProfiles = [
  {
    routeLabel: "RAI",
    name: "RAI · Credo assessment",
    role: "Approver/Rejector",
    group: "governance",
    sla: "60 calendar days",
    totalFields: 12,
    deduplicatedFields: 4,
    questionKeys: ["aiGovernance", "aiValidationEvidence"],
    reason: "Responsible AI review through Credo, covering impact, risk, oversight, explainability, monitoring, and validation.",
  },
  {
    routeLabel: "Compliance-Tech",
    name: "Compliance-Tech",
    role: "Approver/Rejector",
    group: "governance",
    sla: "15 calendar days",
    totalFields: 7,
    deduplicatedFields: 6,
    questionKeys: ["raiCredo"],
    reason: "Technology-compliance review of regulatory, reputational, contractual, audit, and regulated-function risk.",
  },
  {
    routeLabel: "Privacy",
    name: "Privacy",
    role: "Approver/Rejector",
    group: "governance",
    sla: "20 business days",
    totalFields: 10,
    deduplicatedFields: 4,
    questionKeys: ["dataPrivacy"],
    reason: "Privacy impact review of data sources, permitted use, minimization, agreements, retention, locations, and safeguards.",
  },
  {
    routeLabel: "InfoSec-Office",
    name: "InfoSec-Office",
    role: "Approver/Rejector",
    group: "solution",
    sla: "30 calendar days",
    totalFields: 13,
    deduplicatedFields: 5,
    questionKeys: ["securityControls", "securityOperations"],
    reason: "Information-security review of data protection, identity, APIs, AI controls, logging, monitoring, and testing.",
  },
  {
    routeLabel: "Enterprise Architecture",
    name: "Enterprise Architecture",
    role: "Informed",
    group: "solution",
    sla: "21 calendar days",
    totalFields: 4,
    deduplicatedFields: 3,
    questionKeys: ["architectureEvidence"],
    reason: "Architecture review of ownership, solution documentation, integrations, data flows, and resource needs.",
  },
  {
    routeLabel: "Procurement",
    name: "Procurement · ESG Request process",
    role: "Approver/Rejector",
    group: "governance",
    sla: "45 calendar days",
    totalFields: 12,
    deduplicatedFields: 3,
    questionKeys: ["esgRequest"],
    reason: "Supplier and software review through the ESG Request process, including contracting, budget, data, AI, offshore, and IP scope.",
  },
  {
    routeLabel: "Catalyst",
    name: "Catalyst",
    role: "Approver/Rejector",
    group: "governance",
    sla: "30 calendar days",
    totalFields: 11,
    deduplicatedFields: 3,
    questionKeys: ["launchRegulatory", "launchCommunications"],
    reason: "Business-unit and regulatory review of markets, stakeholders, healthcare functions, go-live scope, and review materials.",
  },
  {
    routeLabel: "InfoSec-VSRM",
    name: "InfoSec-VSRM",
    role: "Approver/Rejector",
    group: "solution",
    sla: "30 calendar days",
    totalFields: 12,
    deduplicatedFields: 1,
    questionKeys: ["vendorOffshore"],
    reason: "Vendor security review of corporate details, services, certifications, data access, hosting, fourth parties, and resilience.",
  },
  {
    routeLabel: "OAGC",
    name: "OAGC · Offshore form",
    role: "Approver/Rejector",
    group: "governance",
    sla: "28 business days",
    totalFields: 9,
    deduplicatedFields: 1,
    questionKeys: ["offshoreForm"],
    reason: "Offshore governance through the OAGC form, covering provider, locations, functions, systems, data, controls, owners, and savings.",
  },
];

const governanceRoutes = [
  {
    id: "ai-program",
    name: "AI Program Office",
    group: "primary",
    sla: "7 business days",
    reason: "Required when the request involves AI, ML, LLMs, or obtaining AI software.",
    applies: (f) => f.ai,
  },
  {
    id: "cloud-intake",
    name: "Cloud Adoption & Cloud Intake",
    group: "primary",
    sla: "100 calendar days",
    reason: "Activated when the target environment is an Elevance cloud instance and the request is for production.",
    applies: (f) => f.cloud && f.production,
  },
  {
    id: "enterprise-architecture",
    name: "Enterprise Architecture",
    group: "primary",
    sla: "SLA not specified",
    reason: "Activated when the request enables a new or altered business process or capability.",
    applies: (f) => f.architectureChange,
  },
  {
    id: "eda-arb",
    name: "Enterprise Data Analytics Architecture Review Board (ARB)",
    group: "primary",
    sla: "10 calendar days",
    reason: "Activated for enterprise data-platform access, new ingestion, database migration, or material data-architecture change.",
    applies: (f) => f.enterpriseData,
  },
  {
    id: "esg",
    name: "ESG Request process",
    group: "conditional",
    sla: "45 calendar days",
    reason: "The ESG Request process is required for pilot or production use of new, vendor-provided, or not-previously-approved software.",
    applies: (f) => (f.pilot || f.production) && f.newSoftware,
  },
  {
    id: "on-prem",
    name: "On-Prem/Private Hosting",
    group: "primary",
    sla: "7 calendar days",
    reason: "Activated for production deployment in Elevance-hosted, private-hosting, or Kyndryl-managed environments.",
    applies: (f) => f.production && f.onPrem,
  },
  {
    id: "cloud-security",
    name: "InfoSec - Cloud Security",
    group: "primary",
    sla: "30 calendar days",
    reason: "Activated for production cloud deployment and cloud-security review.",
    applies: (f) => f.production && f.cloud,
  },
  {
    id: "cyber-threat",
    name: "InfoSec - Cybersecurity Threat Management",
    group: "primary",
    sla: "SLA not specified",
    reason: "Included in the document’s production technology Solution Review for threat-management assessment.",
    applies: (f) => f.production,
  },
  {
    id: "disaster-recovery",
    name: "InfoSec - Disaster Recovery (App Security)",
    group: "primary",
    sla: "SLA not specified",
    reason: "Included in the document’s production technology Solution Review for application recovery and resilience assessment.",
    applies: (f) => f.production,
  },
  {
    id: "esa",
    name: "InfoSec - Enterprise Security Architecture",
    group: "primary",
    sla: "30 calendar days",
    reason: "Activated for production architecture, cloud services, external connections, and data-flow review.",
    applies: (f) => f.production,
  },
  {
    id: "iam",
    name: "InfoSec - Identity and Access Management",
    group: "primary",
    sla: "30 calendar days",
    reason: "Activated when users, services, agents, privileged actions, credentials, APIs, MCP, or A2A require identity controls.",
    applies: (f) => f.identity,
  },
  {
    id: "info-sec",
    name: "InfoSec - Information Security Office",
    group: "primary",
    sla: "30 calendar days",
    reason: "Activated for production requests and explicit security-risk or control exceptions.",
    applies: (f) => f.production || f.security,
  },
  {
    id: "vsrm",
    name: "InfoSec - Vendor Security Risk Management (VSRM)",
    group: "primary",
    sla: "30 calendar days",
    reason: "Activated when a named vendor or delegate will access protected or sensitive information.",
    applies: (f) => f.vendor && f.protectedData,
  },
  {
    id: "rai",
    name: "Credo · Responsible AI assessment",
    group: "conditional",
    sla: "60 calendar days",
    reason: "AI, ML, and LLM requests complete the Credo responsible AI assessment process.",
    applies: (f) => f.ai,
  },
  {
    id: "legal-ai",
    name: "Legal - Technology-AI",
    group: "conditional",
    sla: "30 calendar days",
    reason: "Activated when the request involves AI, ML, or an LLM.",
    applies: (f) => f.ai,
  },
  {
    id: "clinical",
    name: "Clinical Partnership Review",
    group: "conditional",
    sla: "28 calendar days",
    reason: "Activated when a partner or vendor uses clinical data or supports clinical member-facing functions.",
    applies: (f) => f.vendor && f.clinical,
  },
  {
    id: "compliance-tech",
    name: "Compliance - Technology",
    group: "conditional",
    sla: "10 business days",
    reason: "Activated when at least two documented triggers apply: reputational risk, vendor, deployed technology, protected data, AI, regulated-function change, or compliance/contract failure impact.",
    applies: (f) => [f.reputationalRisk, f.vendor, f.deployed, f.protectedData, f.ai, f.regulated, f.security].filter(Boolean).length >= 2,
  },
  {
    id: "corporate-comms",
    name: "Corporate Communications",
    group: "conditional",
    sla: "14 calendar days",
    reason: "Activated for production changes with a significant new stakeholder benefit or potentially adverse member, provider, or customer impact.",
    applies: (f) => f.production && (f.stakeholderBenefit || f.adverseStakeholder),
  },
  {
    id: "privacy",
    name: "Privacy - PIA",
    group: "conditional",
    sla: "5 business days",
    reason: "Activated when protected information is used, maintained, sent to, or received from an external entity.",
    applies: (f) => f.protectedData || f.externalData,
  },
  {
    id: "legal-data",
    name: "Legal - Data Governance & Privacy",
    group: "conditional",
    sla: "15 calendar days",
    reason: "Activated when PHI, PI, or PFI is used or protected information is exchanged with an external entity.",
    applies: (f) => f.protectedData || f.externalData,
  },
  {
    id: "due",
    name: "Data Use Enablement (DUE)",
    group: "conditional",
    sla: "10 business days",
    reason: "Activated for MCID/Proxy ID, production novel use, regulator or stakeholder impact, sensitive vendor access, or external data release.",
    applies: (f) => f.mcidProxy || (f.production && f.novel) || f.regulated || f.stakeholderBenefit || (f.vendor && f.protectedData) || f.externalData,
  },
  {
    id: "edom",
    name: "Enterprise Delegation Oversight Management (EDOM)",
    group: "conditional",
    sla: "60 calendar days",
    reason: "Activated for delegates or vendors with protected data, member/provider impact, healthcare operations, or digital-health responsibility.",
    applies: (f) => f.vendor && (f.protectedData || f.memberProvider || f.healthcareOperation),
  },
  {
    id: "fep",
    name: "Anthem Federal Employees Program (FEP)",
    group: "conditional",
    sla: "7 business days",
    reason: "Activated for production deployment to the Anthem Federal Employee Program.",
    applies: (f) => f.production && f.federalFep,
  },
  {
    id: "fgs",
    name: "Federal Government Solutions (FGS) Home Office",
    group: "conditional",
    sla: "7 business days",
    reason: "Activated for production deployment to Federal Government Solutions.",
    applies: (f) => f.production && f.federalFgs,
  },
  {
    id: "ngs",
    name: "National Government Solutions (NGS)",
    group: "conditional",
    sla: "7 business days",
    reason: "Activated for production deployment to Commercial NGS.",
    applies: (f) => f.production && f.federalNgs,
  },
  {
    id: "wellpoint",
    name: "WellPoint Federal",
    group: "conditional",
    sla: "7 business days",
    reason: "Activated for production deployment to WellPoint Federal.",
    applies: (f) => f.production && f.wellpointFederal,
  },
  {
    id: "catalyst",
    name: "Catalyst-LPAC Business Unit/Regulatory Review",
    group: "conditional",
    sla: "30 calendar days",
    reason: "Activated when a healthcare operation is created or changed and vendor, software, offshore, member/provider, or decision-impact triggers apply.",
    applies: (f) => f.healthcareOperation && (f.vendor || f.newSoftware || f.offshore || f.memberProvider || f.regulated),
  },
  {
    id: "legal-novel",
    name: "Legal - Technology-Novel or High Risk Tech",
    group: "conditional",
    sla: "60 calendar days",
    reason: "Activated for novel or high-risk technology, unique deployment, or a new or altered business capability.",
    applies: (f) => f.novel || f.architectureChange,
  },
  {
    id: "legal-commercialization",
    name: "Legal - Technology-Commercialization",
    group: "conditional",
    sla: "120 calendar days",
    reason: "Activated when external clients use the solution, client data flows through it, or it is material to a delivered product or service.",
    applies: (f) => f.commercialization || f.externalClient,
  },
  {
    id: "legal-ip",
    name: "Legal - Intellectual Property",
    group: "conditional",
    sla: "60 calendar days",
    reason: "Activated for commercialization, external disclosure, or potentially novel or protectable innovation.",
    applies: (f) => f.commercialization || f.externalClient || f.novel,
  },
  {
    id: "occo",
    name: "Outbound Comm Compliance (OCCO)",
    group: "conditional",
    sla: "14 business days",
    reason: "Activated for production member/provider impact involving calls, texts, faxes, outreach, scripts, or do-not-call controls.",
    applies: (f) => f.production && f.memberProvider && f.outboundCommunication,
  },
  {
    id: "pci",
    name: "InfoSec - Payment Card Industry (PCI)",
    group: "conditional",
    sla: "30 calendar days",
    reason: "Activated when debit or credit card data is processed, transmitted, stored, or used in non-production.",
    applies: (f) => f.payment,
  },
  {
    id: "offshore",
    name: "Offshore form · OAGC",
    group: "conditional",
    sla: "28 business days",
    reason: "The Offshore form is required for new offshore resources, onshore-to-offshore moves, expanded offshore duties, or transfers between offshore teams.",
    applies: (f) => f.offshore,
  },
  {
    id: "procurement",
    name: "Procurement & Legal - Procurement",
    group: "conditional",
    sla: "SLA TBD",
    reason: "Activated when a vendor supports development or delivers the solution.",
    applies: (f) => f.vendor,
  },
];

const pageLoadedAt = new Date();
const defaultRequestThreads = [
  {
    id: "prior-auth",
    title: "AI Prior Authorization Assistant",
    status: "Intake in progress",
    statusKey: "in_progress",
    updatedAt: pageLoadedAt,
    archived: false,
  },
  {
    id: "claims-copilot",
    title: "Claims Triage Copilot",
    status: "Team review",
    statusKey: "in_progress",
    updatedAt: new Date(pageLoadedAt.getTime() - 2 * 24 * 60 * 60 * 1000),
    archived: false,
  },
  {
    id: "model-risk",
    title: "Vendor Model Risk Review",
    status: "Waiting for information",
    statusKey: "in_progress",
    updatedAt: new Date(pageLoadedAt.getTime() - 42 * 24 * 60 * 60 * 1000),
    archived: false,
  },
  {
    id: "provider-directory",
    title: "Provider Directory Assistant",
    status: "Approved · Final decision",
    statusKey: "approved",
    updatedAt: new Date(pageLoadedAt.getTime() - 105 * 24 * 60 * 60 * 1000),
    archived: true,
  },
  {
    id: "care-guidance",
    title: "Care Guidance Automation",
    status: "Declined · Final decision",
    statusKey: "rejected",
    updatedAt: new Date(pageLoadedAt.getTime() - 410 * 24 * 60 * 60 * 1000),
    archived: true,
  },
];

function emptySubmitterState() {
  return {
    phase: "idle",
    currentIndex: 0,
    answers: {},
    autoAnswers: {},
    autoAnswerOverrides: {},
    teamAutofill: {},
    teamFollowupTotal: 0,
    documentAutofill: null,
    activeForm: "general",
    intakeStartedAt: null,
    intakeCompletedAt: null,
    reviewStartedAt: null,
    submittedAt: null,
    sentForApprovalAt: null,
    teamDecisionsAt: null,
    finalDecisionAt: null,
  };
}

function normalizeAnswerRecord(value) {
  return Object.entries(Core.object(value)).reduce((record, [key, answer]) => {
    const safeKey = Core.id(key, "answer");
    const safeAnswer = Core.text(answer);
    if (safeAnswer) record[safeKey] = safeAnswer;
    return record;
  }, {});
}

function normalizeSubmitterState(value) {
  const source = Core.object(value);
  const validPhases = new Set(["idle", "general", "teams", "review", "submitted", "decided"]);
  const dateOrNull = (entry) => entry ? Core.date(entry) : null;
  const documentSource = Core.object(source.documentAutofill, null);
  return {
    phase: validPhases.has(source.phase) ? source.phase : "idle",
    currentIndex: Core.number(source.currentIndex, 0, 0),
    answers: normalizeAnswerRecord(source.answers),
    autoAnswers: normalizeAnswerRecord(source.autoAnswers),
    autoAnswerOverrides: Object.entries(Core.object(source.autoAnswerOverrides)).reduce((record, [key, enabled]) => ({ ...record, [Core.id(key, "answer")]: Core.boolean(enabled) }), {}),
    teamAutofill: Object.entries(Core.object(source.teamAutofill)).reduce((record, [key, detail]) => ({ ...record, [Core.id(key, "answer")]: Core.object(detail) }), {}),
    teamFollowupTotal: Core.number(source.teamFollowupTotal, 0, 0),
    documentAutofill: documentSource ? {
      fileName: Core.text(documentSource.fileName, "Uploaded request brief"),
      fields: Object.entries(Core.object(documentSource.fields)).reduce((record, [key, detail]) => ({
        ...record,
        [Core.id(key, "answer")]: { score: Core.number(detail?.score, 0, 0, 100) },
      }), {}),
    } : null,
    activeForm: Core.id(source.activeForm, "general"),
    intakeStartedAt: dateOrNull(source.intakeStartedAt),
    intakeCompletedAt: dateOrNull(source.intakeCompletedAt),
    reviewStartedAt: dateOrNull(source.reviewStartedAt),
    submittedAt: dateOrNull(source.submittedAt),
    sentForApprovalAt: dateOrNull(source.sentForApprovalAt),
    teamDecisionsAt: dateOrNull(source.teamDecisionsAt),
    finalDecisionAt: dateOrNull(source.finalDecisionAt),
  };
}

const requestThreads = Core.collection("submitter.requests", defaultRequestThreads, (request, index) => ({
  id: Core.id(request.id, `request-${index + 1}`),
  reference: Core.text(request.reference, `GOV-${new Date().getFullYear()}-${String(index + 142).padStart(4, "0")}`),
  title: Core.text(request.title, `Governance request ${index + 1}`),
  status: Core.text(request.status, "Not started"),
  statusKey: ["in_progress", "approved", "rejected"].includes(request.statusKey) ? request.statusKey : "in_progress",
  updatedAt: Core.date(request.updatedAt, pageLoadedAt),
  archived: Core.boolean(request.archived),
  session: request.session ? normalizeSubmitterState(request.session) : null,
  conversationHtml: Core.text(request.conversationHtml),
}));

let activeRequestId = Core.resolve("submitter.activeRequestId", defaultRequestThreads[0].id, (value) => Core.id(value, defaultRequestThreads[0].id));
if (!requestThreads.some((request) => request.id === activeRequestId)) activeRequestId = requestThreads[0]?.id || null;
const activeSession = requestThreads.find((request) => request.id === activeRequestId)?.session;
const state = normalizeSubmitterState(activeSession || Core.resolve("submitter.state", emptySubmitterState()));

const conversation = document.querySelector("#conversation");
const conversationInner = document.querySelector("#conversation-inner");
const composer = document.querySelector("#composer");
const messageInput = document.querySelector("#message-input");
const suggestions = document.querySelector("#suggestions");
const formDrawer = document.querySelector("#form-drawer");
const formToggle = document.querySelector("#form-toggle");
const formSelect = document.querySelector("#form-select");
const formSelectTrigger = document.querySelector("#form-select-trigger");
const formSelectLabel = document.querySelector("#form-select-label");
const formSelectMenu = document.querySelector("#form-select-menu");
const formPicker = document.querySelector("#form-picker");
const drawerSyncNote = document.querySelector("#drawer-sync-note");
const detailsForm = document.querySelector("#details-form");
const formFields = document.querySelector("#form-fields");
const appShell = document.querySelector("#app-shell");
const statusWrap = document.querySelector(".status-wrap");
const statusToggle = document.querySelector("#status-toggle");
const statusPanel = document.querySelector("#status-panel");
const approvalRail = document.querySelector(".approval-rail");
const toast = document.querySelector("#toast");
const sidebarToggle = document.querySelector("#sidebar-toggle");
const archiveToggle = document.querySelector("#archive-toggle");
const archiveList = document.querySelector("#archive-list");
const profileToggle = document.querySelector("#profile-toggle");
const profileMenu = document.querySelector("#profile-menu");
const attachButton = document.querySelector("#attach-button");
const attachmentMenu = document.querySelector("#attachment-menu");
const uploadDropzone = document.querySelector("#upload-dropzone");
const documentUpload = document.querySelector("#document-upload");
let selectedApprovalStageId = "stage-intake";
let renderedStatusPhase = null;

function syncApprovalRailState() {
  approvalRail.querySelectorAll("[data-stage-target]").forEach((button) => {
    const stage = document.querySelector(`#${button.dataset.stageTarget}`);
    const selected = button.dataset.stageTarget === selectedApprovalStageId;
    button.classList.toggle("active", stage.classList.contains("active"));
    button.classList.toggle("complete", stage.classList.contains("complete"));
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
  });
}

function selectApprovalStage(stageId, focus = false) {
  const target = document.querySelector(`#${stageId}`);
  if (!target?.classList.contains("approval-stage")) return;
  selectedApprovalStageId = stageId;
  document.querySelectorAll(".approval-stage").forEach((stage) => {
    stage.open = stage === target;
  });
  syncApprovalRailState();
  if (focus) approvalRail.querySelector(`[data-stage-target="${stageId}"]`)?.focus();
}

function approvalStageForPhase(phase) {
  if (phase === "decided") return "stage-decision";
  if (phase === "submitted") return "stage-team-review";
  return "stage-intake";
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
  const options = {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  };
  if (date.getFullYear() !== reference.getFullYear()) options.year = "numeric";
  return new Intl.DateTimeFormat("en-CA", options).format(date);
}

function timeMarkup(timestamp) {
  const date = Core.date(timestamp);
  return `<time datetime="${date.toISOString()}" title="${escapeHtml(date.toLocaleString())}">${escapeHtml(formatRecordedTimestamp(date))}</time>`;
}

function setRecordedTime(id, timestamp, fallback = "Pending") {
  const element = document.querySelector(`#${id}`);
  if (!timestamp) {
    element.textContent = fallback;
    element.removeAttribute("datetime");
    element.removeAttribute("title");
    return;
  }
  const date = Core.date(timestamp);
  element.dateTime = date.toISOString();
  element.title = date.toLocaleString();
  element.textContent = formatRecordedTimestamp(date);
}

function requestButtonMarkup(request) {
  return `
    <button class="request-chat-button ${request.id === activeRequestId ? "active" : ""}" type="button" data-request-id="${escapeHtml(request.id)}">
      <strong>${escapeHtml(request.title)}</strong>
      ${timeMarkup(request.updatedAt)}
      <small>${escapeHtml(request.status)}</small>
    </button>`;
}

function renderRequestLists() {
  const activeRequests = requestThreads.filter((request) => !request.archived);
  const archivedRequests = requestThreads.filter(
    (request) => request.archived && /final decision/i.test(request.status),
  );
  document.querySelector("#active-request-list").innerHTML = activeRequests.map(requestButtonMarkup).join("") || '<div class="shell-empty shell-empty-compact">No active requests</div>';
  archiveList.innerHTML = archivedRequests.map(requestButtonMarkup).join("") || '<div class="shell-empty shell-empty-compact">No final decisions yet</div>';
  document.querySelector("#active-request-count").textContent = activeRequests.length;
  document.querySelector("#archive-count").textContent = archivedRequests.length;
  document.querySelector("#metric-total").textContent = requestThreads.length;
  document.querySelector("#metric-progress").textContent = requestThreads.filter((request) => request.statusKey === "in_progress").length;
  document.querySelector("#metric-approved").textContent = requestThreads.filter((request) => request.statusKey === "approved").length;
  document.querySelector("#metric-rejected").textContent = requestThreads.filter((request) => request.statusKey === "rejected").length;
}

function currentRequestThread() {
  return requestThreads.find((request) => request.id === activeRequestId) || requestThreads[0] || null;
}

function ensureCurrentRequestThread() {
  const existing = currentRequestThread();
  if (existing) return existing;
  const createdAt = new Date();
  const request = {
    id: `request-${createdAt.getTime()}`,
    reference: `GOV-${createdAt.getFullYear()}-${String(createdAt.getTime()).slice(-6)}`,
    title: "Untitled governance request",
    status: "Not started",
    statusKey: "in_progress",
    updatedAt: createdAt,
    archived: false,
    session: null,
    conversationHtml: "",
  };
  requestThreads.unshift(request);
  activeRequestId = request.id;
  return request;
}

function persistSubmitter(action, request = currentRequestThread(), captureSession = true) {
  if (request && captureSession) {
    request.session = normalizeSubmitterState(state);
    request.conversationHtml = conversationInner?.innerHTML || request.conversationHtml || "";
  }
  Core.save("submitter.requests", requestThreads);
  Core.save("submitter.activeRequestId", activeRequestId || "");
  Core.save("submitter.state", normalizeSubmitterState(state));
  Core.emit("submitter-action", { action, requestId: request?.id || null, phase: state.phase });
}

function requestConversationMarkup(request) {
  const timestamp = Core.date(request?.updatedAt, new Date());
  const copy = request?.statusKey === "approved" || request?.statusKey === "rejected"
    ? `The final decision for <strong>${escapeHtml(request.title)}</strong> has been recorded. Open Archive to review its status.`
    : request?.status && !/not started|intake/i.test(request.status)
      ? `<strong>${escapeHtml(request.title)}</strong> is currently in ${escapeHtml(request.status.toLowerCase())}. Open Status to see its approval stage, routed reviewers, and service levels.`
      : `Your permission request is ready. Select <strong>“Start my request”</strong>, answer naturally in chat, or attach a brief to autofill the shared intake.`;
  return `<div class="date-divider"><span>${sameCalendarDay(timestamp, new Date()) ? "Today" : escapeHtml(timestamp.toLocaleDateString())}</span></div><article class="message assistant"><div class="guide-avatar" aria-hidden="true">G</div><div class="message-body"><div class="message-meta"><strong>Governance guide</strong>${timeMarkup(timestamp)}</div><div class="assistant-bubble"><p>${copy}</p><p>Use the form icon to inspect or edit synchronized answers. I’ll reuse shared details across routed questionnaires and ask only for missing information.</p></div></div></article>`;
}

function switchRequest(request) {
  if (!request || request.id === activeRequestId) return;
  persistSubmitter("request-suspended");
  activeRequestId = request.id;
  const hasSession = Boolean(request.session);
  Object.assign(state, normalizeSubmitterState(request.session || emptySubmitterState()));
  conversationInner.innerHTML = request.conversationHtml
    ? Core.sanitizeHtml(request.conversationHtml)
    : requestConversationMarkup(request);
  document.querySelector(".title-copy p").textContent = request.title;
  selectedApprovalStageId = approvalStageForPhase(state.phase);
  renderedStatusPhase = null;
  toggleForm(false);
  toggleStatus(false);
  updateFormAvailability();
  updateStatus({ syncRequest: hasSession });
  setSuggestions(state.phase === "idle" ? ["Start my request", "How does this work?"] : []);
  renderRequestLists();
  persistSubmitter("request-selected", request, hasSession);
  scrollToLatest();
}

function toggleSidebar(open) {
  appShell.classList.toggle("sidebar-open", open);
  sidebarToggle.setAttribute("aria-expanded", String(open));
  sidebarToggle.setAttribute("aria-label", open ? "Collapse request sidebar" : "Expand request sidebar");
  sidebarToggle.title = open ? "Collapse request sidebar" : "Expand request sidebar";
  if (!open) {
    archiveList.hidden = true;
    archiveToggle.setAttribute("aria-expanded", "false");
    profileMenu.hidden = true;
    profileToggle.setAttribute("aria-expanded", "false");
  }
}

function toggleArchive(open) {
  if (open && !appShell.classList.contains("sidebar-open")) toggleSidebar(true);
  archiveList.hidden = !open;
  archiveToggle.setAttribute("aria-expanded", String(open));
}

function toggleProfile(open) {
  profileMenu.hidden = !open;
  profileToggle.setAttribute("aria-expanded", String(open));
}

function createNewRequest() {
  const createdAt = new Date();
  const request = {
    id: `request-${createdAt.getTime()}`,
    reference: `GOV-${createdAt.getFullYear()}-${String(createdAt.getTime()).slice(-6)}`,
    title: "Untitled governance request",
    status: "Not started",
    statusKey: "in_progress",
    updatedAt: createdAt,
    archived: false,
    session: null,
    conversationHtml: "",
  };
  requestThreads.unshift(request);
  activeRequestId = request.id;
  Object.assign(state, {
    phase: "idle",
    currentIndex: 0,
    answers: {},
    autoAnswers: {},
    autoAnswerOverrides: {},
    teamAutofill: {},
    teamFollowupTotal: 0,
    documentAutofill: null,
    activeForm: "general",
    intakeStartedAt: null,
    intakeCompletedAt: null,
    reviewStartedAt: null,
    submittedAt: null,
    sentForApprovalAt: null,
    teamDecisionsAt: null,
    finalDecisionAt: null,
  });
  selectedApprovalStageId = "stage-intake";
  renderedStatusPhase = null;
  conversationInner.innerHTML = `
    <div class="date-divider"><span>Today</span></div>
    <article class="message assistant">
      <div class="guide-avatar" aria-hidden="true">G</div>
      <div class="message-body">
        <div class="message-meta"><strong>Governance guide</strong>${timeMarkup(createdAt)}</div>
        <div class="assistant-bubble">
          <p>Your new permission request is ready. Click <strong>“Start my request”</strong>, then answer naturally in chat. You can attach a brief for autofill or use the form icon anytime to see and edit the synchronized answers.</p>
          <p>I’ll handle the shared questions, routing, and deduplication, then ask only what the review teams still need. You’ll get one complete review before anything is submitted.</p>
        </div>
      </div>
    </article>`;
  toggleFormSelectMenu(false);
  setSuggestions(["Start my request", "How does this work?"]);
  updateFormAvailability();
  toggleForm(false);
  toggleStatus(false);
  updateStatus();
  renderRequestLists();
  persistSubmitter("request-created", request);
  showToast("New request created");
}

function recordFinalDecision(requestId, decision, reviewer, decidedAt = new Date()) {
  const request = requestThreads.find((item) => item.id === requestId);
  if (!request) return;
  request.archived = true;
  request.status = `${decision} · Final decision`;
  request.statusKey = /approve/i.test(decision) ? "approved" : "rejected";
  request.updatedAt = decidedAt;
  if (requestId === activeRequestId) {
    state.teamDecisionsAt ||= decidedAt;
    state.finalDecisionAt = decidedAt;
    state.phase = "decided";
    document.querySelector("#stage-decision .stage-content").textContent =
      `${decision} by ${reviewer} on ${decidedAt.toLocaleString()}.`;
  }
  renderRequestLists();
  updateStatus();
  persistSubmitter("final-decision", request);
}

function escapeHtml(value) {
  return Core.escapeHtml(value);
}

function routeFlags() {
  const answers = state.answers;
  const scope = (answers.approvalScope || "").toLowerCase();
  const action = (answers.requestedAction || "").toLowerCase();
  const aiUse = (answers.aiUse || "").toLowerCase();
  const aiProfile = (answers.aiProfile || "").toLowerCase();
  const data = (answers.dataUse || "").toLowerCase();
  const delivery = (answers.delivery || "").toLowerCase();
  const security = (answers.securityExposure || "").toLowerCase();
  const readiness = (answers.readiness || "").toLowerCase();
  const businessImpact = (answers.businessImpact || "").toLowerCase();
  const impact = `${answers.businessPurpose || ""} ${businessImpact}`.toLowerCase();
  const technical = `${aiProfile} ${data} ${delivery} ${security} ${readiness}`.toLowerCase();
  const noAi = /^(no\b|none\b|not using ai\b|does not use ai\b|ai is not used\b)/i.test(aiUse.trim());
  const noVendor = /\b(no vendor|without a vendor|vendor not involved)\b/.test(delivery);
  const noData = /^(no data|does not use data|none|not applicable)[.!]?$/i.test(data.trim());
  const protectedDataNamed = /\b(phi|pi|pii|pfi|protected|sensitive|member|patient|claims?|provider|financial|confidential|intellectual property|ip|public|healthcare id|mcid|proxy id|de-identified)\b/.test(data);
  const protectedDataExcluded = /\b(no|without|does not use|not using)\s+(phi|pi|pii|pfi|protected|sensitive|member|patient|claims?|provider|financial|confidential|intellectual property|ip|public|healthcare id|mcid|proxy id)\b/.test(data);
  const externalExcluded = /\b(no external|not external|not internet-facing|not internet facing|no public|no ingress)\b/.test(`${delivery} ${security}`);
  const offshoreExcluded = /\b(no offshore|no nearshore|onshore only|not offshore|not nearshore)\b/.test(delivery);
  const paymentExcluded = /\b(no payment|no credit card|no debit card|not in pci scope)\b/.test(data);
  const flags = {
    productLaunch: /\bproduction|commercialization\b/.test(scope) || action.includes("production"),
    ai: !noAi && (/\bai\b/.test(scope) || /^yes\b/.test(aiUse) || /\b(ai|ml|llm|model|agent)\b/.test(`${aiUse} ${aiProfile}`)),
    security: scope.includes("security risk") || /\b(risk|security|control|vulnerability|exception)\b/.test(security),
    production: action.includes("production") || scope.includes("production"),
    pilot: /\b(pilot|proof of concept|poc)\b/.test(`${scope} ${action}`),
    protectedData: !noData && protectedDataNamed && !protectedDataExcluded,
    businessScope: Boolean(businessImpact.trim()),
    dataUse: !noData && Boolean(data.trim()),
    vendor: !noVendor && /\b(vendor|third[- ]party|saas|supplier|contractor|consultant)\b/.test(`${delivery} ${aiProfile}`),
    cloud: /\b(cloud|aws|azure|gcp|saas|gold|platinum)\b/.test(`${delivery} ${readiness}`) && !/\b(no cloud|not cloud|without cloud)\b/.test(delivery),
    external: !externalExcluded && /\b(external|internet|public|client|customer|ingress)\b/.test(`${delivery} ${security} ${readiness}`),
    offshore: !offshoreExcluded && /\b(offshore|nearshore|outside (the )?(u\.?s\.?|united states)|global associate)\b/.test(delivery),
    payment: !paymentExcluded && /\b(payment|credit card|debit card|pci|cvv|cvc)\b/.test(data),
    identity: /\b(user|access|authentication|sso|mfa|okta|service|agent|api|privileged|credential|identity|mcp|a2a)\b/.test(technical)
      && !/\b(no user access|no system access|no external access|no identity change|no api access)\b/.test(`${delivery} ${security}`),
    regulated: /\b(regulat|compliance|member|provider|claims?|utilization|clinical|contract|notice|filing|market|state)\b/.test(impact),
    deployed: (Boolean(delivery.trim()) || action.includes("production") || action.includes("pilot")) && !/\b(no deployment|not deployed)\b/.test(delivery),
    clinical: /\b(clinical|care management|condition management|medical necessity|utilization management|prior auth|prior authorization|um\b|clinical program)\b/.test(impact),
    healthcareOperation: /\b(customer service|utilization management|prior auth|prior authorization|um\b|care management|claims?|provider network|clinical program|appeals?|grievances?|payment integrity|healthcare operation)\b/.test(impact),
    memberProvider: /\b(member|provider|patient|consumer|community)\b/.test(businessImpact),
    stakeholderBenefit: /\b(significant benefit|material benefit|new benefit)\b/.test(impact),
    adverseStakeholder: /\b(negative|adverse|abrasive|harm|deny|denial)\b/.test(impact),
    newSoftware: /\b(new software|new platform|not previously approved|non-approved|not esg approved|under esg review)\b/.test(`${aiProfile} ${readiness}`),
    enterpriseData: /\b(enterprise data|snowflake|aedl|cdp|eda\b|data platform|new data ingestion)\b/.test(`${data} ${readiness}`),
    architectureChange: /\b(new|altered|moderate|broad|migration|database|integration|mcp|a2a)\b/.test(`${impact} ${readiness}`),
    novel: /\b(novel|unique|agentic|blockchain|biometric|new use|high risk|not previously)\b/.test(`${impact} ${aiProfile} ${readiness}`),
    commercialization: /\b(commercializ|external client|delivered product|delivered service|client-facing)\b/.test(`${impact} ${businessImpact}`),
    externalClient: /\b(external client|client data|client-facing|customer-facing)\b/.test(`${impact} ${businessImpact} ${delivery}`),
    outboundCommunication: /\b(telephone|phone call|text|sms|fax|outreach|do not call|cpsui|script intake)\b/.test(`${impact} ${businessImpact}`),
    onPrem: /\b(on[- ]prem|private hosting|kyndryl|elevance hosted)\b/.test(delivery),
    mcidProxy: /\b(mcid|master consumer identifier|proxy id)\b/.test(data),
    externalData: /\b(external data|third[- ]party data|data release|sent to|received from)\b/.test(data),
    federalFep: /\b(fep|anthem federal employee)\b/.test(businessImpact),
    federalFgs: /\b(fgs|federal government services|federal government solutions)\b/.test(businessImpact),
    federalNgs: /\b(ngs|national government solutions|commercial ngs)\b/.test(businessImpact),
    wellpointFederal: /\bwellpoint federal\b/.test(businessImpact),
    reputationalRisk: /\b(reputation|public affairs|investor)\b/.test(impact),
  };
  flags.aiProduction = flags.production && flags.ai && flags.protectedData && flags.businessScope;
  return flags;
}

function activeRouting() {
  const flags = routeFlags();
  const active = governanceRoutes.filter((route) => route.applies(flags));
  return {
    flags,
    primary: active.filter((route) => route.group === "primary"),
    conditional: active.filter((route) => route.group === "conditional"),
    active,
  };
}

function routingTeamNames() {
  return activeRouting().active.map((route) => route.name);
}

function applicableTeamQuestions() {
  const generalComplete = generalQuestions.every((question) => state.answers[question.key]);
  if (generalComplete || ["teams", "review", "submitted", "decided"].includes(state.phase)) {
    return teamQuestions;
  }
  const flags = routeFlags();
  return teamQuestions.filter((question) => !question.applies || question.applies(flags));
}

function aiProductionQualification() {
  const flags = routeFlags();
  const criteria = [
    {
      label: "Full production go-live with identified business or market scope",
      met: flags.production && flags.businessScope,
    },
    { label: "AI, ML, or LLM involved", met: flags.ai },
    { label: "Protected or sensitive data involved", met: flags.protectedData },
  ];
  return {
    qualified: criteria.every((criterion) => criterion.met),
    criteria,
    missing: criteria.filter((criterion) => !criterion.met).map((criterion) => criterion.label),
  };
}

function aiWorkflowLabel() {
  const flags = routeFlags();
  if (flags.aiProduction) return "AI Production governance workflow";
  if (flags.ai) return "AI governance review · AI Production criteria not met";
  return "Non-AI governance review";
}

function aiQualificationMarkup() {
  const qualification = aiProductionQualification();
  const detail = qualification.qualified
    ? "Qualified — production business scope, AI/ML/LLM, and protected or sensitive data are all confirmed."
    : `Not qualified — missing ${qualification.missing.join("; ").toLowerCase()}.`;
  return `
    <div class="transition-card">
      <span>AI Production qualification</span>
      <strong>${escapeHtml(detail)}</strong>
    </div>`;
}

function scrollToLatest() {
  requestAnimationFrame(() => {
    conversation.scrollTop = conversation.scrollHeight;
  });
}

function appendMessage(role, html) {
  const timestamp = new Date();
  const request = ensureCurrentRequestThread();
  const article = document.createElement("article");
  article.className = `message ${role}`;
  if (role === "assistant") {
    article.innerHTML = `
      <div class="guide-avatar" aria-hidden="true">G</div>
      <div class="message-body">
        <div class="message-meta"><strong>Governance guide</strong>${timeMarkup(timestamp)}</div>
        <div class="assistant-bubble">${html}</div>
      </div>`;
  } else {
    article.innerHTML = `
      <div class="user-message-wrap">
        <div class="message-meta user-meta">${timeMarkup(timestamp)}</div>
        <div class="user-bubble"><p>${escapeHtml(html)}</p></div>
      </div>`;
  }
  conversationInner.append(article);
  request.updatedAt = timestamp;
  renderRequestLists();
  persistSubmitter("conversation-message", request);
  scrollToLatest();
}

function currentQuestions() {
  return state.phase === "teams" ? applicableTeamQuestions() : generalQuestions;
}

function questionMarkup(question, index, total, phaseLabel) {
  const teamHeading = phaseLabel === "Team follow-up" && question.routeLabel
    ? `<div class="question-team-heading"><span>Team questionnaire</span><strong>${escapeHtml(question.routeLabel)}</strong><small>${escapeHtml(question.routeRole)}</small></div>`
    : "";
  return `
    <span class="question-kicker">${phaseLabel} · ${index + 1} of ${total}</span>
    ${teamHeading}
    <p><strong>${escapeHtml(question.prompt)}</strong></p>
  `;
}

function askCurrentQuestion() {
  const questions = currentQuestions();
  const question = questions[state.currentIndex];
  if (!question) return;
  if (state.phase === "teams") {
    const remainingCount = questions.filter((item) => !state.answers[item.key]).length;
    const followupIndex = Math.max(0, state.teamFollowupTotal - remainingCount);
    appendMessage("assistant", questionMarkup(question, followupIndex, state.teamFollowupTotal, "Team follow-up"));
  } else {
    appendMessage("assistant", questionMarkup(question, state.currentIndex, questions.length, "General questions"));
  }
  updateSuggestions(question);
}

function updateSuggestions(question) {
  setSuggestions(question?.options || []);
}

function setSuggestions(options) {
  suggestions.innerHTML = "";
  options.forEach((option) => {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.message = option;
    button.textContent = option;
    suggestions.append(button);
  });
}

function toggleAttachmentMenu(open) {
  attachmentMenu.hidden = !open;
  attachButton.setAttribute("aria-expanded", String(open));
}

function documentAutofillMarkup() {
  const extractedFields = Object.entries(documentAutofillTemplate.fields);
  const highConfidenceCount = extractedFields.filter(([, item]) => item.score === 90).length;
  return `
    <div class="autofill-summary" aria-label="Document autofill confidence">
      <div class="autofill-result"><span>Questions extracted</span><strong>${extractedFields.length} · Q3–Q12</strong></div>
      <div class="autofill-result"><span>High relevance</span><strong>${highConfidenceCount} at 90%</strong></div>
      <div class="autofill-result low"><span>Question 5 · confirm</span><strong>20%</strong></div>
    </div>`;
}

function applyDocumentAutofill(fileName = documentAutofillTemplate.fileName) {
  if (!["idle", "general"].includes(state.phase)) {
    showToast("Document autofill is available during the general questionnaire");
    toggleAttachmentMenu(false);
    return;
  }
  const wasIdle = state.phase === "idle";
  const previousIndex = state.currentIndex;
  Object.entries(documentAutofillTemplate.fields).forEach(([key, item]) => {
    state.answers[key] = item.answer;
  });
  state.documentAutofill = {
    fileName,
    fields: Object.fromEntries(
      Object.entries(documentAutofillTemplate.fields).map(([key, item]) => [key, { score: item.score }]),
    ),
  };
  state.phase = "general";
  state.intakeStartedAt ||= new Date();
  state.currentIndex = firstUnansweredIndex(generalQuestions);
  const generalComplete = state.currentIndex === generalQuestions.length;
  const remainingGeneralCount = generalQuestions.filter((question) => !state.answers[question.key]).length;
  if (state.answers.requestName) {
    const request = currentRequestThread();
    if (request) request.title = state.answers.requestName;
    document.querySelector(".title-copy p").textContent = state.answers.requestName;
  }
  toggleAttachmentMenu(false);
  updateFormAvailability();
  updateStatus();
  appendMessage(
    "assistant",
    `<p><strong>I found ten answers in ${escapeHtml(fileName)}.</strong> I filled questions 3 through 12 and will skip them in chat. ${
      generalComplete
        ? "Together with questions 1 and 2 that you already answered, the general questionnaire is complete."
        : remainingGeneralCount === 2
          ? "I only need to ask questions 1 and 2."
          : `${remainingGeneralCount} general ${remainingGeneralCount === 1 ? "question remains" : "questions remain"}.`
    }</p>
     <p>Question 5 is low-confidence because the document does not identify exact lines of business, business units, states, or quantified stakeholder impact. You can correct any extracted answer in Form view.</p>
     ${documentAutofillMarkup()}`,
  );
  if (generalComplete) {
    showToast("General questionnaire complete");
    beginTeamQuestions();
    return;
  }
  if (wasIdle || previousIndex !== state.currentIndex) askCurrentQuestion();
  showToast(`10 of 12 answers autofilled · ${remainingGeneralCount} remaining`);
}

function normalizeChoice(input, question) {
  if (!question.options) return input.trim();
  const normalized = input.trim().toLowerCase();
  const exact = question.options.find((option) => option.toLowerCase() === normalized);
  if (exact) return exact;
  if (question.aliases) {
    const alias = Object.entries(question.aliases).find(([key]) => normalized.includes(key));
    if (alias) return alias[1];
  }
  const partial = question.options.find((option) => option.toLowerCase().includes(normalized) || normalized.includes(option.toLowerCase()));
  return partial || input.trim();
}

function beginRequest() {
  state.phase = "general";
  state.intakeStartedAt ||= new Date();
  updateFormAvailability();
  state.currentIndex = firstUnansweredIndex(generalQuestions);
  updateStatus();
  appendMessage(
    "assistant",
    `<p>Great—let’s build the permission request. I’ll first confirm what needs approval for product launch, AI use, and security risk, then capture the common routing details.</p>
     <div class="transition-card"><span>Permission intake</span><strong>${generalQuestions.length} shared questions</strong></div>`,
  );
  askCurrentQuestion();
}

function firstUnansweredIndex(questions) {
  const index = questions.findIndex((question) => !state.answers[question.key]);
  return index === -1 ? questions.length : index;
}

function autofillRoutedQuestions(routedQuestions) {
  const routedKeys = new Set(routedQuestions.map((question) => question.key));
  state.teamAutofill = {};
  teamQuestionAutofillRules.forEach((rule) => {
    if (!routedKeys.has(rule.key) || state.answers[rule.key]) return;
    const answer = rule.derive(state.answers).trim();
    if (!answer) return;
    state.answers[rule.key] = answer;
    state.teamAutofill[rule.key] = {
      sourceKeys: rule.sourceKeys,
    };
  });
  return Object.keys(state.teamAutofill).length;
}

function routedQuestionnaireGroups(routedQuestions) {
  const groups = routedQuestions.reduce((result, question) => {
    let group = result.find((item) => item.routeLabel === question.routeLabel);
    if (!group) {
      group = { routeLabel: question.routeLabel, questions: [] };
      group.routeRole = question.routeRole;
      result.push(group);
    }
    group.questions.push(question);
    return result;
  }, []);
  return questionnaireProfiles
    .map((profile) => groups.find((group) => group.routeLabel === profile.routeLabel))
    .filter(Boolean);
}

function questionnaireProfile(routeLabel) {
  return questionnaireProfiles.find((profile) => profile.routeLabel === routeLabel);
}

function questionnaireCoverage(profile) {
  const teamFieldTotal = profile.totalFields - profile.deduplicatedFields;
  const baseShare = Math.floor(teamFieldTotal / profile.questionKeys.length);
  const extraShares = teamFieldTotal % profile.questionKeys.length;
  const fieldShare = (index) => baseShare + (index < extraShares ? 1 : 0);
  const capturedTeamFields = profile.questionKeys.reduce(
    (total, key, index) => total + (state.answers[key] ? fieldShare(index) : 0),
    0,
  );
  const autofilledTeamFields = profile.questionKeys.reduce(
    (total, key, index) => total + (state.teamAutofill[key] ? fieldShare(index) : 0),
    0,
  );
  const captured = profile.deduplicatedFields + capturedTeamFields;
  return {
    total: profile.totalFields,
    deduplicated: profile.deduplicatedFields,
    teamSpecific: teamFieldTotal,
    autofilled: profile.deduplicatedFields + autofilledTeamFields,
    captured,
    remaining: profile.totalFields - captured,
  };
}

function questionnaireCoverageSummary() {
  return questionnaireProfiles.reduce(
    (summary, profile) => {
      const coverage = questionnaireCoverage(profile);
      summary.total += coverage.total;
      summary.deduplicated += coverage.deduplicated;
      summary.teamSpecific += coverage.teamSpecific;
      summary.autofilled += coverage.autofilled;
      summary.captured += coverage.captured;
      summary.remaining += coverage.remaining;
      return summary;
    },
    { total: 0, deduplicated: 0, teamSpecific: 0, autofilled: 0, captured: 0, remaining: 0 },
  );
}

function routedQuestionnaireMarkup(routedQuestions) {
  const groups = routedQuestionnaireGroups(routedQuestions);
  const coverageSummary = questionnaireCoverageSummary();
  return `
    <section class="routed-questionnaires" aria-label="${groups.length} routed teams with ${coverageSummary.total} consolidated questionnaire fields">
      <div class="routed-questionnaires-header">
        <span>Phase 2</span>
        <strong>${groups.length} teams · ${coverageSummary.total} questionnaire fields</strong>
      </div>
      <div class="routed-questionnaire-grid">
        ${groups.map((group, index) => {
          const profile = questionnaireProfile(group.routeLabel);
          const coverage = questionnaireCoverage(profile);
          return `
            <article class="routed-questionnaire ${coverage.remaining ? "follow-up" : "resolved"}">
              <div class="routed-questionnaire-team">
                <span>Team ${index + 1}</span>
                <strong>${escapeHtml(group.routeLabel)}</strong>
                <em class="routed-team-role ${group.routeRole === "Informed" ? "informed" : "decision"}">${escapeHtml(group.routeRole)}</em>
              </div>
              <div class="routed-team-counts" aria-label="${coverage.total} total fields, ${coverage.autofilled} autofilled, ${coverage.remaining} remaining">
                <div class="team-count total"><span>Total</span><strong>${coverage.total}</strong></div>
                <div class="team-count autofilled"><span>Autofilled</span><strong>${coverage.autofilled}</strong></div>
                <div class="team-count remaining"><span>Remaining</span><strong>${coverage.remaining}</strong></div>
              </div>
            </article>`;
        }).join("")}
      </div>
      <div class="routed-coverage-summary">
        <strong>${coverageSummary.deduplicated} fields</strong> directly deduplicated from general intake ·
        <strong>${coverageSummary.teamSpecific} fields</strong> need team-specific detail ·
        ${coverageSummary.remaining} fields grouped into ${state.teamFollowupTotal} guided follow-ups
      </div>
    </section>`;
}

function handleAnswer(rawAnswer) {
  const questions = currentQuestions();
  const question = questions[state.currentIndex];
  if (!question) return;
  const answer = normalizeChoice(rawAnswer, question);
  if (!answer) return;
  state.answers[question.key] = answer;
  if (question.key === "requestName") {
    const request = currentRequestThread();
    if (request) request.title = answer;
    document.querySelector(".title-copy p").textContent = answer;
  }
  syncOpenForm();
  state.currentIndex = firstUnansweredIndex(questions);
  updateStatus();

  if (state.currentIndex < questions.length) {
    askCurrentQuestion();
    return;
  }

  if (state.phase === "general") {
    beginTeamQuestions();
  } else {
    finishIntake();
  }
}

function beginTeamQuestions() {
  state.autoAnswerOverrides = {};
  autoPopulationRules.forEach((rule) => {
    state.autoAnswers[rule.key] = rule.derive(state.answers);
  });
  const routedQuestions = applicableTeamQuestions();
  if (!routedQuestions.length) {
    finishIntake();
    return;
  }
  routedQuestions.forEach((question) => {
    delete state.answers[question.key];
  });
  state.teamAutofill = {};
  autofillRoutedQuestions(routedQuestions);
  const routedTeamCount = routedQuestionnaireGroups(routedQuestions).length;
  state.phase = "teams";
  state.currentIndex = firstUnansweredIndex(routedQuestions);
  state.teamFollowupTotal = routedQuestions.filter((question) => !state.answers[question.key]).length;
  updateFormAvailability();
  updateStatus();
  appendMessage(
    "assistant",
    `<p><strong>I routed your request to ${routedTeamCount} teams based on the general questionnaire.</strong></p>
     <p>I deduplicated the overlapping fields across those questionnaires, leaving just <strong>${state.teamFollowupTotal} follow-up questions</strong> for you to answer.</p>
     ${routedQuestionnaireMarkup(routedQuestions)}`,
  );
  if (state.teamFollowupTotal) askCurrentQuestion();
  else finishIntake();
}

function finishIntake() {
  state.phase = "review";
  state.currentIndex = 0;
  state.intakeStartedAt ||= new Date();
  state.intakeCompletedAt ||= new Date();
  state.reviewStartedAt ||= state.intakeCompletedAt;
  updateStatus();
  setSuggestions(["Submit request", "I want to add or change something"]);
  appendMessage(
    "assistant",
    `<p><strong>That’s everything I needed.</strong> Here is the combined review of your general answers and the deduplicated team follow-ups.</p>`,
  );
  appendMessage("assistant", reviewMarkup());
}

function reviewItems(questions, showTeams = false) {
  return questions
    .map(
      (question) => `
        <div class="review-item">
          <span class="review-question">${escapeHtml(question.prompt)}</span>
          <strong>${escapeHtml(state.answers[question.key] || "Not answered")}</strong>
          ${showTeams ? `<small>Team: ${escapeHtml(question.routeLabel)} · ${escapeHtml(question.routeRole)}</small>` : ""}
        </div>`,
    )
    .join("");
}

function reviewMarkup() {
  const routedQuestions = applicableTeamQuestions();
  const questionnaireTeams = routedQuestionnaireGroups(routedQuestions);
  return `
    <section class="review-card" aria-label="Complete request review">
      <div class="review-header">
        <div><span>Combined review</span><h3>${escapeHtml(state.answers.requestName || "Governance permission request")}</h3></div>
        <span class="review-ready">Ready for review</span>
      </div>
      <div class="review-section">
        <h4>General questions</h4>
        <div class="review-list">${reviewItems(generalQuestions)}</div>
      </div>
      <div class="review-section">
        <h4>Team questions and reviewers</h4>
        <div class="review-teams">
          ${(questionnaireTeams.length ? questionnaireTeams : [{ routeLabel: "Governance triage", routeRole: "Informed" }])
            .map((team) => `<span>${escapeHtml(team.routeLabel)} · ${escapeHtml(team.routeRole)}</span>`).join("")}
        </div>
        <div class="review-list">${reviewItems(routedQuestions, true)}</div>
      </div>
    </section>`;
}

function submitRequest() {
  state.phase = "submitted";
  state.submittedAt = new Date();
  state.sentForApprovalAt = new Date();
  updateFormAvailability();
  updateStatus();
  setSuggestions(["View request status"]);
  appendMessage(
    "assistant",
    `<p><strong>Congratulations! Your permission request has been submitted.</strong> The complete questionnaire has been sent to the governance teams triggered by your answers.</p>
     <div class="transition-card"><span>Approval request</span><strong>${escapeHtml(currentRequestThread()?.reference || "Governance request")} · Submitted for approval</strong></div>
     ${routingMarkup()}`,
  );
}

function submittedQuestionnaireRouting() {
  return {
    solution: questionnaireProfiles.filter((profile) => profile.group === "solution"),
    governance: questionnaireProfiles.filter((profile) => profile.group === "governance"),
    all: questionnaireProfiles,
  };
}

function routingMarkup() {
  const routing = submittedQuestionnaireRouting();
  const routeNames = (routes) => routes.length
    ? routes.map((route) => route.name).join(" · ")
    : "No additional reviewers triggered";
  const longestSla = routing.all
    .map((route) => ({ route, days: Number.parseInt(route.sla, 10) }))
    .filter((item) => Number.isFinite(item.days))
    .sort((first, second) => second.days - first.days)[0]?.route.sla || "Set during triage";
  return `
    <section class="routing-card" aria-label="Review routing and service levels">
      <div class="routing-card-header">
        <span>Routing confirmed</span>
        <strong>${escapeHtml(aiWorkflowLabel())} · ${routing.all.length} questionnaire teams</strong>
      </div>
      <div class="routing-card-grid">
        <div class="routing-section">
          <span>Solution review teams</span>
          <strong>${escapeHtml(routeNames(routing.solution))}</strong>
        </div>
        <div class="routing-section">
          <span>Governance processes / deep-dive reviews</span>
          <strong>${escapeHtml(routeNames(routing.governance))}</strong>
        </div>
      </div>
      <div class="routing-sla">
        <span>Longest routed team SLA</span>
        <strong>${escapeHtml(longestSla)}</strong>
        <small>Each team’s source SLA is shown in status. Team reviews run in parallel; clarification or incomplete evidence can affect elapsed time.</small>
      </div>
    </section>`;
}

function handleIdleMessage(message) {
  const normalized = message.toLowerCase();
  if (/start|begin|new request|intake|let'?s go/.test(normalized)) {
    beginRequest();
    return;
  }
  if (/how|work|what/.test(normalized)) {
    appendMessage(
      "assistant",
      `<p>Start with <strong>“Start my request.”</strong> I’ll ask ${generalQuestions.length} shared questions in chat; answer normally, attach a brief for autofill, or use the form icon to see and edit the synchronized answers.</p><p><strong>You will not have to answer 5,000 questions.</strong> I reuse your existing answers, remove duplicates across team questionnaires, and ask only for genuinely missing details.</p><p>Then I’ll route the request and show one complete review before submission. No form scavenger hunt.</p>`,
    );
    return;
  }
  appendMessage("assistant", `<p>When you’re ready, say <strong>“Start my request.”</strong></p>`);
}

function submitMessage(message) {
  const clean = message.trim();
  if (!clean) return;
  appendMessage("user", clean);
  messageInput.value = "";
  resizeTextarea();
  if (state.phase === "general" || state.phase === "teams") {
    handleAnswer(clean);
  } else if (state.phase === "review") {
    const normalized = clean.toLowerCase();
    if (/submit|send.*review|send.*approval/.test(normalized)) {
      submitRequest();
    } else if (/add|change|edit|update/.test(normalized)) {
      appendMessage("assistant", `<p>Of course. I opened the synchronized form so you can add or change any answer. Save it there and I’ll refresh the review here.</p>`);
      toggleForm(true);
      setSuggestions(["Submit request"]);
    } else {
      appendMessage("assistant", `<p>Your review is ready. You can <strong>submit the request</strong> or tell me you want to add or change something.</p>`);
    }
  } else if (state.phase === "submitted") {
    if (/status|where|progress/.test(clean.toLowerCase())) {
      toggleStatus(true);
    } else {
      appendMessage("assistant", `<p>The request has been submitted and is waiting for governance team review. Select the status snapshot for the full approval process.</p>`);
    }
  } else if (state.phase === "decided") {
    appendMessage("assistant", `<p>The final decision has been recorded and this request is available in Archive.</p>`);
  } else {
    handleIdleMessage(clean);
  }
}

function routeDetailsMarkup(routes) {
  if (!routes.length) {
    return `<p class="stage-message">No teams in this group were triggered by the submitted answers.</p>`;
  }
  return routes.map((route) => `
    <details class="team-sla">
      <summary>
        <strong>${escapeHtml(route.name)}</strong>
        <span>Pending</span>
        <small>${escapeHtml(route.sla)}</small>
      </summary>
      <p><strong>${escapeHtml(route.role)}</strong> · ${escapeHtml(route.reason)}</p>
    </details>`).join("");
}

function renderStatusRouting() {
  const routing = submittedQuestionnaireRouting();
  document.querySelector("#status-routing").innerHTML = `
    <section class="reviewer-route-group">
      <div class="reviewer-route-heading">
        <span>Solution review teams</span>
        <small>${routing.solution.length} of ${routing.all.length} routed questionnaires</small>
      </div>
      ${routeDetailsMarkup(routing.solution)}
    </section>
    <section class="reviewer-route-group conditional-group">
      <div class="reviewer-route-heading">
        <span>Governance processes / deep-dive reviews</span>
        <small>${routing.governance.length} of ${routing.all.length} routed questionnaires</small>
      </div>
      ${routeDetailsMarkup(routing.governance)}
    </section>`;
}

function updateStatus({ syncRequest = true } = {}) {
  const routedTeamQuestions = applicableTeamQuestions();
  const generalCount = generalQuestions.filter((q) => state.answers[q.key]).length;
  const teamCount = routedTeamQuestions.filter((q) => state.answers[q.key]).length;
  const generalComplete = generalCount === generalQuestions.length;
  const questionTotal = generalQuestions.length + routedTeamQuestions.length;
  const capturedTotal = generalCount + teamCount;
  const overallPercentage = Math.round((capturedTotal / questionTotal) * 100);
  const labels = {
    idle: "Not started",
    general: "General questions",
    teams: "Routed questionnaires",
    review: "Ready for review",
    submitted: "Submitted",
    decided: "Decision recorded",
  };
  statusWrap.dataset.phase = state.phase;
  if (syncRequest && state.phase !== "decided") {
    const request = currentRequestThread();
    if (request) {
      request.status = labels[state.phase];
      request.statusKey = "in_progress";
    }
  }
  renderRequestLists();
  document.querySelector("#status-label").textContent = labels[state.phase];
  document.querySelector("#status-panel-pill").textContent = labels[state.phase];
  document.querySelector("#status-snapshot-detail").textContent = `${capturedTotal} of ${questionTotal} details`;
  document.querySelector("#overall-question-status").textContent = `${capturedTotal} of ${questionTotal} captured`;
  document.querySelector("#overall-percentage").textContent = `${overallPercentage}%`;
  document.querySelector("#overall-progress-fill").style.width = `${overallPercentage}%`;
  document.querySelector("#general-total").textContent = generalQuestions.length;
  document.querySelector("#general-status").textContent = `${generalCount} of ${generalQuestions.length} answered`;
  document.querySelector("#general-progress-fill").style.width = `${(generalCount / generalQuestions.length) * 100}%`;
  const questionnaireProgressList = document.querySelector("#questionnaire-progress-list");
  questionnaireProgressList.hidden = !generalComplete;
  if (generalComplete) {
    const remainingFollowups = routedTeamQuestions.filter((question) => !state.answers[question.key]).length;
    const coverageSummary = questionnaireCoverageSummary();
    const questionnaireRows = routedQuestionnaireGroups(routedTeamQuestions).map((group) => {
      const coverage = questionnaireCoverage(questionnaireProfile(group.routeLabel));
      const progress = coverage.total ? Math.round((coverage.captured / coverage.total) * 100) : 0;
      return `
        <div class="questionnaire-progress-row" data-questionnaire="${escapeHtml(group.routeLabel)}">
          <span class="questionnaire-progress-name">${escapeHtml(group.routeLabel)}</span>
          <div class="progress-track" aria-hidden="true"><span style="width:${progress}%"></span></div>
          <strong class="questionnaire-progress-value" aria-label="${coverage.captured} of ${coverage.total} fields captured">${coverage.captured}/${coverage.total}</strong>
        </div>`;
    }).join("");
    questionnaireProgressList.innerHTML = `
      <div class="questionnaire-progress-rows">${questionnaireRows}</div>
      <div class="questionnaire-dedupe-summary">
        <span class="sync-dot" aria-hidden="true"></span>
        <span><strong>${coverageSummary.deduplicated} fields deduplicated</strong> from general intake · ${coverageSummary.teamSpecific} team-specific fields · ${coverageSummary.remaining} fields in ${remainingFollowups} follow-ups remaining</span>
      </div>`;
  } else {
    questionnaireProgressList.innerHTML = "";
  }
  const stageIntake = document.querySelector("#stage-intake");
  const stageSubmitted = document.querySelector("#stage-submitted");
  const stageTeamReview = document.querySelector("#stage-team-review");
  document.querySelectorAll(".approval-stage").forEach((item) => {
    item.classList.remove("active", "complete");
  });
  if (state.phase === "decided") {
    stageIntake.classList.add("complete");
    stageSubmitted.classList.add("complete");
    stageTeamReview.classList.add("complete");
    document.querySelector("#stage-decision").classList.add("complete");
  } else if (state.phase === "submitted") {
    stageIntake.classList.add("complete");
    stageSubmitted.classList.add("complete");
    stageTeamReview.classList.add("active");
  } else if (state.phase === "review") {
    stageIntake.classList.add("active");
  } else {
    stageIntake.classList.add("active");
  }
  if (renderedStatusPhase !== state.phase) {
    selectedApprovalStageId = approvalStageForPhase(state.phase);
    renderedStatusPhase = state.phase;
  }
  selectApprovalStage(selectedApprovalStageId);
  const intakeDetail =
    state.phase === "idle"
      ? "Waiting to start"
      : state.phase === "general"
        ? `${generalCount} of ${generalQuestions.length} general questions`
        : state.phase === "teams"
          ? `General complete · ${teamCount} of ${routedTeamQuestions.length} routed questionnaire fields`
          : state.phase === "review"
            ? "Questionnaire complete · Ready to submit"
            : "Questionnaire complete";
  document.querySelector("#lifecycle-intake-detail").textContent = intakeDetail;
  const submitted = Boolean(state.submittedAt);
  document.querySelector("#submitted-stage-summary").textContent = submitted ? "Request submitted" : "Not submitted";
  document.querySelector("#submitted-stage-message").textContent = submitted
    ? `Request ${currentRequestThread()?.reference || "Governance request"} was submitted on ${state.submittedAt.toLocaleString()}.`
    : "Submission details will appear here after the request is sent.";
  document.querySelector("#team-review-stage-summary").textContent = submitted
    ? state.teamDecisionsAt
      ? "Team decisions recorded"
      : "Routing active · SLA started"
    : "Waiting for submission";
  document.querySelector("#team-review-empty").hidden = submitted;
  document.querySelector("#status-routing").hidden = !submitted;
  if (submitted) renderStatusRouting();
  setRecordedTime("stage-intake-time", state.intakeStartedAt, "Not started");
  setRecordedTime("stage-submitted-time", state.submittedAt);
  setRecordedTime("stage-team-review-time", state.sentForApprovalAt);
  setRecordedTime("stage-decision-time", state.finalDecisionAt);
  document.querySelector("#decision-stage-summary").textContent = state.finalDecisionAt
    ? "Final human decision"
    : "No decision yet";
}

function fieldMarkup(question, auto = false) {
  const value = auto ? state.autoAnswers[question.key] || "" : state.answers[question.key] || "";
  const documentSource = !auto ? state.documentAutofill?.fields?.[question.key] : null;
  const teamSource = !auto ? state.teamAutofill?.[question.key] : null;
  const autoEdited = auto && state.autoAnswerOverrides[question.key];
  const stateClass = `${auto && !autoEdited ? "auto-filled answered" : value ? "answered" : "missing"}${documentSource ? " document-filled" : ""}${teamSource ? " team-prefilled" : ""}`;
  const fieldId = `field-${question.key}`;
  const common = `data-key="${escapeHtml(question.key)}" data-auto="${auto}" aria-label="${escapeHtml(question.prompt || question.label)}"`;
  let control;
  if (question.type === "select") {
    control = `
      <div class="field-choice" data-choice-key="${escapeHtml(question.key)}">
        <input ${common} type="hidden" value="${escapeHtml(value)}" />
        <button
          class="field-choice-trigger"
          type="button"
          aria-haspopup="listbox"
          aria-controls="${escapeHtml(fieldId)}-menu"
          aria-expanded="false"
        >
          <span class="${value ? "" : "choice-placeholder"}">${escapeHtml(value || "Select an answer")}</span>
          <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4" /></svg>
        </button>
        <div class="field-choice-menu" id="${escapeHtml(fieldId)}-menu" role="listbox" aria-label="${escapeHtml(question.prompt)}" hidden>
          ${question.options.map((option) => `
            <button
              class="field-choice-option ${value === option ? "selected" : ""}"
              type="button"
              role="option"
              aria-selected="${value === option}"
              data-choice-value="${escapeHtml(option)}"
            >
              <span>${escapeHtml(option)}</span>
              <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3 3 7-7" /></svg>
            </button>`).join("")}
        </div>
      </div>`;
  } else if (question.type === "textarea") {
    control = `<textarea ${common} placeholder="${escapeHtml(question.placeholder || "")}">${escapeHtml(value)}</textarea>`;
  } else {
    control = `<input ${common} type="text" value="${escapeHtml(value)}" placeholder="${escapeHtml(question.placeholder || "")}" />`;
  }
  if (documentSource) {
    control = `
      <div class="answer-with-score">
        ${control}
        <span class="confidence-score ${documentSource.score >= 80 ? "high" : "low"}" title="Document relevance score">${documentSource.score}</span>
      </div>`;
  }
  const note = auto && !autoEdited
    ? `<small class="dedupe-source-note">Deduplicated from the general intake · editable</small>`
    : documentSource
      ? `<small class="document-source-note">Autofilled from ${escapeHtml(state.documentAutofill.fileName)} · editable</small>`
    : teamSource
      ? `<small class="team-source-note">Deduplicated and autofilled from general questions · editable</small>`
    : question.teams
      ? `<small>Shared question for ${escapeHtml(question.teams.join(" · "))}</small>`
      : "";
  return `
    <div class="field ${stateClass}">
      <span class="field-question" id="${escapeHtml(fieldId)}">${escapeHtml(question.prompt || question.label)}</span>
      ${control}${note}
    </div>`;
}

function renderForm() {
  if (state.phase === "idle") {
    formFields.innerHTML = "";
    return;
  }
  const form = state.activeForm;
  let content = "";
  if (form === "general") {
    content = `
      <div class="form-section-heading"><span>General questionnaire</span><h3>General</h3><p>Shared request, owner, business, AI, data, vendor, hosting, security, and architecture information captured in chat.${state.documentAutofill ? " Questions 1 and 2 were captured in chat; questions 3 through 12 were extracted from the uploaded brief." : ""}</p></div>
      ${generalQuestions.map((question) => fieldMarkup(question)).join("")}`;
  } else if (form === "ai-risk") {
    const aiQuestions = applicableTeamQuestions().filter((q) => q.routeLabel === "RAI");
    const riskAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>RAI</h3><p>Responsible AI review covering purpose, impact, regulated decisions, fairness, explainability, autonomy, oversight, and monitoring.</p></div>
      ${riskAuto.map((q) => fieldMarkup(q, true)).join("")}${aiQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "credo") {
    const credoQuestions = applicableTeamQuestions().filter((q) => q.key === "raiCredo");
    const credoAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>Compliance-Tech</h3><p>Technology compliance review covering regulatory and reputational risk, vendors, deployment, protected data, AI, regulated functions, and failure impact.</p></div>
      ${credoAuto.map((q) => fieldMarkup(q, true)).join("")}${credoQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "privacy") {
    const privacyQuestions = applicableTeamQuestions().filter((q) => q.key === "dataPrivacy");
    const privacyAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>Privacy</h3><p>Privacy review covering data use, sources, minimization, volume, environments, international access, third parties, agreements, retention, and protection.</p></div>
      ${privacyAuto.map((q) => fieldMarkup(q, true)).join("")}${privacyQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "security") {
    const securityQuestions = applicableTeamQuestions().filter((q) => q.routeLabel === "InfoSec-Office");
    const securityAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>InfoSec-Office</h3><p>Information-security review covering data protection, identity, APIs, AI-agent controls, monitoring, logging, and security testing.</p></div>
      ${securityAuto.map((q) => fieldMarkup(q, true)).join("")}${securityQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "architecture") {
    const architectureQuestions = applicableTeamQuestions().filter((q) => q.key === "architectureEvidence");
    const architectureAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Informed questionnaire</span><h3>Enterprise Architecture</h3><p>Visibility into the production architecture, integrations, data flows, hosting, and technical evidence.</p></div>
      ${architectureAuto.map((q) => fieldMarkup(q, true)).join("")}${architectureQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "esg-request") {
    const esgQuestions = applicableTeamQuestions().filter((q) => q.key === "esgRequest");
    const esgAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>Procurement</h3><p>Supplier intake covering business justification, contract dates, category, value, supplier, sensitive data, offshore and AI scope, access, commercialization, and IP.</p></div>
      ${esgAuto.map((q) => fieldMarkup(q, true)).join("")}${esgQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "launch") {
    const launchQuestions = applicableTeamQuestions().filter((q) => q.routeLabel === "Catalyst");
    const launchAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>Catalyst</h3><p>Business-unit and regulatory review covering initiative scope, stakeholder impact, UM and claims functions, Carelon businesses, and supporting materials.</p></div>
      ${launchAuto.map((q) => fieldMarkup(q, true)).join("")}${launchQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "vendor") {
    const vendorQuestions = applicableTeamQuestions().filter((q) => q.key === "vendorOffshore");
    const vendorAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>InfoSec-VSRM</h3><p>Vendor security review covering contacts, services, certifications, data, applications, fourth parties, connectivity, locations, resilience, and breach history.</p></div>
      ${vendorAuto.map((q) => fieldMarkup(q, true)).join("")}${vendorQuestions.map((q) => fieldMarkup(q)).join("")}`;
  } else if (form === "offshore-form") {
    const offshoreQuestions = applicableTeamQuestions().filter((q) => q.key === "offshoreForm");
    const offshoreAuto = autoPopulationRules;
    content = `
      <div class="form-section-heading"><span>Approver/Rejector questionnaire</span><h3>OAGC</h3><p>Offshore governance review covering providers, locations, functions, systems, data, controls, interactions, identifiers, ownership, and savings.</p></div>
      ${offshoreAuto.map((q) => fieldMarkup(q, true)).join("")}${offshoreQuestions.map((q) => fieldMarkup(q)).join("")}`;
  }
  formFields.innerHTML = content || `<div class="empty-form">No questions are available yet.</div>`;
}

function renderFormPickerOptions(options) {
  const selected = options.find((option) => option.value === state.activeForm) || options[0];
  formSelectLabel.textContent = selected.label;
  formSelectMenu.innerHTML = options.map((option) => {
    const isSelected = option.value === selected.value;
    return `
      <button
        class="form-select-option ${isSelected ? "selected" : ""}"
        type="button"
        role="option"
        aria-selected="${isSelected}"
        data-form-value="${escapeHtml(option.value)}"
      >
        <span class="form-option-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24"><path d="M7 3h10v4H7zM5 5h14v16H5zM8 11h8M8 15h6" /></svg>
        </span>
        <span class="form-option-copy">
          <strong>${escapeHtml(option.label)}</strong>
          <small>${escapeHtml(option.description)}</small>
        </span>
        <svg class="form-option-check" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10 3 3 7-7" /></svg>
      </button>`;
  }).join("");
}

function toggleFormSelectMenu(open, focusOption = false) {
  formSelect.classList.toggle("open", open);
  formSelectMenu.hidden = !open;
  formSelectTrigger.setAttribute("aria-expanded", String(open));
  if (open && focusOption) {
    const selected = formSelectMenu.querySelector('[aria-selected="true"]');
    (selected || formSelectMenu.querySelector("[role=option]"))?.focus();
  }
}

function selectForm(value) {
  const option = [...formSelectMenu.querySelectorAll("[data-form-value]")]
    .find((item) => item.dataset.formValue === value);
  if (!option) return;
  state.activeForm = value;
  formSelectLabel.textContent = option.querySelector("strong").textContent;
  formSelectMenu.querySelectorAll("[role=option]").forEach((item) => {
    const selected = item.dataset.formValue === value;
    item.classList.toggle("selected", selected);
    item.setAttribute("aria-selected", String(selected));
  });
  toggleFormSelectMenu(false);
  renderForm();
  persistSubmitter("form-selected");
  formSelectTrigger.focus();
}

function toggleFieldChoiceMenu(choice, open, focusOption = false) {
  const trigger = choice.querySelector(".field-choice-trigger");
  const menu = choice.querySelector(".field-choice-menu");
  choice.classList.toggle("open", open);
  menu.hidden = !open;
  trigger.setAttribute("aria-expanded", String(open));
  if (open && focusOption) {
    const selected = menu.querySelector('[aria-selected="true"]');
    (selected || menu.querySelector("[role=option]"))?.focus();
  }
}

function closeFieldChoiceMenus(except = null) {
  formFields.querySelectorAll(".field-choice.open").forEach((choice) => {
    if (choice !== except) toggleFieldChoiceMenu(choice, false);
  });
}

function chooseFieldValue(choice, option) {
  const value = option.dataset.choiceValue;
  const input = choice.querySelector("[data-key]");
  const trigger = choice.querySelector(".field-choice-trigger");
  input.value = value;
  trigger.querySelector("span").textContent = value;
  trigger.querySelector("span").classList.remove("choice-placeholder");
  choice.querySelectorAll("[role=option]").forEach((item) => {
    const selected = item === option;
    item.classList.toggle("selected", selected);
    item.setAttribute("aria-selected", String(selected));
  });
  const field = choice.closest(".field");
  field.classList.remove("missing");
  field.classList.add("answered");
  clearDocumentPrefillTreatment(input);
  clearTeamPrefillTreatment(input);
  clearDedupeTreatment(input);
  toggleFieldChoiceMenu(choice, false);
  trigger.focus();
}

function clearDocumentPrefillTreatment(control) {
  const key = control?.dataset?.key;
  if (!key || !state.documentAutofill?.fields?.[key]) return;
  delete state.documentAutofill.fields[key];
  const field = control.closest(".field");
  const scoreWrapper = control.closest(".answer-with-score");
  const renderedControl = scoreWrapper?.querySelector(".field-choice") || control;
  field?.classList.remove("document-filled");
  field?.querySelector(".document-source-note")?.remove();
  if (scoreWrapper) scoreWrapper.replaceWith(renderedControl);
}

function clearTeamPrefillTreatment(control) {
  const key = control?.dataset?.key;
  if (!key || !state.teamAutofill?.[key]) return;
  delete state.teamAutofill[key];
  const field = control.closest(".field");
  field?.classList.remove("team-prefilled");
  field?.querySelector(".team-source-note")?.remove();
}

function clearDedupeTreatment(control) {
  const key = control?.dataset?.key;
  if (!key || control.dataset.auto !== "true") return;
  state.autoAnswerOverrides[key] = true;
  const field = control.closest(".field");
  field?.classList.remove("auto-filled");
  field?.querySelector(".dedupe-source-note")?.remove();
}

function questionnaireOptionDescription(routeLabel) {
  const profile = questionnaireProfile(routeLabel);
  const coverage = questionnaireCoverage(profile);
  return `${profile.role} · ${coverage.autofilled} autofilled · ${coverage.remaining} remaining`;
}

function updateFormAvailability() {
  const started = state.phase !== "idle";
  const routingAvailable = ["teams", "review", "submitted", "decided"].includes(state.phase);
  formPicker.hidden = !started;
  drawerSyncNote.hidden = !started;
  detailsForm.hidden = !started;
  if (!started) {
    state.activeForm = "general";
    renderFormPickerOptions([
      {
        value: "general",
        label: "General",
        description: "12 shared intake questions",
      },
    ]);
    toggleFormSelectMenu(false);
    formFields.innerHTML = "";
    return;
  }

  const routedIds = new Set(activeRouting().active.map((route) => route.id));
  const routeHas = (...ids) => routingAvailable || ids.some((id) => routedIds.has(id));
  const options = [
    {
      value: "general",
      label: "General",
      description: "12 shared intake questions",
    },
    ...(routingAvailable && routeHas("ai-program", "legal-ai")
      ? [{
          value: "ai-risk",
          label: "RAI",
          description: questionnaireOptionDescription("RAI"),
        }]
      : []),
    ...(routingAvailable && routeHas("rai")
      ? [{
          value: "credo",
          label: "Compliance-Tech",
          description: questionnaireOptionDescription("Compliance-Tech"),
        }]
      : []),
    ...(routingAvailable && routeHas("privacy", "legal-data", "due")
      ? [{
          value: "privacy",
          label: "Privacy",
          description: questionnaireOptionDescription("Privacy"),
        }]
      : []),
    ...(routingAvailable && routeHas("info-sec", "cloud-security", "iam", "vsrm", "esa", "pci")
      ? [{
          value: "security",
          label: "InfoSec-Office",
          description: questionnaireOptionDescription("InfoSec-Office"),
        }]
      : []),
    ...(routingAvailable && routeHas("cloud-intake", "enterprise-architecture", "eda-arb", "on-prem", "esa")
      ? [{
          value: "architecture",
          label: "Enterprise Architecture",
          description: questionnaireOptionDescription("Enterprise Architecture"),
        }]
      : []),
    ...(routingAvailable && routeHas("esg")
      ? [{
          value: "esg-request",
          label: "Procurement",
          description: questionnaireOptionDescription("Procurement"),
        }]
      : []),
    ...(routingAvailable && routeHas("catalyst", "compliance-tech", "clinical", "corporate-comms", "fep", "fgs", "ngs", "wellpoint", "legal-novel", "legal-commercialization", "legal-ip", "occo")
      ? [{
          value: "launch",
          label: "Catalyst",
          description: questionnaireOptionDescription("Catalyst"),
        }]
      : []),
    ...(routingAvailable && routeHas("vsrm", "procurement", "edom")
      ? [{
          value: "vendor",
          label: "InfoSec-VSRM",
          description: questionnaireOptionDescription("InfoSec-VSRM"),
        }]
      : []),
    ...(routingAvailable && routeHas("offshore")
      ? [{
          value: "offshore-form",
          label: "OAGC",
          description: questionnaireOptionDescription("OAGC"),
        }]
      : []),
  ];
  if (!options.some((option) => option.value === state.activeForm)) state.activeForm = "general";
  renderFormPickerOptions(options);
  renderForm();
}

function syncOpenForm() {
  if (formDrawer.classList.contains("open")) updateFormAvailability();
}

function saveFormAnswers() {
  const previousPhase = state.phase;
  const previousIndex = state.currentIndex;
  formFields.querySelectorAll("[data-key]").forEach((field) => {
    const value = field.value.trim();
    if (field.dataset.auto === "true") {
      if (value) state.autoAnswers[field.dataset.key] = value;
      else delete state.autoAnswers[field.dataset.key];
      return;
    }
    if (value) state.answers[field.dataset.key] = value;
    else delete state.answers[field.dataset.key];
  });
  if (Object.keys(state.answers).length) state.intakeStartedAt ||= new Date();

  if (generalQuestions.every((q) => state.answers[q.key])) {
    autoPopulationRules.forEach((rule) => {
      if (!state.autoAnswerOverrides[rule.key]) {
        state.autoAnswers[rule.key] = rule.derive(state.answers);
      }
    });
  }

  renderForm();
  persistSubmitter("form-saved");
  showToast("Changes saved and synced with chat");

  const generalComplete = generalQuestions.every((q) => state.answers[q.key]);
  const teamsComplete = applicableTeamQuestions().every((q) => state.answers[q.key]);

  if (generalComplete && teamsComplete) {
    if (state.phase === "review" || state.phase === "submitted") {
      updateStatus();
      appendMessage("assistant", `<p>I’ve synced your form changes. Here is the updated combined review.</p>`);
      appendMessage("assistant", reviewMarkup());
    } else {
      finishIntake();
    }
    return;
  }

  if (generalComplete && state.phase !== "teams") {
    beginTeamQuestions();
    return;
  }

  state.phase = generalComplete ? "teams" : "general";
  state.currentIndex = firstUnansweredIndex(currentQuestions());
  updateStatus();

  if (previousPhase !== state.phase || previousIndex !== state.currentIndex) {
    appendMessage("assistant", `<p>I saved those form answers. We’ll continue with the next unanswered question here.</p>`);
    askCurrentQuestion();
  }
}

function showToast(message) {
  toast.textContent = message;
  toast.hidden = false;
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => { toast.hidden = true; }, 2200);
}

function toggleForm(open) {
  appShell.classList.toggle("form-open", open);
  formDrawer.classList.toggle("open", open);
  formDrawer.setAttribute("aria-hidden", String(!open));
  formToggle.setAttribute("aria-expanded", String(open));
  if (open) {
    updateFormAvailability();
    if (state.phase !== "idle") formSelectTrigger.focus();
  } else {
    toggleFormSelectMenu(false);
    formToggle.focus();
  }
}

function toggleStatus(open) {
  statusPanel.hidden = !open;
  statusToggle.setAttribute("aria-expanded", String(open));
}

function resizeTextarea() {
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 100)}px`;
}

composer.addEventListener("submit", (event) => {
  event.preventDefault();
  submitMessage(messageInput.value);
});

messageInput.addEventListener("input", resizeTextarea);
messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    composer.requestSubmit();
  }
});

suggestions.addEventListener("click", (event) => {
  const button = event.target.closest("[data-message]");
  if (button) submitMessage(button.dataset.message);
});

attachButton.addEventListener("click", () => toggleAttachmentMenu(attachmentMenu.hidden));
documentUpload.addEventListener("change", () => {
  const file = documentUpload.files?.[0];
  if (file) applyDocumentAutofill(file.name);
  documentUpload.value = "";
});
["dragenter", "dragover"].forEach((eventName) => {
  uploadDropzone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadDropzone.classList.add("dragging");
  });
});
["dragleave", "dragend"].forEach((eventName) => {
  uploadDropzone.addEventListener(eventName, () => uploadDropzone.classList.remove("dragging"));
});
uploadDropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  uploadDropzone.classList.remove("dragging");
  const file = event.dataTransfer?.files?.[0];
  if (file) applyDocumentAutofill(file.name);
});

formToggle.addEventListener("click", () => toggleForm(!formDrawer.classList.contains("open")));
sidebarToggle.addEventListener("click", () => toggleSidebar(!appShell.classList.contains("sidebar-open")));
document.querySelector("#new-request-button").addEventListener("click", createNewRequest);
archiveToggle.addEventListener("click", () => toggleArchive(archiveList.hidden));
profileToggle.addEventListener("click", () => toggleProfile(profileMenu.hidden));
profileMenu.addEventListener("click", (event) => {
  const action = event.target.closest("[data-profile-action]");
  if (!action) return;
  showToast(action.dataset.profileAction === "Sign out" ? "Connect your identity provider to enable sign out" : `${action.dataset.profileAction} selected`);
  toggleProfile(false);
});
document.querySelector("#active-request-list").addEventListener("click", (event) => {
  const requestButton = event.target.closest("[data-request-id]");
  if (!requestButton) return;
  const request = requestThreads.find((item) => item.id === requestButton.dataset.requestId);
  if (request) {
    switchRequest(request);
    showToast(`${request.title} selected`);
  }
});
archiveList.addEventListener("click", (event) => {
  const requestButton = event.target.closest("[data-request-id]");
  if (!requestButton) return;
  const request = requestThreads.find((item) => item.id === requestButton.dataset.requestId);
  if (request) {
    switchRequest(request);
    showToast(`${request.title} · ${request.status}`);
  }
});
formSelectTrigger.addEventListener("click", () => {
  closeFieldChoiceMenus();
  toggleFormSelectMenu(formSelectMenu.hidden);
});
formSelectTrigger.addEventListener("keydown", (event) => {
  if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
  event.preventDefault();
  closeFieldChoiceMenus();
  toggleFormSelectMenu(true, true);
  if (event.key === "ArrowUp") {
    formSelectMenu.querySelector("[role=option]:last-child")?.focus();
  }
});
formSelectMenu.addEventListener("click", (event) => {
  const option = event.target.closest("[data-form-value]");
  if (option) selectForm(option.dataset.formValue);
});
formSelectMenu.addEventListener("keydown", (event) => {
  const options = [...formSelectMenu.querySelectorAll("[role=option]")];
  const currentIndex = options.indexOf(document.activeElement);
  if (event.key === "Escape") {
    event.preventDefault();
    toggleFormSelectMenu(false);
    formSelectTrigger.focus();
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  let nextIndex = currentIndex;
  if (event.key === "Home") nextIndex = 0;
  if (event.key === "End") nextIndex = options.length - 1;
  if (event.key === "ArrowDown") nextIndex = (currentIndex + 1) % options.length;
  if (event.key === "ArrowUp") nextIndex = (currentIndex - 1 + options.length) % options.length;
  options[nextIndex]?.focus();
});
formFields.addEventListener("click", (event) => {
  const option = event.target.closest("[data-choice-value]");
  if (option) {
    chooseFieldValue(option.closest(".field-choice"), option);
    return;
  }
  const trigger = event.target.closest(".field-choice-trigger");
  if (!trigger) return;
  const choice = trigger.closest(".field-choice");
  const willOpen = !choice.classList.contains("open");
  closeFieldChoiceMenus(choice);
  toggleFormSelectMenu(false);
  toggleFieldChoiceMenu(choice, willOpen);
});
formFields.addEventListener("keydown", (event) => {
  const choice = event.target.closest(".field-choice");
  if (!choice) return;
  const menu = choice.querySelector(".field-choice-menu");
  const trigger = choice.querySelector(".field-choice-trigger");
  if (event.target === trigger && ["ArrowDown", "ArrowUp"].includes(event.key)) {
    event.preventDefault();
    closeFieldChoiceMenus(choice);
    toggleFormSelectMenu(false);
    toggleFieldChoiceMenu(choice, true, true);
    if (event.key === "ArrowUp") menu.querySelector("[role=option]:last-child")?.focus();
    return;
  }
  if (event.key === "Escape" && !menu.hidden) {
    event.preventDefault();
    toggleFieldChoiceMenu(choice, false);
    trigger.focus();
    return;
  }
  if (menu.hidden || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const options = [...menu.querySelectorAll("[role=option]")];
  const currentIndex = options.indexOf(document.activeElement);
  event.preventDefault();
  let nextIndex = currentIndex;
  if (event.key === "Home") nextIndex = 0;
  if (event.key === "End") nextIndex = options.length - 1;
  if (event.key === "ArrowDown") nextIndex = (currentIndex + 1) % options.length;
  if (event.key === "ArrowUp") nextIndex = (currentIndex - 1 + options.length) % options.length;
  options[nextIndex]?.focus();
});
formFields.addEventListener("input", (event) => {
  const control = event.target.closest("[data-key]");
  if (!control || control.readOnly) return;
  const field = control.closest(".field");
  const answered = Boolean(control.value.trim());
  field.classList.toggle("missing", !answered);
  field.classList.toggle("answered", answered);
  clearDocumentPrefillTreatment(control);
  clearTeamPrefillTreatment(control);
  clearDedupeTreatment(control);
});
detailsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  saveFormAnswers();
});
statusToggle.addEventListener("click", () => {
  toggleStatus(statusPanel.hidden);
});
approvalRail.addEventListener("click", (event) => {
  const step = event.target.closest("[data-stage-target]");
  if (step) selectApprovalStage(step.dataset.stageTarget, true);
});
approvalRail.addEventListener("keydown", (event) => {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  const steps = [...approvalRail.querySelectorAll("[data-stage-target]")];
  const currentIndex = steps.indexOf(document.activeElement);
  let nextIndex = currentIndex;
  if (event.key === "Home") nextIndex = 0;
  if (event.key === "End") nextIndex = steps.length - 1;
  if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % steps.length;
  if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + steps.length) % steps.length;
  if (!steps[nextIndex]) return;
  event.preventDefault();
  selectApprovalStage(steps[nextIndex].dataset.stageTarget, true);
});

document.addEventListener("keydown", (event) => {
  const openChoice = formFields.querySelector(".field-choice.open");
  if (event.key === "Escape" && openChoice) {
    toggleFieldChoiceMenu(openChoice, false);
    openChoice.querySelector(".field-choice-trigger").focus();
    return;
  }
  if (event.key === "Escape" && !formSelectMenu.hidden) {
    toggleFormSelectMenu(false);
    formSelectTrigger.focus();
    return;
  }
  if (event.key === "Escape" && !attachmentMenu.hidden) {
    toggleAttachmentMenu(false);
    attachButton.focus();
    return;
  }
  if (event.key === "Escape" && formDrawer.classList.contains("open")) toggleForm(false);
  if (event.key === "Escape" && !statusPanel.hidden) toggleStatus(false);
});
document.addEventListener("click", (event) => {
  if (!event.target.closest(".field-choice")) closeFieldChoiceMenus();
  if (!formSelectMenu.hidden && !formSelect.contains(event.target)) toggleFormSelectMenu(false);
  if (!statusPanel.hidden && !statusWrap.contains(event.target)) toggleStatus(false);
  if (!profileMenu.hidden && !event.target.closest(".profile-wrap")) toggleProfile(false);
  if (!attachmentMenu.hidden && !event.target.closest(".attachment-menu") && !event.target.closest("#attach-button")) {
    toggleAttachmentMenu(false);
  }
});

const initialMessageTime = document.querySelector("#initial-message-time");
Core.guardedRender(document.querySelector("#app-shell"), "Submitter workspace unavailable", () => {
  const request = currentRequestThread();
  if (request?.conversationHtml) conversationInner.innerHTML = Core.sanitizeHtml(request.conversationHtml);
  if (initialMessageTime?.isConnected) {
    initialMessageTime.dateTime = pageLoadedAt.toISOString();
    initialMessageTime.title = pageLoadedAt.toLocaleString();
    initialMessageTime.textContent = formatRecordedTimestamp(pageLoadedAt);
  }
  if (request) document.querySelector(".title-copy p").textContent = request.title;
  renderRequestLists();
  updateFormAvailability();
  updateStatus();
});
