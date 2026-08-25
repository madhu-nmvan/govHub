/**
 * Asking about two or three things at once, the way a person would.
 *
 * A colleague collecting this information does not say "who is the vendor?",
 * wait, "and are they hosting it?", wait, "and is it SaaS?". They ask the
 * cluster and let you answer it in a sentence. One question per turn is what
 * makes the assistant feel like a form with a chat bubble drawn around it,
 * and it is the single biggest remaining tell.
 *
 * PRESENTATION ONLY, like lib/conversational.ts. Clustering changes how many
 * questions are ASKED in one turn; it changes nothing about what is stored,
 * how each answer is validated, or the order of the underlying bank. Every
 * answer still goes through the same batch endpoint and the same per-question
 * validation it would have had on its own.
 *
 * The conservatism here is deliberate. A wrong cluster is worse than no
 * cluster: two unrelated questions in one breath reads as a machine batching
 * work, which is the exact impression this is meant to remove. So the bar for
 * "related" is high and every rule below is a reason to REFUSE to cluster.
 */
import type { TeamQuestion } from "@/shared/api/types";

/** How many questions may share one turn, including the current one.
 *
 * Three is the limit because a person can hold three open questions in their
 * head while composing one reply. Four is a form again — and if you cannot
 * see the last one without scrolling, it will not get answered. */
const MAX_CLUSTER = 3;

/** Types that are quick to answer and therefore safe to stack.
 *
 * A free-text question is excluded on purpose: two of those in one turn is a
 * writing assignment, and the second one reliably gets a one-word answer
 * because the submitter has already spent their attention on the first. */
const QUICK_TYPES = new Set(["boolean", "select"]);

/**
 * The questions to ask alongside `current`, `current` included.
 *
 * Returns a single-element list whenever clustering would be a guess — which
 * is most of the time, and is the correct default.
 */
export function clusterFor(current: TeamQuestion, pending: TeamQuestion[]): TeamQuestion[] {
  // `field` groups have their own, better mechanism: FieldBlock renders the
  // whole roster block as one form. Clustering on top of that would compete
  // with it.
  if (current.kind === "field") return [current];

  // Only stack things that are quick to answer. Anything that needs thought
  // gets the turn to itself.
  if (!QUICK_TYPES.has(current.type)) return [current];

  // A conditional's parent may be in this very cluster, and asking a question
  // whose precondition has not been answered yet is asking a question that may
  // not apply. The gate exists precisely to stop that.
  if (current.kind === "conditional") return [current];

  const team = current.appliesToTeams[0];
  if (!team) return [current];

  const index = pending.findIndex((q) => q.questionId === current.questionId);
  if (index < 0) return [current];

  const out = [current];
  // ADJACENCY, not similarity. The workbook orders each team's questions the
  // way that team thinks about them, so neighbours are related by the domain
  // expert who wrote the sheet — a far better signal than anything inferred
  // from the text. The first neighbour that fails a rule ends the cluster:
  // skipping over it to reach a later match would break the adjacency the
  // whole heuristic rests on.
  for (let i = index + 1; i < pending.length && out.length < MAX_CLUSTER; i++) {
    const next = pending[i];
    if (next.existingAnswer !== null) break;
    if (next.kind === "field" || next.kind === "conditional") break;
    if (!QUICK_TYPES.has(next.type)) break;
    if (next.appliesToTeams[0] !== team) break;
    if (next.group !== current.group) break;
    out.push(next);
  }

  return out;
}

/**
 * How the assistant introduces a cluster.
 *
 * Only ever a lead-in — the questions themselves are rendered individually
 * below it, so this never has to enumerate them and never risks disagreeing
 * with what is on screen.
 */
export function clusterLeadIn(size: number): string | null {
  if (size === 2) return "Two quick ones, related:";
  if (size >= 3) return `${size} quick ones while we're here:`;
  return null;
}
