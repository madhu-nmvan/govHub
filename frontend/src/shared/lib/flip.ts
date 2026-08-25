import { useLayoutEffect, useRef } from "react";
import type { RefObject } from "react";

/**
 * FLIP (First-Last-Invert-Play) for the routing board.
 *
 * Teams move between the Triggered / Undecided / Ruled-out groups as answers
 * land, and that movement is the whole point of the board — a team silently
 * teleporting from one list to another reads as a re-render, while a team
 * sliding across reads as a decision being made. So: measure every
 * `[data-flip]` element's position on each render, and if it moved since the
 * last one, invert the delta with a transform and let a transition play it
 * back to zero.
 *
 * Elements that are new to the DOM get a `.flip-in` entrance class instead.
 * Honours `prefers-reduced-motion`.
 */
/** A position that does not change when an ancestor scrolls.
 *
 * `getBoundingClientRect` is viewport-relative, so scrolling moves every
 * measurement even though nothing moved on the page. FLIP would then read the
 * scroll distance as a layout change and animate every row by it — which is
 * why scrolling the transcript up and down, or leaving the chat and coming
 * back, sent the messages flying around as though they had reordered.
 *
 * Subtracting the container's own rect cancels that out: both move by the same
 * scroll delta, so the difference is invariant, whichever ancestor scrolls.
 */
type FlipPoint = { top: number; left: number };

/** Past this, a change of position is a re-layout rather than a move. */
const MAX_ANIMATED_SHIFT = 600;

function pointIn(root: HTMLElement, el: HTMLElement): FlipPoint {
  const rootRect = root.getBoundingClientRect();
  const rect = el.getBoundingClientRect();
  return { top: rect.top - rootRect.top, left: rect.left - rootRect.left };
}

export function useFlip(containerRef: RefObject<HTMLElement | null>): void {
  const prev = useRef<Map<string, FlipPoint>>(new Map());

  // No dependency array on purpose: the "first" measurement has to be the
  // position as of the *previous paint*, whatever caused it.
  useLayoutEffect(() => {
    const root = containerRef.current;
    if (!root) return;

    const nodes = Array.from(root.querySelectorAll<HTMLElement>("[data-flip]"));

    // Clear any inversion still playing BEFORE measuring. Without this, a
    // render that lands mid-animation measures the transformed position and
    // folds that offset into the next delta, so every update drifts the cards
    // further from where they belong.
    for (const el of nodes) {
      if (el.style.transform || el.style.transition) {
        el.style.transition = "";
        el.style.transform = "";
      }
    }

    const next = new Map<string, FlipPoint>();
    for (const el of nodes) {
      const id = el.dataset.flip;
      if (id) next.set(id, pointIn(root, el));
    }

    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

    if (!reduced) {
      for (const el of nodes) {
        const id = el.dataset.flip;
        if (!id) continue;
        const rect = next.get(id);
        const before = prev.current.get(id);
        if (!rect) continue;

        if (!before) {
          // New to the board (or newly revealed) — play an entrance instead.
          el.classList.remove("flip-in");
          void el.offsetWidth; // restart the animation
          el.classList.add("flip-in");
          continue;
        }

        const dx = before.left - rect.left;
        const dy = before.top - rect.top;
        if (Math.abs(dx) < 1 && Math.abs(dy) < 1) continue;
        // A transcript that grows above the current row shifts it down by a
        // whole screen or more. That is a re-layout, not a move worth
        // animating, and inverting it drags the row across the viewport from
        // somewhere it never visually was. Snap those instead.
        if (Math.abs(dx) > MAX_ANIMATED_SHIFT || Math.abs(dy) > MAX_ANIMATED_SHIFT) continue;

        el.style.transition = "none";
        el.style.transform = `translate(${dx}px, ${dy}px)`;
        requestAnimationFrame(() => {
          el.style.transition = "transform .52s cubic-bezier(.34,1.12,.4,1)";
          el.style.transform = "";
        });
      }
    }

    prev.current = next;
  });
}
