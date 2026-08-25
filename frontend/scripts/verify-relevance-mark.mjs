/**
 * Real assertions on the judged/fixed split, not source greps.
 *
 * The mark rendered in chat is only honest if this function is: get it wrong
 * and 74% of intake shows a confident "high relevance" that no model produced.
 * These run the function, and they encode the backend rule it mirrors
 * (backend/src/govhub/engine/ai/relevance.py + AzureOpenAIProvider.score_relevance_batch).
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { relevanceKind, relevanceTier } from "../src/shared/lib/format.ts";

// Read the sentinel out of the source rather than importing it: queries.ts
// pulls in the whole API client, which will not load standalone. The point is
// the same — the two files must agree, and this fails if either moves.
const queriesSrc = readFileSync(new URL("../src/shared/api/queries.ts", import.meta.url), "utf8");
const PENDING_SCORE = Number(/export const PENDING_SCORE = (-?\d+)/.exec(queriesSrc)?.[1]);
assert.ok(Number.isFinite(PENDING_SCORE), "could not read PENDING_SCORE from api/queries.ts");

// The constants the backend assigns by type, verbatim.
assert.equal(relevanceTier(0.9), "high", "boolean constant must land in 'high'");
assert.equal(relevanceTier(0.95), "high", "select constant must land in 'high'");
assert.equal(relevanceTier(0.85), "high", "number constant must land in 'high'");

// ...which is exactly why a closed type with no evidence must NOT read as judged.
assert.equal(relevanceKind(0.9, "boolean"), "fixed");
assert.equal(relevanceKind(0.95, "select"), "fixed");
assert.equal(relevanceKind(0.95, "multiselect"), "fixed");
assert.equal(relevanceKind(0.85, "number"), "fixed");

// Open-ended answers are genuinely judged.
assert.equal(relevanceKind(0.42, "text"), "judged");
assert.equal(relevanceKind(0.9, "date"), "judged");

// Evidence promotes ANY type to judged: confirming or overruling a quote is a
// real claim about the document, which is what a reviewer needs the number for.
assert.equal(relevanceKind(0.9, "boolean", { documentIds: ["d1"] }), "judged");
assert.equal(relevanceKind(0.9, "boolean", { source: "doc_extracted" }), "judged");
assert.equal(relevanceKind(0.9, "select", { documentIds: [] }), "fixed");

// No score is its own state — never render a mark at all.
assert.equal(relevanceKind(null, "text"), "none");
assert.equal(relevanceKind(undefined, "boolean"), "none");
// A not-applicable answer carries no score, so it cannot show a mark.
assert.equal(relevanceKind(null, "boolean", { source: "not_applicable" }), "none");

// Zero is a real score, not a missing one.
assert.equal(relevanceKind(0, "text"), "judged");
assert.equal(relevanceTier(0), "low");

// The optimistic-write sentinel must never be rendered as a measurement. It
// reached the screen as "-100%" for the ~3s a turn was in flight. Asserted
// against the real constant so a change to either side fails here.
assert.ok(PENDING_SCORE < 0, "the pending sentinel must stay negative for this check to hold");
assert.equal(relevanceKind(PENDING_SCORE, "boolean"), "pending");
assert.equal(relevanceKind(PENDING_SCORE, "text"), "pending");
assert.equal(relevanceKind(PENDING_SCORE, "boolean", { documentIds: ["d1"] }), "pending",
  "pending outranks evidence — there is no score yet to judge either way");
// A real zero is still a real score and must NOT be mistaken for pending.
assert.equal(relevanceKind(0, "text"), "judged");

console.log("Verified relevance mark: judged/fixed split matches the backend rule.");
