import { useRef, useState } from "react";
import type { HTMLAttributes, ReactNode } from "react";
import { createPortal } from "react-dom";

interface TooltipProps extends Omit<HTMLAttributes<HTMLDivElement>, "content"> {
  /** A string in every caller so far; widened to ReactNode so a richer
   * tooltip (a bold name, a line break, a second paragraph of justification)
   * can use this same portaled/positioned popover instead of a second
   * tooltip implementation existing beside it. */
  content: ReactNode;
  children: ReactNode;
  /** Default fits a sentence or two. A per-item rubric breakdown (10 rows,
   * each with a weight and a rationale) needs real width to stay readable —
   * pass a wider value rather than forking a second popover component for
   * denser content. */
  maxWidth?: number;
  /** Optional content-height cap. Dense score breakdowns use this to remain
   * compact while still scrolling within the available viewport space. */
  maxHeight?: number;
  /** Keep the default viewport-aware flip everywhere unless a control is a
   * dropdown-like disclosure whose position must stay predictable. */
  placement?: "auto" | "bottom-end" | "right";
}

interface Pos {
  left: number;
  top?: number;
  bottom?: number;
  width: number;
  maxHeight: number;
}

const SHOW_DELAY_MS = 80;
const DEFAULT_MAX_WIDTH = 320;

/**
 * A real tooltip, not the browser's: shows in ~80ms instead of the native
 * ~1s stall, and is styled to match the app instead of an unstyled OS box.
 * Portaled straight to `document.body` and positioned with `getBoundingClientRect`
 * (not CSS `:hover`/`content: attr()`) because every place this is used
 * lives inside a scrolling rail — an absolutely-positioned child would get
 * silently clipped by that ancestor's own `overflow`, which is exactly the
 * kind of bug that's invisible until someone hovers the wrong row.
 *
 * Every other prop (className, data-flip, ...) passes straight through to
 * the anchor element, so this can drop in wherever a plain div with a
 * `title` used to be without disturbing its own layout/FLIP identity.
 */
export function Tooltip({ content, children, maxWidth = DEFAULT_MAX_WIDTH, maxHeight, placement = "auto", ...rest }: TooltipProps) {
  const [pos, setPos] = useState<Pos | null>(null);
  const anchorRef = useRef<HTMLDivElement>(null);
  const showTimerRef = useRef<number | undefined>(undefined);
  const hideTimerRef = useRef<number | undefined>(undefined);

  function keepOpen() {
    window.clearTimeout(hideTimerRef.current);
  }

  function show() {
    window.clearTimeout(showTimerRef.current);
    window.clearTimeout(hideTimerRef.current);
    showTimerRef.current = window.setTimeout(() => {
      const rect = anchorRef.current?.getBoundingClientRect();
      if (!rect) return;
      const width = Math.max(120, Math.min(maxWidth, window.innerWidth - 24));
      const preferredLeft = placement === "bottom-end"
        ? rect.right - width
        : placement === "right"
          ? rect.right + 10
        : rect.left + (rect.width - width) / 2;
      const left = Math.max(12, Math.min(preferredLeft, window.innerWidth - width - 12));
      const spaceBelow = Math.max(48, window.innerHeight - rect.bottom - 14);
      const spaceAbove = Math.max(48, rect.top - 14);
      // Use whichever side has useful room and constrain the panel to that
      // exact space. A long rubric now scrolls inside its own dropdown instead
      // of continuing below (or above) the viewport.
      if (placement === "right") {
        setPos({ left, top: Math.max(12, Math.min(rect.top - 2, window.innerHeight - 60)), width, maxHeight: Math.min(window.innerHeight - 24, maxHeight ?? window.innerHeight - 24) });
      } else if (placement === "auto" && spaceAbove > spaceBelow && (spaceBelow < 320 || rect.bottom > window.innerHeight * 0.58)) {
        setPos({ left, bottom: window.innerHeight - rect.top + 7, width, maxHeight: Math.min(spaceAbove, maxHeight ?? spaceAbove) });
      } else {
        setPos({ left, top: rect.bottom + 7, width, maxHeight: Math.min(spaceBelow, maxHeight ?? spaceBelow) });
      }
    }, SHOW_DELAY_MS);
  }

  function hide() {
    window.clearTimeout(showTimerRef.current);
    window.clearTimeout(hideTimerRef.current);
    hideTimerRef.current = window.setTimeout(() => setPos(null), 180);
  }

  return (
    <div ref={anchorRef} onMouseEnter={show} onMouseLeave={hide} onFocus={show} onBlur={hide} {...rest}>
      {children}
      {pos &&
        createPortal(
          <div
            className="tooltip-pop"
            role="tooltip"
            onMouseEnter={keepOpen}
            onMouseLeave={hide}
            style={{ left: pos.left, top: pos.top, bottom: pos.bottom, width: pos.width, maxHeight: pos.maxHeight }}
          >
            {content}
          </div>,
          document.body,
        )}
    </div>
  );
}
