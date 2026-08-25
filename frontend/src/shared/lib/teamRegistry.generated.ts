/* eslint-disable */
// GENERATED FILE — do not edit by hand.
// Source: backend/src/govhub/engine/seed/teams.json   Regenerate: npm run gen:teams
//
// The board's spatial contract. Cluster order and within-cluster order are
// frozen for a session's lifetime, which is what makes "the chip that was
// third in column 4" a durable memory rather than a coincidence of sorting.

export type DomainGroup =
  | "Artificial Intelligence"
  | "BU, Regulatory & LPAC"
  | "Vendor, Offshore & Architecture"
  | "Privacy & Data Governance"
  | "Security";

export type RuleEngagement = "approver" | "informed";
export type RuleRiskTier = "LOW" | "MED" | "HIGH";

export interface RegistryCondition {
  field: string;
  op: string;
  value: unknown;
}

export interface RegistryRule {
  ruleId: string;
  engagement: RuleEngagement;
  riskTier: RuleRiskTier;
  slaHours: number;
  allOf: RegistryCondition[];
  /** Verbatim governance-workbook quote that justifies the rule. */
  sourceText: string;
}

export interface RegistryTeam {
  teamId: string;
  /** Verbatim seed name — used in Act II headers, the seal table and dispatch. */
  teamName: string;
  /** <=18 chars — the board chip label. */
  shortName: string;
  domainGroup: DomainGroup;
  slaHours: number;
  /** Verbatim workbook text for a team that asks for NO artifact — how it
   * reviews rather than what it wants from you. Present only where the
   * source cell described a process instead of requesting something, so it
   * is shown as a note beside the team, never posed as a question. */
  reviewNote?: string;
  /** Request types this team has questions for, or `null` when it asks on
   * every type. A team outside the current request type was never a candidate
   * for it, and counting it as "not involved" overstates the filtering. */
  requestTypes: string[] | null;
  rules: RegistryRule[];
}

export const TEAM_REGISTRY: RegistryTeam[] = [
  {
    teamId: "ai_program_office",
    teamName: "AI Program Office",
    shortName: "AI Program Office",
    domainGroup: "Artificial Intelligence",
    slaHours: 360,
    requestTypes: ["Software Vendor Renewals"],
    rules: [
      { ruleId: "r_aipo_ai", engagement: "approver", riskTier: "MED", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 4-7: AI.1 = YES (or V.3 = YES)." },
    ],
  },
  {
    teamId: "catalyst_lpac",
    teamName: "Catalyst - LPAC Business Unit Regulatory Review",
    shortName: "Catalyst · LPAC",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 672,
    requestTypes: [],
    rules: [],
  },
  {
    teamId: "corporate_comms",
    teamName: "Corporate Communications",
    shortName: "Corporate Comms",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 120,
    requestTypes: [],
    rules: [
      { ruleId: "r_comms_benefit", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "MPI.4", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 27-32: Production AND MPI.4 = YES." },
      { ruleId: "r_comms_friction", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "MPI.5", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 27-32: Production AND MPI.5 = YES." },
    ],
  },
  {
    teamId: "compliance_technology",
    teamName: "Compliance - Technology",
    shortName: "Compliance · Tech",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 360,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_comptech_gi13_vendor", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.13", op: "eq", value: "Yes" }, { field: "PI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_gi13_hosting", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.13", op: "eq", value: "Yes" }, { field: "D.3", op: "includes_any", value: ["ElevanceHealth Hosted – Elevance Health Cloud Instance","Kyndryl Managed","Subsidiary Hosted - Cloud","Subsidiary Hosted - Internally Hosted Data Center","Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"] }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_gi13_protected_data", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.13", op: "eq", value: "Yes" }, { field: "D.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_gi13_ai", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.13", op: "eq", value: "Yes" }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_vendor_hosting", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.1", op: "eq", value: true }, { field: "D.3", op: "includes_any", value: ["ElevanceHealth Hosted – Elevance Health Cloud Instance","Kyndryl Managed","Subsidiary Hosted - Cloud","Subsidiary Hosted - Internally Hosted Data Center","Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"] }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_vendor_protected_data", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.1", op: "eq", value: true }, { field: "D.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_vendor_ai", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.1", op: "eq", value: true }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_hosting_protected_data", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.3", op: "includes_any", value: ["ElevanceHealth Hosted – Elevance Health Cloud Instance","Kyndryl Managed","Subsidiary Hosted - Cloud","Subsidiary Hosted - Internally Hosted Data Center","Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"] }, { field: "D.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_hosting_ai", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.3", op: "includes_any", value: ["ElevanceHealth Hosted – Elevance Health Cloud Instance","Kyndryl Managed","Subsidiary Hosted - Cloud","Subsidiary Hosted - Internally Hosted Data Center","Vendor Hosted - Vendor Servers or Vendor Cloud (SaaS)"] }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
      { ruleId: "r_comptech_protected_data_ai", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.9", op: "eq", value: true }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 19-26: Compliance-Technology activates when any TWO published conditions are Yes (GI.13, PI.1, hosted deployment, D.9, AI.1)." },
    ],
  },
  {
    teamId: "cloud_intake",
    teamName: "Cloud Intake / Adoption",
    shortName: "Cloud Intake",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 120,
    requestTypes: [],
    rules: [
      { ruleId: "r_cloud_prod", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "D.3", op: "includes_any", value: ["ElevanceHealth Hosted – Elevance Health Cloud Instance"] }],
        sourceText: "Trigger Logic rows 12-15: Elevance-hosted cloud AND Production." },
    ],
  },
  {
    teamId: "data_use_enablement",
    teamName: "Data Use Enablement (DUE)",
    shortName: "DUE",
    domainGroup: "Privacy & Data Governance",
    slaHours: 120,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_due_proxy_identifier", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "RBI.7", op: "includes_any", value: ["MCID (Master Consumer Identifier)","Proxy ID"] }],
        sourceText: "Trigger Logic rows 33-37: RBI.7 includes MCID OR Proxy ID." },
      { ruleId: "r_due_prod_gi_12_true", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "GI.12", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
      { ruleId: "r_due_prod_lob_3_true", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "LOB.3", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
      { ruleId: "r_due_prod_mpi_4_true", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "MPI.4", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
      { ruleId: "r_due_prod_mpi_5_true", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "MPI.5", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
      { ruleId: "r_due_prod_pi_4_true", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "PI.4", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
      { ruleId: "r_due_prod_d_7_true", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "D.7", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
      { ruleId: "r_due_prod_d_8_false", engagement: "approver", riskTier: "HIGH", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "D.8", op: "eq", value: false }],
        sourceText: "Trigger Logic rows 38-52: Production AND one of GI.12, LOB.3, MPI.4, MPI.5, PI.4, D.7, or D.8 = NO." },
    ],
  },
  {
    teamId: "fgs_fep_wellpoint",
    teamName: "FGS / FEP / WellPoint Federal",
    shortName: "FGS / FEP / WP",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 168,
    reviewNote: "email only as needed",
    requestTypes: ["Expansion of Data Use"],
    rules: [
      { ruleId: "r_federal_fep", engagement: "approver", riskTier: "MED", slaHours: 168,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "LOB.1", op: "includes_any", value: ["Anthem Federal Employee Program (FEP)"] }],
        sourceText: "Trigger Logic rows 8-11: Production AND FEP line of business." },
      { ruleId: "r_federal_fgs", engagement: "approver", riskTier: "MED", slaHours: 168,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "LOB.1", op: "includes_any", value: ["Federal Government Services (FGS)"] }],
        sourceText: "Trigger Logic rows 83-86: Production AND FGS line of business." },
      { ruleId: "r_federal_wellpoint", engagement: "approver", riskTier: "MED", slaHours: 168,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "LOB.1", op: "includes_any", value: ["WellPoint"] }],
        sourceText: "Trigger Logic rows 161-164: Production AND WellPoint Federal." },
    ],
  },
  {
    teamId: "enterprise_architecture",
    teamName: "Enterprise Architecture",
    shortName: "Enterprise Arch",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 120,
    requestTypes: ["Expansion of Data Use"],
    rules: [
      { ruleId: "r_ea_new_business_process", engagement: "approver", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.16", op: "eq", value: true }],
        sourceText: "Trigger Logic row 54: GI.16 = YES." },
    ],
  },
  {
    teamId: "edom",
    teamName: "EDOM",
    shortName: "EDOM",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 120,
    requestTypes: ["Expansion of Data Use"],
    rules: [
      { ruleId: "r_edom_sensitive_vendor", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.4", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 55-66: PI.4 = YES (one of EDOM's OR conditions)." },
      { ruleId: "r_edom_member_provider", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "MPI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 55-66: MPI.1 = YES (one of EDOM's OR conditions)." },
      { ruleId: "r_edom_delegate_on_behalf", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.11", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 55-66: PI.11 = YES (one of EDOM's OR conditions)." },
      { ruleId: "r_edom_fraud_waste_abuse", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.12", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 55-66: PI.12 = YES (one of EDOM's OR conditions)." },
      { ruleId: "r_edom_enrollee_harm_risk", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "MPI.13", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 55-66: MPI.13 = YES (one of EDOM's OR conditions)." },
      { ruleId: "r_edom_digital_health_product", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "MPI.18", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 55-66: MPI.18 = YES (one of EDOM's OR conditions)." },
    ],
  },
  {
    teamId: "enterprise_standards_governance",
    teamName: "Enterprise Standards Governance (ESG)",
    shortName: "ESG",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 1080,
    requestTypes: [],
    rules: [
      { ruleId: "r_esg_pilot", engagement: "approver", riskTier: "MED", slaHours: 1080,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.5", op: "eq", value: true }, { field: "GI.1", op: "eq", value: "Pilot for Pre-Production Testing or Small-Scale Production Deployment" }],
        sourceText: "Trigger Logic rows 71-82: new/unapproved software for Pilot or Production." },
      { ruleId: "r_esg_prod", engagement: "approver", riskTier: "MED", slaHours: 1080,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.5", op: "eq", value: true }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }],
        sourceText: "Trigger Logic rows 71-82: new/unapproved software for Pilot or Production." },
    ],
  },
  {
    teamId: "legal_data_gov_privacy",
    teamName: "Legal - Data Governance & Privacy",
    shortName: "Legal · Data Gov",
    domainGroup: "Privacy & Data Governance",
    slaHours: 360,
    requestTypes: [],
    rules: [
      { ruleId: "r_ldgp_external_pi", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.6", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 87-90: D.6 = YES OR D.9 = YES." },
      { ruleId: "r_ldgp_protected_data", engagement: "approver", riskTier: "HIGH", slaHours: 360,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 87-90: D.6 = YES OR D.9 = YES." },
    ],
  },
  {
    teamId: "legal_technology_ai",
    teamName: "Legal - Technology-AI",
    shortName: "Legal · Tech-AI",
    domainGroup: "Artificial Intelligence",
    slaHours: 960,
    reviewNote: "We use intake form, architecture diagram and data flow already in GovHub to analyze and utilize GTF DD to ask any questions or clarify any inconsistencies within; questions beyond intake form evolving as law evolves in this space",
    requestTypes: ["Expansion of Data Use"],
    rules: [
      { ruleId: "r_ltai_ai", engagement: "approver", riskTier: "MED", slaHours: 960,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 109-110: AI.1 = YES." },
    ],
  },
  {
    teamId: "legal_tech_commercialization",
    teamName: "Legal - Technology-Commercialization",
    shortName: "Legal · Commercial",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 120,
    reviewNote: "We use intake question already in GovHub as well as prioritization (up to 5) from Carelon business team; once through prioritization and triage, Technology Legal will schedule kickoff call with requestor",
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_ltc_external_client", engagement: "approver", riskTier: "MED", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 117-118: GI.9 = YES." },
    ],
  },
  {
    teamId: "legal_tech_new_novel",
    teamName: "Legal - Technology-Novel or High Risk Tech",
    shortName: "Legal · New/Novel",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 1440,
    reviewNote: "We use intake question already in GovHub and will schedule meeting with requestor/request to present at a GTF DD session if need more information to analyze",
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_ltnn_novel", engagement: "approver", riskTier: "MED", slaHours: 1440,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.11", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 111-116: GI.11, GI.12, or GI.16 = YES." },
      { ruleId: "r_ltnn_unique_use", engagement: "approver", riskTier: "MED", slaHours: 1440,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.12", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 111-116: GI.11, GI.12, or GI.16 = YES." },
      { ruleId: "r_ltnn_business_process", engagement: "approver", riskTier: "MED", slaHours: 1440,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.16", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 111-116: GI.11, GI.12, or GI.16 = YES." },
    ],
  },
  {
    teamId: "occo",
    teamName: "Outbound Comm Compliance (OCCO)",
    shortName: "OCCO",
    domainGroup: "BU, Regulatory & LPAC",
    slaHours: 120,
    requestTypes: ["Expansion of Data Use"],
    rules: [
      { ruleId: "r_occo_edu", engagement: "approver", riskTier: "MED", slaHours: 120,
        allOf: [{ field: "request_type", op: "eq", value: "Expansion of Data Use" }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "MPI.1", op: "eq", value: true }, { field: "MPI.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 123-128: Production AND MPI.1 = YES AND MPI.9 = YES." },
      { ruleId: "r_occo_svr", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "eq", value: "Software Vendor Renewals" }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "MPI.1", op: "eq", value: true }, { field: "MPI.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 123-128: Production AND MPI.1 = YES AND MPI.9 = YES." },
    ],
  },
  {
    teamId: "oagc",
    teamName: "Offshore Advisory and Governance Committee (OAGC)",
    shortName: "OAGC",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 672,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_oagc_offshore", engagement: "approver", riskTier: "MED", slaHours: 672,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "O.1", op: "includes_any", value: ["2. New offshore resources will be used","3. Work will be moved from onshore to offshore resources","4. Responsibilities of existing offshore resources will be expanded","5. Work will be transferred between offshore teams"] }],
        sourceText: "Trigger Logic rows 129-136: O.1 includes a planned offshore change." },
    ],
  },
  {
    teamId: "on_prem_hosting",
    teamName: "On-Prem / Private Hosting",
    shortName: "On-Prem Hosting",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 120,
    requestTypes: ["Expansion of Data Use"],
    rules: [
      { ruleId: "r_onprem_prod", engagement: "approver", riskTier: "MED", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }, { field: "D.3", op: "includes_any", value: ["Kyndryl Managed","ElevanceHealth Hosted – Elevance Health Cloud Instance"] }],
        sourceText: "Trigger Logic rows 137-142 plus the published D.3 internal-hosting option: Production AND internal/private hosting." },
    ],
  },
  {
    teamId: "privacy",
    teamName: "Privacy (PIA)",
    shortName: "Privacy (PIA)",
    domainGroup: "Privacy & Data Governance",
    slaHours: 480,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_privacy_external_pi", engagement: "approver", riskTier: "HIGH", slaHours: 480,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.6", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 145-148: D.6 = YES OR D.9 = YES." },
      { ruleId: "r_privacy_protected_data", engagement: "approver", riskTier: "HIGH", slaHours: 480,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "D.9", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 145-148: D.6 = YES OR D.9 = YES." },
    ],
  },
  {
    teamId: "procurement",
    teamName: "Procurement / Legal-Procurement",
    shortName: "Procurement",
    domainGroup: "Vendor, Offshore & Architecture",
    slaHours: 120,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_proc_vendor", engagement: "approver", riskTier: "MED", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 143-144: vendor involved (PI.1 = YES)." },
    ],
  },
  {
    teamId: "responsible_ai",
    teamName: "Responsible AI (RAI)",
    shortName: "Responsible AI",
    domainGroup: "Artificial Intelligence",
    slaHours: 120,
    requestTypes: [],
    rules: [
      { ruleId: "r_rai_ai", engagement: "informed", riskTier: "LOW", slaHours: 120,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "AI.1", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 159-160: AI.1 = YES." },
    ],
  },
  {
    teamId: "sec_infosec_office",
    teamName: "Security - Information Security Office",
    shortName: "InfoSec Office",
    domainGroup: "Security",
    slaHours: 720,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_iso_prod", engagement: "approver", riskTier: "MED", slaHours: 720,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "GI.1", op: "eq", value: "Production for Go-Live Deployment" }],
        sourceText: "Trigger Logic rows 151-152: GI.1 = Production." },
    ],
  },
  {
    teamId: "sec_pci",
    teamName: "Security - Payment Card Industry (PCI)",
    shortName: "PCI",
    domainGroup: "Security",
    slaHours: 1080,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_pci_edu", engagement: "informed", riskTier: "LOW", slaHours: 1080,
        allOf: [{ field: "request_type", op: "eq", value: "Expansion of Data Use" }, { field: "D.5", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 153-154: D.5 payment-card scope = YES." },
      { ruleId: "r_pci_svr", engagement: "approver", riskTier: "HIGH", slaHours: 1080,
        allOf: [{ field: "request_type", op: "eq", value: "Software Vendor Renewals" }, { field: "D.5", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 153-154: D.5 payment-card scope = YES." },
    ],
  },
  {
    teamId: "sec_vsrm",
    teamName: "Security - Vendor Security Risk Management (VSRM)",
    shortName: "VSRM",
    domainGroup: "Security",
    slaHours: 720,
    requestTypes: ["Expansion of Data Use", "Software Vendor Renewals"],
    rules: [
      { ruleId: "r_vsrm_sensitive_vendor", engagement: "approver", riskTier: "HIGH", slaHours: 720,
        allOf: [{ field: "request_type", op: "exists", value: null }, { field: "PI.4", op: "eq", value: true }],
        sourceText: "Trigger Logic rows 155-158: vendor/delegate access to sensitive information (PI.4 = YES; vendor identity is captured downstream)." },
    ],
  },
];

export const TEAM_BY_ID: Record<string, RegistryTeam> = Object.fromEntries(
  TEAM_REGISTRY.map((t) => [t.teamId, t]),
);

export interface Cluster {
  group: DomainGroup;
  /** Shortened for the 11px cluster header. */
  label: string;
  teams: RegistryTeam[];
}

const CLUSTER_IDS: { group: DomainGroup; label: string; teamIds: string[] }[] = [
  { group: "Artificial Intelligence", label: "AI", teamIds: ["ai_program_office", "legal_technology_ai", "responsible_ai"] },
  { group: "BU, Regulatory & LPAC", label: "BU & REGULATORY", teamIds: ["catalyst_lpac", "corporate_comms", "compliance_technology", "fgs_fep_wellpoint", "legal_tech_commercialization", "legal_tech_new_novel", "occo"] },
  { group: "Vendor, Offshore & Architecture", label: "VENDOR & ARCH", teamIds: ["cloud_intake", "enterprise_architecture", "edom", "enterprise_standards_governance", "oagc", "on_prem_hosting", "procurement"] },
  { group: "Privacy & Data Governance", label: "PRIVACY & DATA", teamIds: ["data_use_enablement", "legal_data_gov_privacy", "privacy"] },
  { group: "Security", label: "SECURITY", teamIds: ["sec_infosec_office", "sec_pci", "sec_vsrm"] },
];

export const CLUSTERS: Cluster[] = CLUSTER_IDS.map((c) => ({
  group: c.group,
  label: c.label,
  teams: c.teamIds.map((id) => TEAM_BY_ID[id]),
}));

export const TEAM_COUNT = TEAM_REGISTRY.length;
