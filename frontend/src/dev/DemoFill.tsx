import { useState } from "react";
import { isPrefill } from "@/shared/api/types";
import type { AgentState, StateResult } from "@/shared/api/types";

/**
 * DEMO ONLY — walks a request forward one stage per press, answering everything
 * it meets as NOT APPLICABLE, so a walkthrough can reach dispatch without
 * answering ~180 questions by hand.
 *
 * Gated on `import.meta.env.DEV`, so it cannot reach a build. That is the whole
 * reason it is safe to have: it is not a hidden feature behind a flag someone
 * might flip, it is code Vite strips from production output.
 *
 * ONE STAGE PER PRESS, not one run to the end. Running straight through to SEAL
 * blew past the governance-team questionnaire, which is the part worth showing.
 * Press once to reach the teams, look at them, press again to finish.
 *
 * Every question is recorded as NOT APPLICABLE — an empty answer of record.
 * That choice is what makes this fast: writing plausible text would mean a live
 * relevance-judge call per free-text answer, which is ~150 model round trips.
 * `notApplicable` is scored as None by construction: no value to judge, no
 * call, no wait. Blank TYPED answers would be fast too and are wrong — a blank
 * `typed` value is exactly how rejecting a prefill re-opens a question, so the
 * graph would re-serve every one of them and the run would never converge.
 *
 * It is deliberately not clever: this clears questions, it does not pretend to
 * be a submitter. Routing, the confirm gate and the seal are untouched and
 * still have to be walked through properly.
 */

/** The server caps a batch at 40, so run at the ceiling — with no model calls
 *  in the path the only cost is one graph resume per batch, and fewer batches
 *  is strictly less work.
 *
 *  Still SEQUENTIAL: each batch resumes the same graph thread, so two in flight
 *  would be two writes racing for one checkpoint. */
const BATCH = 40;

/** Every branch below either advances the phase or clears at least one
 *  question, so this only trips on a genuine stall. A demo shortcut that hangs
 *  the tab is worse than no shortcut. */
const MAX_STEPS = 400;

/**
 * The three stages a walkthrough moves between.
 *
 * CONFIRM_INTAKE is grouped with INTAKE deliberately: it is the tail of
 * answering round one, not somewhere anyone wants to stop and look. Keying the
 * run on the STAGE rather than the phase also rides out the fact that the
 * phases are not a straight line — answering an intake question can re-open
 * routing and send the run back a phase, which stopped an earlier
 * phase-keyed version dead the first time the phase changed.
 */
type Stage = "intake" | "teams" | "final";

function stageOf(phase: AgentState["phase"]): Stage {
  if (phase === "INTAKE" || phase === "CONFIRM_INTAKE") return "intake";
  if (phase === "TEAM_QUESTIONS") return "teams";
  return "final";
}

/** Where a press that STARTS in each stage lands. */
const DESTINATION: Record<Stage, string> = {
  intake: "the governance teams",
  teams: "finalization",
  final: "finalization",
};

export function DemoFill({
  state,
  onFill,
  onConfirm,
  onProgress,
}: {
  state: AgentState;
  /** Batch-answer. Rejects on HTTP failure. */
  onFill: (
    items: { questionId: string; value: unknown; notApplicable: boolean }[],
  ) => Promise<StateResult>;
  /** Accept the document-derived answers as they stand — the same call the
   *  Confirm Intake screen's own button makes. */
  onConfirm: (questionIds: string[]) => Promise<StateResult>;
  /** Cleared-so-far while a run is in flight, null when idle, plus where it is
   *  heading. The workspace veils the page while this is non-null: each answer
   *  appends a turn, so ~30 of them in a few seconds reads as the page
   *  scrolling itself.
   *
   *  NOTE FOR ANYONE EDITING THIS SIGNATURE: every prop here must also appear
   *  in the destructuring pattern above. A name added only to this type literal
   *  is erased at compile time and leaves the identifier UNBOUND, and
   *  `onProgress?.()` does not protect you — optional call short-circuits on a
   *  null value, not on an unresolvable name. That shipped once: the handler
   *  threw ReferenceError on its first line and the button looked completely
   *  dead, with no error on screen, because React discards the rejected
   *  promise of an async handler. */
  onProgress?: (cleared: number | null, destination?: string) => void;
}) {
  const [running, setRunning] = useState<string | null>(null);

  if (!import.meta.env.DEV) return null;
  // Nothing left to skip once the request is at the seal.
  if (state.phase === "SEAL" || state.phase === "DISPATCHED") return null;

  const destination = DESTINATION[stageOf(state.phase)];

  /** Clear the CURRENT stage, then stop on the boundary. */
  async function sweep(): Promise<void> {
    const startStage = stageOf(state.phase);
    let current = state;
    let cleared = 0;
    let lastServed: string | null = null;

    const report = () => {
      setRunning(`${cleared} cleared`);
      onProgress?.(cleared, DESTINATION[startStage]);
    };

    for (let step = 0; step < MAX_STEPS; step += 1) {
      // The boundary: this stage is done, the next one is on screen.
      if (stageOf(current.phase) !== startStage) return;

      if (current.phase === "INTAKE" && current.currentQuestion) {
        // ONE AT A TIME here, and only here: intake serves a single question
        // and which one comes next depends on the answer before it, so this
        // walks the engine rather than guessing a list.
        const questionId = current.currentQuestion.questionId;
        if (questionId === lastServed) {
          console.warn("[demo-skip] engine re-served", questionId, "— stopping");
          return;
        }
        lastServed = questionId;
        report();
        const result = await onFill([{ questionId, value: null, notApplicable: true }]);
        current = result.state;
        cleared += 1;
        continue;
      }

      if (current.phase === "CONFIRM_INTAKE") {
        const ids = (current.answers ?? []).filter(isPrefill).map((a) => a.questionId);
        report();
        const result = await onConfirm(ids);
        if (result.state.phase === current.phase) {
          console.warn("[demo-skip] confirm did not open the gate — stopping");
          return;
        }
        current = result.state;
        continue;
      }

      if (current.phase === "TEAM_QUESTIONS") {
        // Re-derived every round: confirming a parent can open a conditional
        // child that was not in the first list.
        const pending = current.teamQuestions.filter((q) => q.existingAnswer === null);
        if (pending.length === 0) return;
        const chunk = pending.slice(0, BATCH).map((q) => ({
          questionId: q.questionId,
          value: null,
          notApplicable: true,
        }));
        report();
        const result = await onFill(chunk);
        current = result.state;
        cleared += chunk.length;
        continue;
      }

      console.warn("[demo-skip] no branch for phase", current.phase);
      return;
    }

    console.warn("[demo-skip] hit the", MAX_STEPS, "step guard");
  }

  async function run(): Promise<void> {
    console.log("[demo-skip] pressed", {
      phase: state.phase,
      stage: stageOf(state.phase),
      currentQuestion: state.currentQuestion?.questionId ?? null,
      teamQuestions: state.teamQuestions.length,
    });
    try {
      // Inside the try, all of it. An earlier version reported progress before
      // the try; when that line threw, `finally` never ran, so the veil never
      // came up and the failure was invisible.
      onProgress?.(0, destination);
      setRunning("0 cleared");
      await sweep();
    } catch (error) {
      console.error("[demo-skip] failed", error);
    } finally {
      setRunning(null);
      onProgress?.(null);
      console.log("[demo-skip] finished");
    }
  }

  if (running) {
    return (
      <div className="dvf on">
        <span className="dvf-txt">clearing {running}</span>
      </div>
    );
  }

  // ONE CLICK. No arm-then-confirm: that was a two-click flow rendered at 32%
  // opacity in a corner, so the first click swapped the label for a prompt
  // nobody noticed and the button read as broken. And no `disabled={busy}` —
  // `.dvf-open` has no `:disabled` style, so a disabled button was visually
  // identical to a live one.
  return (
    <div className="dvf">
      <button
        className="dvf-open"
        onClick={run}
        title={`Demo only — answers this stage N/A and moves to ${destination}`}
      >
        skip to {destination}
      </button>
    </div>
  );
}
