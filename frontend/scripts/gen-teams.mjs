#!/usr/bin/env node
/**
 * Generates src/shared/lib/teamRegistry.generated.ts from backend/src/govhub/engine/seed/teams.json.
 *
 * WHY THIS EXISTS: `AgentState.routing` names teams but carries no
 * `domainGroup`, no rule bodies, and — crucially — says nothing at all about a
 * team until the engine has an opinion about it. The ConstellationBoard needs
 * a stable home for all 23 teams from the very first frame, in a fixed spatial
 * order, before any answer exists. That is static published catalog data, so
 * it is compiled in rather than fetched.
 *
 * The API remains the only source of truth for ROUTING. This file is the only
 * source of truth for LAYOUT (which cluster a team lives in, in what order)
 * and for the local hover-preview evaluator's copy of the rules.
 *
 *   npm run gen:teams          rewrite the file
 *   npm run gen:teams -- --check   fail if it has drifted (CI)
 */
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const SEED = resolve(here, "../../backend/src/govhub/engine/seed/teams.json");
const BANK_SEED = resolve(here, "../../backend/src/govhub/engine/seed/round1_questions.json");
const OUT = resolve(here, "../src/shared/lib/teamRegistry.generated.ts");
const BANK_OUT = resolve(here, "../src/shared/lib/questionBank.generated.ts");

/**
 * Board chip labels. Hand-authored, <=18 characters, so a chip never
 * ellipsizes at 1024px. Truncation is a bug, not a state: if one of these ever
 * clips, shorten the string here — never widen the chip.
 */
const SHORT_NAMES = {
  ai_program_office: "AI Program Office",
  legal_technology_ai: "Legal · Tech-AI",
  responsible_ai: "Responsible AI",
  catalyst_lpac: "Catalyst · LPAC",
  corporate_comms: "Corporate Comms",
  compliance_technology: "Compliance · Tech",
  fgs_fep_wellpoint: "FGS / FEP / WP",
  legal_tech_commercialization: "Legal · Commercial",
  legal_tech_new_novel: "Legal · New/Novel",
  occo: "OCCO",
  cloud_intake: "Cloud Intake",
  enterprise_architecture: "Enterprise Arch",
  edom: "EDOM",
  enterprise_standards_governance: "ESG",
  oagc: "OAGC",
  on_prem_hosting: "On-Prem Hosting",
  procurement: "Procurement",
  data_use_enablement: "DUE",
  legal_data_gov_privacy: "Legal · Data Gov",
  privacy: "Privacy (PIA)",
  sec_infosec_office: "InfoSec Office",
  sec_pci: "PCI",
  sec_vsrm: "VSRM",
};

/** Fixed left-to-right board order. Never sorted, never re-ordered at runtime. */
const CLUSTER_ORDER = [
  ["Artificial Intelligence", "AI"],
  ["BU, Regulatory & LPAC", "BU & REGULATORY"],
  ["Vendor, Offshore & Architecture", "VENDOR & ARCH"],
  ["Privacy & Data Governance", "PRIVACY & DATA"],
  ["Security", "SECURITY"],
];

const teams = JSON.parse(readFileSync(SEED, "utf8"));

const problems = [];
for (const t of teams) {
  if (!SHORT_NAMES[t.teamId]) problems.push(`missing shortName for ${t.teamId}`);
  if (!CLUSTER_ORDER.some(([g]) => g === t.domainGroup)) {
    problems.push(`unknown domainGroup ${JSON.stringify(t.domainGroup)} on ${t.teamId}`);
  }
}
for (const id of Object.keys(SHORT_NAMES)) {
  if (!teams.some((t) => t.teamId === id)) problems.push(`shortName for unknown team ${id}`);
  else if (SHORT_NAMES[id].length > 18) problems.push(`shortName too long: ${id}`);
}
if (problems.length) {
  console.error("gen:teams failed —\n  " + problems.join("\n  "));
  process.exit(1);
}

const s = (v) => JSON.stringify(v);

const teamLines = teams.map((t) => {
  const rules = t.rules
    .map((r) => {
      const conds = r.allOf
        .map((c) => `{ field: ${s(c.field)}, op: ${s(c.op)}, value: ${s(c.value ?? null)} }`)
        .join(", ");
      return (
        `      { ruleId: ${s(r.ruleId)}, engagement: ${s(r.engagement)}, ` +
        `riskTier: ${s(r.riskTier)}, slaHours: ${r.slaHours},\n` +
        `        allOf: [${conds}],\n` +
        `        sourceText: ${s(r.sourceText ?? "")} }`
      );
    })
    .join(",\n");
  const note = t.reviewNote ? `\n    reviewNote: ${s(t.reviewNote)},` : "";
  // Which request types this team actually asks anything about, taken from its
  // own questions' `appliesToRequestType`. `null` means unscoped — it asks on
  // every type. This is what lets "not involved" be counted against the teams
  // that were ever in scope for THIS request rather than against all 23.
  const requestTypes = new Set();
  let unscoped = false;
  for (const q of t.questions ?? []) {
    const v = q.appliesToRequestType;
    if (v == null) { unscoped = true; break; }
    for (const one of Array.isArray(v) ? v : [v]) requestTypes.add(one);
  }
  const rt = unscoped ? "null" : `[${[...requestTypes].sort().map(s).join(", ")}]`;
  return `  {
    teamId: ${s(t.teamId)},
    teamName: ${s(t.teamName)},
    shortName: ${s(SHORT_NAMES[t.teamId])},
    domainGroup: ${s(t.domainGroup)},
    slaHours: ${t.slaHours},${note}
    requestTypes: ${rt},
    rules: [${rules ? `\n${rules},\n    ` : ""}],
  },`;
});

const clusterLines = CLUSTER_ORDER.map(([group, label]) => {
  const ids = teams.filter((t) => t.domainGroup === group).map((t) => s(t.teamId));
  return `  { group: ${s(group)}, label: ${s(label)}, teamIds: [${ids.join(", ")}] },`;
});

const out = `/* eslint-disable */
// GENERATED FILE — do not edit by hand.
// Source: backend/src/govhub/engine/seed/teams.json   Regenerate: npm run gen:teams
//
// The board's spatial contract. Cluster order and within-cluster order are
// frozen for a session's lifetime, which is what makes "the chip that was
// third in column 4" a durable memory rather than a coincidence of sorting.

export type DomainGroup =
${CLUSTER_ORDER.map(([g]) => `  | ${s(g)}`).join("\n")};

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
  /** Request types this team has questions for, or \`null\` when it asks on
   * every type. A team outside the current request type was never a candidate
   * for it, and counting it as "not involved" overstates the filtering. */
  requestTypes: string[] | null;
  rules: RegistryRule[];
}

export const TEAM_REGISTRY: RegistryTeam[] = [
${teamLines.join("\n")}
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
${clusterLines.join("\n")}
];

export const CLUSTERS: Cluster[] = CLUSTER_IDS.map((c) => ({
  group: c.group,
  label: c.label,
  teams: c.teamIds.map((id) => TEAM_BY_ID[id]),
}));

export const TEAM_COUNT = TEAM_REGISTRY.length;
`;

// ---------------------------------------------------------------------------
// The intake bank. Needed client-side for exactly one thing: rendering the
// correct control when a submitter clicks "Ask anyway" on a question the agent
// skipped. `SkippedQuestion` carries only id/text/reason, so without the
// published type + options the only offer would be a free-text box — which
// would post "Yes" against a boolean rule and silently do nothing.
// ---------------------------------------------------------------------------
const bank = JSON.parse(readFileSync(BANK_SEED, "utf8"));

const bankOut = `/* eslint-disable */
// GENERATED FILE — do not edit by hand.
// Source: backend/src/govhub/engine/seed/round1_questions.json   Regenerate: npm run gen:teams

export interface BankQuestion {
  questionId: string;
  text: string;
  type: "text" | "number" | "date" | "boolean" | "select" | "multiselect";
  required: boolean;
  options: string[];
  rationale: string | null;
  /** The reviewed human phrasing, mirrored from the seed.
   *
   * Needed here and not only on the wire because an ANSWER carries no phrasing
   * field — once a question is answered the transcript re-renders it from
   * \`answer.text\`, the literal wording. Without this lookup a question was
   * asked in its human phrasing and then silently rewrote itself into workbook
   * text the instant it was answered, in the same bubble, while the submitter
   * was still looking at it. */
  conversationalText: string | null;
}

export const INTAKE_BANK: BankQuestion[] = [
${bank
  .map(
    (q) => `  { questionId: ${s(q.questionId)}, text: ${s(q.text)}, type: ${s(q.type)},
    required: ${Boolean(q.required)}, options: ${s(q.options ?? [])},
    rationale: ${s(q.rationale ?? null)}, conversationalText: ${s(q.conversationalText ?? null)} },`,
  )
  .join("\n")}
];

export const BANK_BY_ID: Record<string, BankQuestion> = Object.fromEntries(
  INTAKE_BANK.map((q) => [q.questionId, q]),
);
`;

if (process.argv.includes("--check")) {
  const stale = [
    readFileSync(OUT, "utf8") !== out && "teamRegistry.generated.ts",
    readFileSync(BANK_OUT, "utf8") !== bankOut && "questionBank.generated.ts",
  ].filter(Boolean);
  if (stale.length) {
    console.error(`stale, run \`npm run gen:teams\`: ${stale.join(", ")}`);
    process.exit(1);
  }
  console.log(`generated catalog is up to date (${teams.length} teams, ${bank.length} questions).`);
} else {
  writeFileSync(OUT, out, "utf8");
  writeFileSync(BANK_OUT, bankOut, "utf8");
  console.log(
    `wrote ${teams.length} teams / ${CLUSTER_ORDER.length} clusters and ${bank.length} intake questions.`,
  );
}
