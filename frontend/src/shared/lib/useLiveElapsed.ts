import { useEffect, useRef, useState } from "react";

/**
 * A clock reading that advances every second between fetches.
 *
 * The server sends elapsed seconds at the instant it answered. Rendering that
 * number as-is makes a clock that never pauses *look* stopped: it only moves
 * when something else happens to refetch. This adds the wall time since that
 * answer arrived, so the seconds on screen actually count.
 *
 * `accruing` is what keeps it honest. Elapsed is BUSINESS time -- a full 24h
 * on weekdays, nothing at all on a weekend or holiday -- so on a Saturday the
 * server's figure genuinely does not move, and a counter ticking anyway would
 * invent time and then snap backwards on the next fetch. When `accruing` is
 * false this holds the server's value exactly.
 *
 * Every new `seconds` value from the server resets the baseline, so the
 * display re-syncs on each refetch rather than drifting further out forever.
 */
export function useLiveElapsed(
  seconds: number | null | undefined,
  accruing: boolean | undefined = true,
): number | null | undefined {
  // Captured together: the server's figure and the moment it landed. Kept in a
  // ref rather than state so re-anchoring never costs an extra render.
  const anchor = useRef({ seconds, at: Date.now() });
  const [, tick] = useState(0);

  if (anchor.current.seconds !== seconds) {
    anchor.current = { seconds, at: Date.now() };
  }

  useEffect(() => {
    if (!accruing || seconds === null || seconds === undefined) return;
    const id = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [accruing, seconds]);

  if (seconds === null || seconds === undefined) return seconds;
  if (!accruing) return seconds;
  return seconds + (Date.now() - anchor.current.at) / 1000;
}
