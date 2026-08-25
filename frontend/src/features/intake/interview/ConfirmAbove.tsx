import { useEffect, useState } from "react";
import type { Answer } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { cn, plural } from "@/shared/lib/format";
import { IconCheck } from "@/shared/ui/icons";

/**
 * Accept every prefill at or above a relevance score you choose.
 *
 * A document upload can fill fifty questions at once, and each one arrives as
 * an accept / edit / reject gate. Clearing them one at a time is fifty clicks
 * and fifty round trips for a decision a submitter makes once — "the ones the
 * model was sure about are fine, show me the rest."
 *
 * The threshold is theirs to set, not a constant, because what counts as sure
 * depends on the submission: a low-risk vendor renewal and a request touching
 * PHI do not deserve the same bar. Defaults to 90%, which on the observed
 * data separates confident document extractions (0.9–1.0) from partial
 * artifact matches and hedged inferences (≤0.4).
 *
 * The histogram is the point of the control. Before committing anything a
 * submitter can see how the relevance score is actually distributed — that there
 * are, say, 41 answers at 90%+ and 11 below — so the threshold is a decision
 * about their own data rather than a number picked in the dark.
 *
 * Whatever is left below the line stays exactly as it was: still prefilled,
 * still gated, still needing a human. Nothing is auto-accepted for them.
 */

interface ConfirmAboveProps {
  /** Takes ANSWERS, not questions, so the same control serves the team column
   * and the intake confirm gate — the decision ("accept everything the model
   * was sure about") is identical in both, only the set differs. */
  answers: Answer[];
  busy?: boolean;
  /** Compact variant for a team header; the full one heads the column. */
  compact?: boolean;
  /** Named in the copy so "everything above 90%" is never ambiguous about
   * WHOSE questions — this team's, or the whole submission's. */
  scopeLabel: string;
  onConfirm: (questionIds: string[]) => void;
  /** The ids the current threshold would accept, published on every change.
   *  Lets the list highlight exactly what this button is about to commit —
   *  see the preview note below. */
  onPreview?: (questionIds: string[], kind: "accept" | "rest") => void;
}

export function ConfirmAbove({
  answers,
  busy,
  compact,
  scopeLabel,
  onConfirm,
  onPreview,
}: ConfirmAboveProps) {
  const [threshold, setThreshold] = useState(0.9);
  // Looking at what will be ACCEPTED, or at what will be LEFT.
  const [showingBelow, setShowingBelow] = useState(false);

  const prefills = answers.filter(isPrefill);

  // `>= threshold` on the raw score, not on the rounded percentage: an answer
  // shown as "90%" that is really 0.895 must not be swept up by a 90% line
  // the submitter read as exact.
  const above = prefills.filter((a) => (a.relevanceScore ?? 1) >= threshold);
  const below = prefills.length - above.length;

  // Publish the selection so the list can show it.
  //
  // The histogram says HOW MANY sit above the line; it cannot say WHICH, and
  // "accept 3 answers at 50%+" is a commitment to three specific facts a
  // reviewer will later read. Naming them turns a number into a decision:
  // the rows light up, their teams open, and the first one is scrolled to,
  // so the bulk action is reviewed before it is taken rather than after.
  //
  // Both effects sit ABOVE the empty-state return. Hooks after a conditional
  // return run in a different order on the render where the control has
  // nothing to offer, which is exactly the render that happens the moment the
  // last prefill is accepted.
  //
  // Which set is highlighted follows what the submitter is trying to DO. Above
  // the line is what the button will accept. But when nothing clears the bar
  // the interesting rows are the ones BELOW it — the ones that will still need
  // them — and highlighting the empty set left "1 below stays for you" with no
  // way to find that one. The set nobody can act on is never the useful one.
  const shown = showingBelow ? prefills.filter((a) => !above.includes(a)) : above;
  const shownIds = shown.map((a) => a.questionId).join(",");
  useEffect(() => {
    onPreview?.(shownIds ? shownIds.split(",") : [], showingBelow ? "rest" : "accept");
  }, [shownIds, showingBelow, onPreview]);

  // Stop previewing once this control is gone, or the highlight outlives the
  // thing that explained it.
  useEffect(() => () => onPreview?.([], "accept"), [onPreview]);

  if (prefills.length === 0) return null;

  return (
    <div className={cn("cabove", compact && "mini")}>
      <div className="cabove-head">
        <b>{prefills.length} {plural(prefills.length, "answer")} filled in for you</b>
        <span>{scopeLabel}</span>
      </div>

      {/* Slider and action in one row, not a stacked histogram-then-slider-
          then-button tower. Dragging past a cluster and watching the count
          on the button change IS the feedback — a separate chart above it
          said the same thing a second way before you'd touched anything. */}
      <div className="cabove-row">
        <div className="cabove-slider">
          <input
            type="range"
            min={30}
            max={100}
            step={1}
            value={Math.round(threshold * 100)}
            disabled={busy}
            aria-label="Relevance threshold"
            onChange={(e) => setThreshold(Number(e.target.value) / 100)}
            style={{ ["--fill" as string]: `${((Math.round(threshold * 100) - 30) / 70) * 100}%` }}
          />
          <output className="cabove-val">Relevance {Math.round(threshold * 100)}%</output>
        </div>

        <button
          type="button"
          className="cabove-go"
          disabled={busy || above.length === 0}
          onClick={() => onConfirm(above.map((a) => a.questionId))}
        >
          <IconCheck size={11} />
          {above.length === 0
            ? "Nothing at this bar"
            : `Accept ${above.length} ${plural(above.length, "answer")}`}
        </button>
      </div>

      {below > 0 && (
        <button
          type="button"
          className={cn("cabove-rest", showingBelow && "on")}
          onClick={() => setShowingBelow((v) => !v)}
        >
          {below} below that {plural(below, "stays", "stay")} for you to check individually.
          <s>{showingBelow ? "hide" : "show me"}</s>
        </button>
      )}
    </div>
  );
}
