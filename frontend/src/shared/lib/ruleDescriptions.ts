import type { RegistryCondition, RegistryRule } from "@/shared/lib/teamRegistry.generated";
import { questionLabel } from "@/shared/lib/questionLabels";
import { formatAnswerValue } from "@/shared/lib/format";

/**
 * "Why was this team activated" in plain English, built from the SAME rule
 * conditions the routing engine actually evaluated (teamRegistry.generated.ts
 * `allOf`), not the workbook's own shorthand for it.
 *
 * The backend's `sourceTexts` is the verbatim workbook cell — real, and the
 * right thing for an audit export, but written for someone already holding
 * the workbook open ("SVR: 'Yes'" means nothing without it). This reads the
 * SAME rule's structured condition instead: field, operator, value — and
 * says the actual sentence a submitter or reviewer can act on without
 * translation.
 */
function describeCondition(cond: RegistryCondition): string {
  const label = questionLabel(cond.field);
  const value = cond.value;

  if (cond.op === "eq") {
    return `${label} is "${formatAnswerValue(value)}"`;
  }
  if (cond.op === "ne") {
    return `${label} is not "${formatAnswerValue(value)}"`;
  }
  if (cond.op === "includes_any") {
    const opts = Array.isArray(value) ? value : [value];
    return `${label} includes ${opts.map((v) => `"${v}"`).join(" or ")}`;
  }
  if (cond.op === "includes_all") {
    const opts = Array.isArray(value) ? value : [value];
    return `${label} includes all of ${opts.map((v) => `"${v}"`).join(", ")}`;
  }
  if (cond.op === "truthy") {
    return `${label} is Yes`;
  }
  if (cond.op === "falsy") {
    return `${label} is No`;
  }
  // Every operator actually in the registry today is handled above; this
  // is a fallback for whatever the workbook adds next, not dead code.
  return `${label} ${cond.op} ${formatAnswerValue(value)}`;
}

function describeRule(rule: RegistryRule): string {
  return rule.allOf.map(describeCondition).join(" and ");
}

/** One readable sentence per rule that actually fired for this team,
 * in the same order the engine listed `matchedRuleIds`. Empty if none of
 * the team's registry rules match an id the engine reported — the caller
 * falls back to the backend's own `sourceTexts` in that case. */
export function describeMatchedRules(rules: RegistryRule[], matchedRuleIds: string[]): string[] {
  const byId = new Map(rules.map((r) => [r.ruleId, r]));
  return matchedRuleIds
    .map((id) => byId.get(id))
    .filter((r): r is RegistryRule => Boolean(r))
    .map(describeRule);
}
