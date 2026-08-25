import type { QualityScore, RiskScore, RubricItemResult } from "@/shared/api/types";

/**
 * One sentence explaining why a score is the number it is.
 *
 * WHY THIS EXISTS. The dials used to print "10 rubric items" under the gauge.
 * That is a fact about our config file, not about anyone's request — it tells
 * a submitter how many checks we happen to run and nothing about how theirs
 * went. The explanation that would have helped was real, but it was inside a
 * hover tooltip, so the only way to reach it was to already suspect it was
 * there.
 *
 * The shape here is deliberate: a DETERMINISTIC lead ("3 of 10 checks fell
 * short") carrying the fact, then the model's own one-line rationale for the
 * single item that drove the outcome. The lead is arithmetic and cannot be
 * wrong; the rationale is generated and might be clumsy, so it is trimmed to
 * one sentence and never allowed to be the whole message. If a provider
 * returns no rationale at all — the stub does not always — the lead stands on
 * its own and still says something true.
 *
 * NOTE the inversion between the two rubrics, which is the easiest thing in
 * this file to get backwards. For QUALITY, credit is goodness: "full" is a
 * check that passed, and a shortfall is what needs explaining. For RISK,
 * credit is presence: "yes" means the risky thing IS true, so the items
 * earning credit are the ones driving the band up. Same credit vocabulary,
 * opposite meaning — which is why quality looks at the gaps and risk looks at
 * the drivers.
 */

const WEIGHT_RANK: Record<string, number> = { high: 3, medium: 2, low: 1 };

/** How much of an item's credit was awarded. Mirrors scoring_service's
 * `_credit_fraction` — binary items use yes/no, graded ones full/partial/none. */
function creditFraction(credit: string): number {
  switch (credit.toLowerCase()) {
    case "yes":
    case "full":
      return 1;
    case "partial":
      return 0.5;
    default:
      return 0;
  }
}

/** Heaviest first, so the sentence leads with the item that moved the number
 * most rather than whichever one the rubric happens to list first. */
function byWeight(a: RubricItemResult, b: RubricItemResult): number {
  return (WEIGHT_RANK[b.weight] ?? 0) - (WEIGHT_RANK[a.weight] ?? 0);
}

/**
 * One sentence, capped.
 *
 * The rubric prompt asks for a single sentence and usually gets one, but a
 * model that writes three would push the dial card into a wall of text, and
 * this line has to survive being read at a glance during a demo.
 */
export function firstSentence(text: string, maxChars = 140): string {
  const clean = (text ?? "").trim();
  if (!clean) return "";
  const stop = clean.search(/[.!?](\s|$)/);
  const sentence = stop === -1 ? clean : clean.slice(0, stop + 1);
  if (sentence.length <= maxChars) return sentence;
  // Cut on a word boundary; a mid-word ellipsis reads as a rendering bug.
  const cut = sentence.slice(0, maxChars);
  const lastSpace = cut.lastIndexOf(" ");
  return `${(lastSpace > 40 ? cut.slice(0, lastSpace) : cut).replace(/[,;:]$/, "")}…`;
}

function checks(n: number): string {
  return n === 1 ? "1 check" : `${n} checks`;
}

function joined(lead: string, detail: string | undefined): string {
  const tail = firstSentence(detail ?? "");
  return tail ? `${lead} — ${tail}` : `${lead}.`;
}

/** Why the Quality of Submission score is what it is. */
export function qualityWhy(quality: QualityScore): string {
  const total = quality.items.length;
  if (!total) return "This request has not been scored yet.";

  const gaps = quality.items.filter((item) => creditFraction(item.credit) < 1).sort(byWeight);
  const passed = total - gaps.length;

  if (!quality.accepted) {
    // The failing case is the one a submitter actually needs, and the one a
    // demo never shows. Name the shortfall before anything else.
    return joined(
      `${gaps.length} of ${checks(total)} fell short`,
      gaps[0]?.rationale,
    );
  }
  if (gaps.length) {
    // Accepted but not perfect. Still name the gap: "accepted" is not the
    // same as "nothing left to improve", and hiding the difference is how a
    // submitter is surprised by a reviewer's follow-up.
    return joined(`${passed} of ${checks(total)} passed`, gaps[0]?.rationale);
  }
  return joined(
    `All ${checks(total)} passed`,
    [...quality.items].sort(byWeight)[0]?.rationale,
  );
}

/** Why the request risk score is in the band it is. */
export function riskWhy(risk: RiskScore): string {
  const total = risk.items.length;
  if (!total) return "This request has not been scored yet.";

  const drivers = risk.items.filter((item) => creditFraction(item.credit) > 0).sort(byWeight);
  if (!drivers.length) return "No risk factors were identified.";

  return joined(
    `${drivers.length} of ${total} risk ${total === 1 ? "factor applies" : "factors apply"}`,
    drivers[0]?.rationale,
  );
}
