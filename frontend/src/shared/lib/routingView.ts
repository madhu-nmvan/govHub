/**
 * Derived views over `AgentState` for the ConstellationBoard.
 *
 * Everything here is a pure function of the API payload plus the static
 * TEAM_REGISTRY. Nothing is stored; nothing is re-derived twice. The board
 * memoises on the outputs of `chipStates` + `decidedBy`, which is what makes a
 * poll that returns identical routing produce zero DOM writes.
 */
import type { Answer, Routing } from "@/shared/api/types";
import { CLUSTERS, TEAM_BY_ID, TEAM_REGISTRY } from "@/shared/lib/teamRegistry.generated";
import type { DomainGroup } from "@/shared/lib/teamRegistry.generated";
import { falsifyingFields } from "@/shared/lib/preview";
import type { AnswerMap } from "@/shared/lib/preview";

export type ChipState = "unknown" | "contested" | "triggered" | "ruledOut";

export const STATE_WORD: Record<ChipState, string> = {
  unknown: "OPEN",
  contested: "OPEN",
  triggered: "TRIGGERED",
  ruledOut: "RULED OUT",
};

/**
 * Every team's chip state, including teams the API has not mentioned yet
 * (before the first payload lands, all 23 are `unknown`).
 *
 * `contested` = undecided AND decidable by the question currently on screen.
 * It is the only state the accent may paint on the board, which is what makes
 * "this needs you next" mean one thing.
 *
 * With ONE exception, and it is the important one: when the question on screen
 * can decide *every* open team — which is exactly the state at session start —
 * nothing is contested. Painting all 23 chips navy says nothing that the
 * chorus line above them does not already say once, and it would blow the
 * accent budget on the very first frame. Highlight means "some of these",
 * never "all of these".
 */
export function chipStates(
  routing: Routing | undefined,
  currentQuestionId: string | null,
): Map<string, ChipState> {
  const out = new Map<string, ChipState>();
  for (const t of TEAM_REGISTRY) out.set(t.teamId, "unknown");
  if (!routing) return out;
  for (const t of routing.triggered) out.set(t.teamId, "triggered");
  for (const t of routing.ruledOut) out.set(t.teamId, "ruledOut");

  const decidable = routing.undecided.filter(
    (t) => currentQuestionId && t.pendingFields.includes(currentQuestionId),
  );
  const universal = decidable.length === routing.undecided.length;
  for (const t of routing.undecided) {
    const contested = !universal && decidable.includes(t);
    out.set(t.teamId, contested ? "contested" : "unknown");
  }
  return out;
}

/**
 * Team ids this question can still decide, either way.
 *
 * No local rule evaluation needed — `undecided[].pendingFields` is precisely
 * the engine's own answer to the question, already on the wire.
 */
export function leverage(routing: Routing | undefined, questionId: string | null): string[] {
  if (!routing || !questionId) return [];
  return routing.undecided.filter((t) => t.pendingFields.includes(questionId)).map((t) => t.teamId);
}

/** {questionId: value} — the shape every rule evaluator takes. */
export function answerMap(answers: Answer[]): AnswerMap {
  const out: AnswerMap = {};
  for (const a of answers) out[a.questionId] = a.value;
  return out;
}

/**
 * Which answer decided each team — the attribution glyph on a chip, and the
 * "Decided by Q1" line in the drawer.
 *
 * A triggered team fired the moment the LAST field of some matching rule was
 * answered. A ruled-out team died the moment the last of its rules was
 * falsified, and each rule died on the first of its conditions to read false.
 * Both reduce to "the latest answer in `answers[]` order among a set of
 * fields", which is exactly what a submitter means by "which answer did this".
 */
export function decidedBy(routing: Routing | undefined, answers: Answer[]): Map<string, number> {
  const out = new Map<string, number>();
  if (!routing) return out;
  const order = new Map<string, number>();
  answers.forEach((a, i) => order.set(a.questionId, i));
  const amap = answerMap(answers);

  const latest = (fields: string[]): number | null => {
    let best: number | null = null;
    for (const f of fields) {
      const i = order.get(f);
      if (i === undefined) continue;
      if (best === null || i > best) best = i;
    }
    return best;
  };

  for (const t of routing.triggered) {
    const team = TEAM_BY_ID[t.teamId];
    if (!team) continue;
    const fired = team.rules.filter((r) => t.matchedRuleIds.includes(r.ruleId));
    // Each firing rule completed when its last field arrived; the team fired
    // with whichever of them completed first.
    const completions = fired
      .map((r) => latest(r.allOf.map((c) => c.field)))
      .filter((n): n is number => n !== null);
    if (completions.length) out.set(t.teamId, Math.min(...completions));
  }

  for (const t of routing.ruledOut) {
    const team = TEAM_BY_ID[t.teamId];
    if (!team) continue;
    // Every rule is dead; the team died with the last one to go.
    const deaths: number[] = [];
    for (const rule of team.rules) {
      const killer = rule.allOf
        .map((c) => c.field)
        .filter((f) => falsifyingFields(team, amap).includes(f));
      const i = latest(killer);
      if (i !== null) deaths.push(i);
    }
    if (deaths.length) out.set(t.teamId, Math.max(...deaths));
  }

  return out;
}

/** Per-cluster "decided / total" for the block headers. */
export function clusterCounts(
  states: Map<string, ChipState>,
): Map<DomainGroup, { decided: number; total: number }> {
  const out = new Map<DomainGroup, { decided: number; total: number }>();
  for (const cluster of CLUSTERS) {
    let decided = 0;
    for (const team of cluster.teams) {
      const s = states.get(team.teamId);
      if (s === "triggered" || s === "ruledOut") decided++;
    }
    out.set(cluster.group, { decided, total: cluster.teams.length });
  }
  return out;
}

/**
 * The field every undecided team is waiting on, if there is exactly one.
 * At session start that is `request_type` for all 23 — the single fact the
 * PendingChorus states once instead of 23 times.
 */
export function sharedPendingField(routing: Routing | undefined): string | null {
  if (!routing || routing.undecided.length === 0) return null;
  let shared: string[] | null = null;
  for (const t of routing.undecided) {
    shared = shared === null ? [...t.pendingFields] : shared.filter((f) => t.pendingFields.includes(f));
    if (shared.length === 0) return null;
  }
  return shared && shared.length > 0 ? shared[0] : null;
}

export interface BoardTotals {
  triggered: number;
  ruledOut: number;
  undecided: number;
  decided: number;
  total: number;
  approvers: number;
  rulesFired: number;
}

export function boardTotals(routing: Routing | undefined): BoardTotals {
  const triggered = routing?.triggered ?? [];
  const ruledOut = routing?.ruledOut ?? [];
  const undecided = routing?.undecided.length ?? TEAM_REGISTRY.length;
  return {
    triggered: triggered.length,
    ruledOut: ruledOut.length,
    undecided,
    decided: triggered.length + ruledOut.length,
    total: TEAM_REGISTRY.length,
    approvers: triggered.filter((t) => t.engagement === "approver").length,
    rulesFired: new Set(triggered.flatMap((t) => t.matchedRuleIds)).size,
  };
}
