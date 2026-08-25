import { useCallback, useEffect, useRef } from "react";

/**
 * Keep a scroll container pinned to its newest content.
 *
 * The naive version of this — "on every render, if we look close to the
 * bottom, scroll to the bottom" — is what shipped first and it fails in a way
 * that is very hard to see. On the first paint the transcript has not finished
 * laying out (fonts, wrapped text, late-measured rows), so it pins to a bottom
 * that is thousands of pixels short of the real one. The content then grows,
 * and from the next render onwards the "are we close to the bottom?" test says
 * no — so it concludes the reader deliberately scrolled up and never pins
 * again. The reader is left at the top of a 15,000px transcript with the
 * question they are being asked far below the fold, and every answer they give
 * appears to vanish.
 *
 * The fix is to stop inferring intent from geometry. Following is a MODE, and
 * only two things change it: the user scrolling away from the bottom turns it
 * off, and returning to the bottom turns it back on. Content growing is not an
 * event about intent, so it cannot end following.
 *
 * A ResizeObserver covers the growth that arrives without a React render —
 * a font landing, an image resolving, a textarea auto-growing. Without it the
 * first paint keeps its short measurement.
 */
export function useStickToBottom<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  // Start following. A conversation opens at its most recent turn.
  const following = useRef(true);

  /** Within this many pixels of the bottom counts as "at the bottom".
   *  Generous because sub-pixel rounding and a trailing margin routinely leave
   *  a few pixels behind after a programmatic scroll. */
  const NEAR = 80;

  const pin = useCallback((smooth = false) => {
    const el = ref.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    el.scrollTo({
      top: el.scrollHeight,
      // Smooth only for a short hop. Animating thousands of pixels takes
      // seconds and the next render cancels it before it lands, which is
      // indistinguishable from not scrolling at all.
      behavior: smooth && distance < el.clientHeight * 2 ? "smooth" : "auto",
    });
  }, []);

  /** Call when the user does something that deserves to be shown its result —
   *  sending a message overrides "I was reading further up". */
  const stickNow = useCallback(() => {
    following.current = true;
  }, []);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const onScroll = () => {
      const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
      const atBottom = distance <= NEAR;
      following.current = atBottom;
    };

    // Content that grows without a render: a font loading, a row measuring,
    // the composer above resizing this container. Pin again if still following.
    const observer = new ResizeObserver(() => {
      if (following.current) pin(false);
    });
    observer.observe(el);
    if (el.firstElementChild) observer.observe(el.firstElementChild);

    el.addEventListener("scroll", onScroll, { passive: true });
    // First pin after layout has actually settled.
    const raf = requestAnimationFrame(() => pin(false));

    return () => {
      el.removeEventListener("scroll", onScroll);
      observer.disconnect();
      cancelAnimationFrame(raf);
    };
  }, [pin]);

  return { ref, pin, stickNow, isFollowing: following };
}
