/**
 * A local, NON-AUTHORITATIVE mirror of backend/src/govhub/engine/routing_engine.py's
 * three-valued rule evaluation, over TEAM_REGISTRY[].rules.
 *
 * It exists for exactly one thing: the hover-ghost on an option row, which has
 * to answer "what would the board look like if I picked this?" in the same
 * frame as the pointer arriving. A round-trip cannot do that.
 *
 * THE CONTRACT (enforce it in review):
 *   1. Preview output renders at 40% opacity and never at full opacity.
 *   2. Preview output is never written to state and never survives
 *      mouseleave / blur.
 *   3. Committed routing always comes from `AgentState.routing`.
 *   4. In dev, every committed answer is diffed against the last preview and
 *      a mismatch is console.warn'd — that warning is the drift alarm.
 */
import type { Routing } from "@/shared/api/types";
import { TEAM_REGISTRY } from "@/shared/lib/teamRegistry.generated";
import type { RegistryCondition, RegistryRule, RegistryTeam } from "@/shared/lib/teamRegistry.generated";

export type AnswerMap = Record<string, unknown>;

/** True / False / null(unknown-yet) — collapsing null into false is exactly how
 * an intake tool silently drops a governance team. */
type Tri = boolean | null;

function isAnswered(answers: AnswerMap, field: string): boolean {
  if (!(field in answers)) return false;
  const v = answers[field];
  if (v === null || v === undefined || v === "") return false;
  if (Array.isArray(v) && v.length === 0) return false;
  return true;
}

function evaluateCondition(cond: RegistryCondition, answers: AnswerMap): Tri {
  if (!isAnswered(answers, cond.field)) return null;
  const actual = answers[cond.field];
  const expected = cond.value;
  switch (cond.op) {
    case "eq":
      return actual === expected;
    case "ne":
      return actual !== expected;
    case "includes_any":
      if (!Array.isArray(actual)) return false;
      return (expected as unknown[]).some((v) => actual.includes(v));
    case "excludes_all":
      if (!Array.isArray(actual)) return true;
      return !(expected as unknown[]).some((v) => actual.includes(v));
    case "exists":
      return true;
    case "gt":
    case "gte":
    case "lt":
    case "lte": {
      const a = Number(actual);
      const e = Number(expected);
      if (Number.isNaN(a) || Number.isNaN(e)) return false;
      if (cond.op === "gt") return a > e;
      if (cond.op === "gte") return a >= e;
      if (cond.op === "lt") return a < e;
      return a <= e;
    }
    default:
      return null;
  }
}

export type RuleState = "TRIGGERED" | "RULED_OUT" | "PENDING";

export function ruleState(rule: RegistryRule, answers: AnswerMap): RuleState {
  let sawUnknown = false;
  for (const cond of rule.allOf) {
    const r = evaluateCondition(cond, answers);
    if (r === false) return "RULED_OUT"; // a conjunction can never recover
    if (r === null) sawUnknown = true;
  }
  return sawUnknown ? "PENDING" : "TRIGGERED";
}

export type TeamState = "TRIGGERED" | "RULED_OUT" | "PENDING";

export function teamState(team: RegistryTeam, answers: AnswerMap): TeamState {
  let sawPending = false;
  for (const rule of team.rules) {
    const s = ruleState(rule, answers);
    if (s === "TRIGGERED") return "TRIGGERED";
    if (s === "PENDING") sawPending = true;
  }
  return sawPending ? "PENDING" : "RULED_OUT";
}

export interface PreviewResult {
  triggered: string[];
  ruledOut: string[];
  undecided: string[];
  complete: boolean;
}

export function previewRouting(answers: AnswerMap): PreviewResult {
  const triggered: string[] = [];
  const ruledOut: string[] = [];
  const undecided: string[] = [];
  for (const team of TEAM_REGISTRY) {
    const s = teamState(team, answers);
    if (s === "TRIGGERED") triggered.push(team.teamId);
    else if (s === "RULED_OUT") ruledOut.push(team.teamId);
    else undecided.push(team.teamId);
  }
  return { triggered, ruledOut, undecided, complete: undecided.length === 0 };
}

const TIER_RANK = { LOW: 0, MED: 1, HIGH: 2 } as const;
const ENGAGEMENT_RANK = { informed: 0, approver: 1 } as const;

/**
 * The same preview, in the wire `Routing` shape — engagement, risk tier, SLA
 * and firing rules all resolved exactly as `team_status` resolves them
 * (highest tier wins, approver escalates over informed, longest SLA wins).
 *
 * This is what makes the optimistic commit lossless: the frame between the
 * click and the server's reply is not a guess about which teams fired, it is
 * the same computation the server is about to run.
 */
export function previewRoutingFull(answers: AnswerMap): Routing {
  const triggered: Routing["triggered"] = [];
  const ruledOut: Routing["ruledOut"] = [];
  const undecided: Routing["undecided"] = [];

  for (const team of TEAM_REGISTRY) {
    const fired = team.rules.filter((r) => ruleState(r, answers) === "TRIGGERED");
    if (fired.length > 0) {
      triggered.push({
        teamId: team.teamId,
        teamName: team.teamName,
        engagement: fired.reduce((a, b) =>
          ENGAGEMENT_RANK[a.engagement] >= ENGAGEMENT_RANK[b.engagement] ? a : b,
        ).engagement,
        riskTier: fired.reduce((a, b) => (TIER_RANK[a.riskTier] >= TIER_RANK[b.riskTier] ? a : b))
          .riskTier,
        slaHours: Math.max(...fired.map((r) => r.slaHours)),
        matchedRuleIds: fired.map((r) => r.ruleId),
        sourceTexts: fired.map((r) => r.sourceText),
        // Zeroed in the optimistic frame. This preview exists to show WHICH
        // teams fire the instant a chip is clicked; question counts depend on
        // the seeded team questionnaires, which the client does not carry.
        // The server's reply lands milliseconds later with the real numbers,
        // and the counts are not rendered during routing anyway.
        questionCounts: { catalog: 0, relevant: 0, answered: 0 },
      });
      continue;
    }
    const pending = pendingFieldsForTeam(team, answers);
    if (pending.length > 0) {
      undecided.push({ teamId: team.teamId, teamName: team.teamName, pendingFields: pending });
    } else {
      ruledOut.push({ teamId: team.teamId, teamName: team.teamName });
    }
  }

  return { triggered, ruledOut, undecided, complete: undecided.length === 0 };
}

/**
 * Which field falsified a rule — the answer to "why is this team ruled out?".
 * A ruled-out team has every rule RULED_OUT, and each rule died on the first
 * of its conditions to read false.
 */
export function falsifyingFields(team: RegistryTeam, answers: AnswerMap): string[] {
  const out: string[] = [];
  for (const rule of team.rules) {
    for (const cond of rule.allOf) {
      if (evaluateCondition(cond, answers) === false) {
        if (!out.includes(cond.field)) out.push(cond.field);
        break;
      }
    }
  }
  return out;
}

/** Fields a rule is still waiting on — mirrors `pending_fields_for_rule`. */
export function pendingFieldsForTeam(team: RegistryTeam, answers: AnswerMap): string[] {
  const out: string[] = [];
  for (const rule of team.rules) {
    if (ruleState(rule, answers) !== "PENDING") continue;
    for (const cond of rule.allOf) {
      if (evaluateCondition(cond, answers) === null && !out.includes(cond.field)) {
        out.push(cond.field);
      }
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Drift alarm
// ---------------------------------------------------------------------------

let lastPreview: { key: string; result: PreviewResult } | null = null;

export function rememberPreview(key: string, result: PreviewResult): void {
  lastPreview = { key, result };
}

/**
 * Dev-only: after a committed answer, compare the routing the server returned
 * against the last preview we showed for that same answer. A mismatch means
 * this file has drifted from routing_engine.py.
 */
export function assertPreviewMatched(key: string, routing: Routing): void {
  if (!import.meta.env.DEV) return;
  if (!lastPreview || lastPreview.key !== key) return;
  const previewed = lastPreview.result;
  lastPreview = null;
  const same = (a: string[], b: string[]) =>
    a.length === b.length && [...a].sort().join() === [...b].sort().join();
  const serverTriggered = routing.triggered.map((t) => t.teamId);
  const serverRuledOut = routing.ruledOut.map((t) => t.teamId);
  if (!same(previewed.triggered, serverTriggered) || !same(previewed.ruledOut, serverRuledOut)) {
    // eslint-disable-next-line no-console
    console.warn(
      "[preview drift] lib/preview.ts disagrees with the server for",
      key,
      { previewed, server: { triggered: serverTriggered, ruledOut: serverRuledOut } },
    );
  }
}
