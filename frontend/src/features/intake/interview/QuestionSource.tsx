/**
 * The ⓘ that keeps the ORIGINAL question reachable.
 *
 * The chat now asks questions in human phrasing (`conversationalText`), which
 * is a real improvement to how this reads — and a real hazard if it is the
 * only wording on screen. A submitter answering a governance question is
 * entitled to see the exact words their answer will be recorded against:
 * whatever they type is filed under the workbook's `text`, dispatched to a
 * reviewing team under that text, and read back under that text months later
 * during an audit. If the friendly paraphrase quietly drifted — narrowed a
 * scope, dropped an "or", turned "material change" into "big change" — the
 * submitter would be answering one question while the record captured another,
 * and nobody downstream would ever see the substitution happen.
 *
 * So the paraphrase is additive and the literal text is never more than one
 * click away. This component is that click. It also names WHO is asking,
 * because "which team wants this" changes how carefully a question is
 * answered, and that context is otherwise only in the left rail.
 *
 * Interaction, deliberately both:
 *   - hover, because that is the cheapest way to check a wording mid-read;
 *   - click, because hover alone is unusable on touch and unreachable by
 *     keyboard, and this is exactly the control that must not be a
 *     mouse-only affordance.
 * A click PINS the panel open so it survives the pointer leaving — reading a
 * 60-word compliance question while keeping the cursor inside a 16px target
 * is not a thing anyone should have to do. Escape closes it and returns focus
 * to the button.
 *
 * The panel is absolutely positioned on purpose. Opening it must not move the
 * question underneath it: this thing gets opened while someone is mid-sentence
 * in the composer, and a transcript that reflows on hover is worse than no
 * disclosure at all.
 */

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

/**
 * The box that will actually CLIP this panel.
 *
 * Not the viewport — the transcript is an `overflow: auto` scrollport a few
 * hundred pixels tall, and a panel that fits the window happily still gets its
 * last two lines sliced off by that container. The first scrollable ancestor
 * is the real boundary, and it is the one to measure against.
 */
function clipBounds(el: HTMLElement): { top: number; bottom: number; left: number; right: number } {
  let node: HTMLElement | null = el.parentElement;
  while (node) {
    const { overflowX, overflowY } = getComputedStyle(node);
    const clips = (value: string) => value === "auto" || value === "scroll" || value === "hidden";
    if (clips(overflowY) || clips(overflowX)) {
      const rect = node.getBoundingClientRect();
      return { top: rect.top, bottom: rect.bottom, left: rect.left, right: rect.right };
    }
    node = node.parentElement;
  }
  return { top: 0, bottom: window.innerHeight, left: 0, right: window.innerWidth };
}

/** Breathing room between the panel and the edge it is avoiding. */
const EDGE_GAP = 10;

/** The design cap, matching `.qsrc-panel` in theme.css. A quotation set much
 *  wider than this stops reading as an aside and starts reading as a column. */
const PANEL_WIDTH = 340;

interface QuestionSourceProps {
  /** The literal question, verbatim from the governance sheet. Never edited,
   * never trimmed, never run through the conversational rewriter. */
  text: string;
  /** Governance team names, already joined for display — TeamChat's own
   * `teamsFor()` output. Null/empty during intake, where routing is not
   * settled yet and no team owns the question. */
  teams?: string | null;
  /** Round one's substitute for a team list: why the agent is asking at all. */
  rationale?: string | null;
}

export function QuestionSource({ text, teams, rationale }: QuestionSourceProps) {
  const panelId = useId();
  const wrapRef = useRef<HTMLSpanElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  // Two independent reasons to be open, tracked separately so that leaving
  // with the mouse cannot close a panel the submitter deliberately clicked
  // open (and so a pinned panel does not spring shut on the first stray
  // mouseleave while they are reading it).
  const [pinned, setPinned] = useState(false);
  const [hovered, setHovered] = useState(false);
  const open = pinned || hovered;

  // Where the panel fits. Below the ⓘ by default; above it when the transcript
  // has scrolled the question close to the bottom of its scrollport, which is
  // the NORMAL case — the chat sticks to the bottom, so the live question (the
  // one whose wording matters most) is exactly the one with no room under it.
  // Left un-flipped this silently ate the last lines of long governance
  // questions, i.e. it failed hardest on the questions that most needed
  // reading in full.
  const panelRef = useRef<HTMLSpanElement>(null);
  const [fit, setFit] = useState<{ dropUp: boolean; maxWidth: number | null; maxHeight: number | null }>({
    dropUp: false,
    maxWidth: null,
    maxHeight: null,
  });

  useLayoutEffect(() => {
    if (!open) {
      setFit({ dropUp: false, maxWidth: null, maxHeight: null });
      return;
    }
    const panel = panelRef.current;
    const button = buttonRef.current;
    if (!panel || !button) return;

    const bounds = clipBounds(button);
    const trigger = button.getBoundingClientRect();
    const height = panel.offsetHeight;
    const below = bounds.bottom - trigger.bottom;
    const above = trigger.top - bounds.top;

    // Measured before paint (useLayoutEffect), so the flip never renders as a
    // visible jump — the panel simply appears on the side it belongs on.
    const dropUp = height + EDGE_GAP > below && above > below;

    // The side we actually landed on may STILL be too short — flipping only
    // picks the roomier side, it does not create room. The longest artifact
    // questions in the bank run past 380 characters, which is taller than
    // either side of a scrolled transcript, and without a cap the overflow was
    // clipped by the scrollport with no scrollbar and no ellipsis.
    //
    // That is the one failure this component must never have: it exists so a
    // submitter can read the EXACT wording their answer is filed against, and
    // silently serving three quarters of that wording is worse than showing
    // none of it, because a cut-off question still looks complete. Capping to
    // the space available and letting the panel scroll keeps every character
    // reachable.
    const room = Math.round((dropUp ? above : below) - EDGE_GAP * 2);

    setFit({
      dropUp,
      // The panel is right-anchored, so only its LEFT edge can escape. Cap it
      // to whatever the clipping box actually gives us; the intake rail is
      // ~311px wide and a fixed 340px panel hangs straight out of it. Never
      // WIDER than the design cap, though — a wide transcript would otherwise
      // stretch this into a 500px slab that reads as a second column.
      maxWidth: Math.max(200, Math.min(PANEL_WIDTH, Math.round(bounds.right - bounds.left - 2 * EDGE_GAP))),
      // A floor of 120px so a pathologically cramped viewport still yields a
      // readable, scrollable panel rather than a sliver.
      maxHeight: Math.max(120, room),
    });
  }, [open, text, teams, rationale]);

  useEffect(() => {
    if (!open) return;

    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      // Focus only comes back to the trigger if it was already in here — a
      // keyboard user who opened this mid-transcript must not lose their
      // place, but someone typing in the composer with the pointer resting on
      // a ⓘ must not have Escape yank the caret out of their message. It also
      // keeps `.focus()` a genuine no-op in the keyboard case, so the focus
      // handler below cannot fire and re-open what Escape just dismissed.
      const restoreFocus = wrapRef.current?.contains(document.activeElement) ?? false;
      setPinned(false);
      setHovered(false);
      if (restoreFocus) buttonRef.current?.focus();
    }

    // Anywhere else is a dismissal. Without this a pinned panel can only be
    // closed by finding this exact 16px button again.
    function onPointerDown(event: MouseEvent) {
      if (wrapRef.current?.contains(event.target as Node)) return;
      setPinned(false);
      setHovered(false);
    }

    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [open]);

  const teamNames = (teams ?? "").trim();

  return (
    <span
      className={`qsrc${open ? " open" : ""}`}
      ref={wrapRef}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        ref={buttonRef}
        className="qsrc-btn"
        aria-expanded={open}
        // Only while the panel exists. The panel is conditionally rendered, so
        // pointing at its id when it is closed is a dangling IDREF — an ARIA
        // validity error, and some screen readers announce it as a broken
        // relationship rather than ignoring it.
        aria-controls={open ? panelId : undefined}
        // Named for what it reveals, not for its shape. "Info" would tell a
        // screen-reader user nothing about why they would want to open it.
        aria-label="Show the exact wording of this question from the governance sheet"
        onClick={() => {
          setPinned((value) => !value);
          setHovered(false);
        }}
        // Keyboard focus reveals it too: tabbing to a disclosure and being
        // told nothing until you activate it is a worse experience than the
        // mouse gets, for no reason.
        onFocus={() => setHovered(true)}
        onBlur={() => setHovered(false)}
      >
        <span aria-hidden="true">i</span>
      </button>

      {open && (
        <span
          className={`qsrc-panel${fit.dropUp ? " up" : ""}`}
          id={panelId}
          role="note"
          ref={panelRef}
          style={{
            ...(fit.maxWidth ? { maxWidth: `${fit.maxWidth}px` } : {}),
            ...(fit.maxHeight ? { maxHeight: `${fit.maxHeight}px` } : {}),
          }}
        >
          <span className="qsrc-label">Exact wording from the governance sheet</span>
          {/* Verbatim. Rendered as its own quoted block so it cannot be
              mistaken for the assistant's paraphrase above it. */}
          <q className="qsrc-verbatim">{text}</q>
          {teamNames && (
            <span className="qsrc-meta">
              <b>Asked by</b>
              <span>{teamNames}</span>
            </span>
          )}
          {rationale && (
            <span className="qsrc-meta">
              <b>Why you are being asked</b>
              <span>{rationale}</span>
            </span>
          )}
          <span className="qsrc-foot">Your answer is recorded against this wording.</span>
        </span>
      )}
    </span>
  );
}
