/**
 * Real assertions against the score narrative, not source-text greps.
 *
 * qualityWhy/riskWhy are the sentences a submitter and a reviewer read to
 * find out why a number is what it is, and the branch that matters most —
 * a submission BELOW the quality threshold — is the one a demo never shows
 * and a real submitter hits first. Source-text checks cannot tell you that
 * branch produces a sentence rather than "undefined", so these run the
 * functions.
 *
 * Node strips the TypeScript types at load; nothing is compiled or mocked.
 */
import assert from "node:assert/strict";
import { firstSentence, qualityWhy, riskWhy } from "../src/shared/lib/scoreNarrative.ts";

const item = (over = {}) => ({
  id: "i1",
  text: "Does the submission answer the majority of the required questions?",
  weight: "medium",
  pointsPossible: 2,
  pointsEarned: 2,
  credit: "full",
  rationale: "Every required question has an answer.",
  ...over,
});

const quality = (over = {}) => ({
  score: 88,
  threshold: 70,
  accepted: true,
  failingItems: [],
  items: [item()],
  ...over,
});

const risk = (over = {}) => ({ score: 20, band: "low", forcedHigh: false, items: [], ...over });

// --- the line that replaced "N rubric items" -------------------------------
// Whatever else changes, neither sentence may describe our config file.
assert.doesNotMatch(qualityWhy(quality()), /rubric item/i);
assert.doesNotMatch(riskWhy(risk({ items: [item({ credit: "yes" })] })), /rubric item/i);

// --- quality: the clean pass ----------------------------------------------
assert.match(qualityWhy(quality()), /All 1 check passed/);
assert.match(qualityWhy(quality()), /Every required question has an answer\./);

// --- quality: accepted, but not perfect -----------------------------------
// "Accepted" is not "nothing left to improve"; the gap still gets named.
const partial = quality({
  items: [item(), item({ id: "i2", credit: "partial", rationale: "The architecture diagram is missing." })],
});
assert.match(qualityWhy(partial), /1 of 2 checks passed/);
assert.match(qualityWhy(partial), /architecture diagram is missing/);

// --- quality: BELOW THRESHOLD — the branch a demo never reaches ------------
const failing = quality({
  score: 41,
  accepted: false,
  items: [
    item({ id: "ok", credit: "full" }),
    item({ id: "bad1", credit: "none", weight: "low", rationale: "Low-weight gap." }),
    item({ id: "bad2", credit: "none", weight: "high", rationale: "No documents were attached." }),
  ],
});
assert.match(qualityWhy(failing), /^2 of 3 checks fell short/);
// The heaviest gap leads, not whichever the rubric happens to list first.
assert.match(qualityWhy(failing), /No documents were attached\./);
assert.doesNotMatch(qualityWhy(failing), /Low-weight gap/);

// --- a rationale the provider never returned -------------------------------
// The deterministic lead has to stand on its own rather than trailing an
// em dash into nothing.
const silent = qualityWhy(quality({ items: [item({ rationale: "" })] }));
assert.equal(silent, "All 1 check passed.");
assert.doesNotMatch(silent, /—\s*$/);

// --- nothing scored yet ----------------------------------------------------
assert.match(qualityWhy(quality({ items: [] })), /not been scored/);
assert.match(riskWhy(risk({ items: [] })), /not been scored/);

// --- risk: credit means PRESENCE here, not goodness ------------------------
// The easiest thing in this file to get backwards: a risk item earning credit
// is a risk that APPLIES, so it must count as a driver, never as a pass.
const driven = risk({
  band: "medium",
  items: [
    item({ id: "r1", credit: "no", weight: "high", rationale: "No PII is processed." }),
    item({ id: "r2", credit: "yes", weight: "medium", rationale: "Vendor staff access the data offshore." }),
  ],
});
assert.match(riskWhy(driven), /1 of 2 risk factors apply/);
assert.match(riskWhy(driven), /offshore/);
assert.doesNotMatch(riskWhy(driven), /No PII is processed/);

// A request with nothing triggered says so, rather than "0 of 10 apply".
assert.equal(riskWhy(risk({ items: [item({ credit: "no" })] })), "No risk factors were identified.");

// --- firstSentence ---------------------------------------------------------
assert.equal(firstSentence("One. Two. Three."), "One.");
assert.equal(firstSentence("No trailing punctuation"), "No trailing punctuation");
assert.equal(firstSentence(""), "");
assert.equal(firstSentence(undefined), "");
const source = `${"alpha ".repeat(60)}end.`;
const long = firstSentence(source);
assert.ok(long.length <= 141, `expected a capped sentence, got ${long.length} chars`);
assert.ok(long.endsWith("…"), "a truncated sentence must show it was truncated");
const body = long.slice(0, -1);
assert.ok(source.startsWith(body), "the kept text must be a prefix of the original, not a rewrite");
assert.doesNotMatch(body, /\s$/, "no dangling space before the ellipsis");
// The cut lands between words: the original continues with a space here.
assert.equal(source[body.length], " ", "truncation must not stop mid-word");

console.log("Verified score narrative: quality pass/partial/below-threshold, risk drivers, and sentence trimming.");
