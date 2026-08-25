/**
 * The things people say mid-form that aren't answers.
 *
 * Offered as chips so common questions are discoverable and reach the agent
 * with consistent wording. Typing the same thing in your own words still
 * works; the chip is the reliable path, not the only one.
 *
 * Rendered above whichever composer is on screen, not inside one.
 *
 * Every action goes through the same free-text path a typed message takes. A
 * chip with its own endpoint would be a second route into the record, and the
 * two would drift. What makes these RELIABLE rather than merely convenient is
 * the other end: `node_chat_turn` matches these exact phrases before it
 * consults any model, so pressing one always does precisely what it says.
 */
// Down to the one chip that matters. "Not available" and "Why this?" were
// dropped: both were just typed messages routed through the same free-text
// path anyway (see the module note below), so a submitter typing "not
// available" or "why do you need this?" in their own words already got the
// identical result — the chips added two more things to scan without adding
// a capability the composer didn't already have. "Skip this one" stays,
// because IT is the one thing typing cannot reliably reach: free-typed
// "skip"/"i don't know"/"skip it" are deliberately NOT treated as a skip
// (see the comment on the button below) — they get a real follow-up instead,
// same as any other reply — so the button is the ONLY way to actually skip,
// and it has to stay visible for that promise to mean anything.
const ACTIONS: { label: string; message: string; title: string; teamOnly?: boolean }[] = [
  {
    // The deliberate exit from the clarify loop, and the ONLY one.
    //
    // The assistant will keep trying to help with a question rather than
    // moving past it — typing "skip" or "i don't know" gets you a rephrasing,
    // an example, then a drafted answer, never a silent advance. That promise
    // is only safe to make because this button is always sitting next to it.
    // So it ships visible from the first turn, not revealed after N failed
    // attempts: an escape hatch you have to earn is a trap with a door on it.
    label: "Skip this one",
    message: "Skip this one",
    title: "Park this question — the reviewing team can follow up directly",
    teamOnly: true,
  },
];

export function QuickActions({
  disabled,
  onSend,
  /** False during Round 1. Those questions decide which governance teams see
   * the request at all, so there is nothing to skip TO — a skipped one is not
   * a gap in the record, it is a team that never learns the request exists.
   * The backend refuses it either way; hiding the chip means never offering
   * something we would only take back. */
  canSkip = true,
}: {
  disabled?: boolean;
  onSend: (text: string) => void;
  canSkip?: boolean;
}) {
  const actions = ACTIONS.filter((a) => canSkip || !a.teamOnly);
  return (
    <div className="dock-quick">
      {actions.map((a) => (
        <button
          key={a.label}
          type="button"
          className={a.teamOnly ? "qa qa-skip" : "qa"}
          disabled={disabled}
          title={a.title}
          onClick={() => onSend(a.message)}
        >
          {a.label}
        </button>
      ))}
    </div>
  );
}
