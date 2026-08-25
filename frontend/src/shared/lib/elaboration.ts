/**
 * Does this question invite an answer in words, on top of its chips?
 *
 * A closed question rendered as Yes/No or a pick-list gives a submitter
 * exactly N ways to reply, and governance questions routinely need an N+1th.
 * The case that surfaced it: Compliance-Technology asks "Are you changing a
 * regulated function?" with the help text
 *
 *     "Indicate whether this request involves changing a regulated function.
 *      If unsure, provide details about the function being modified."
 *
 * — the question's own guidance tells you to provide details, and the composer
 * offered two buttons and nowhere to type. That is the app contradicting its
 * own instructions, and the submitter's only options were to guess Yes, guess
 * No, or go hunting for the assistant toggle.
 *
 * So: the invitation is read out of the question rather than assumed. Where
 * the workbook explicitly asks for detail, the box is open with that
 * instruction as its placeholder. Where it does not, a quiet link is enough —
 * every closed question still HAS the escape, it just is not shouting.
 *
 * Nothing here changes what is asked. It only decides how loudly to offer the
 * way out.
 */

/** "If unsure, provide details about the function being modified." and
 * friends. The captured group is the instruction itself, which becomes the
 * placeholder — echoing the workbook's own words beats inventing a prompt. */
const INVITATIONS: RegExp[] = [
  // "If unsure / if you are not sure, <do something>"
  /\bif\s+(?:you(?:'re| are)?\s+)?(?:unsure|not\s+sure|uncertain)\s*,?\s*([^.;]+)/i,
  // "If yes, explain …" / "If no, describe …" / "If applicable, list …"
  /\bif\s+(?:yes|no|so|applicable|any)\s*,?\s*((?:please\s+)?(?:explain|describe|provide|list|specify|detail|include|attach)[^.;]*)/i,
  // A bare imperative in the guidance: "Provide details about …",
  // "Describe the function being modified".
  /\b((?:provide|describe|explain|specify|list)\s+(?:the\s+|any\s+|all\s+)?[^.;]{6,90})/i,
];

/** Instructions that are about the CHOICE, not about elaborating on it —
 * "Indicate whether…", "Select one from the following list", "Confirm if…".
 * These are describing the chips, and treating them as an invitation to type
 * would open a box under every question in the bank. */
const NOT_AN_INVITATION =
  /^\s*(?:indicate|select|choose|confirm|answer|state)\b/i;

/**
 * Questions the workbook itself marks as conditional — "if applicable",
 * "only as needed", "if any". A submitter these do not apply to currently has
 * no way to say so: the question is `required: true` like every other row (the
 * ingest hard-codes it), so their only options are to invent an answer or
 * leave the submission incomplete. Both are worse than an explicit "not
 * applicable", which is a real governance answer and reads as one to a
 * reviewer.
 *
 * Keyed on the question's own words rather than a flag, for the same reason
 * the placeholder is: the workbook is where this was actually stated.
 */
const OPTIONAL =
  /\b(?:if\s+applicable|only\s+as\s+needed|as\s+needed|if\s+any\b|where\s+applicable|if\s+needed|if\s+relevant|\(optional\))/i;

export function isOptionalQuestion(questionText: string, helpText?: string | null): boolean {
  return OPTIONAL.test(questionText) || OPTIONAL.test(helpText ?? "");
}

export interface Elaboration {
  /** True when the question explicitly asks for detail, so the box opens. */
  invited: boolean;
  /** Placeholder for the input — the workbook's own instruction where there
   * is one, otherwise a neutral prompt. */
  placeholder: string;
}

const FALLBACK = "Type your answer, or add a caveat to the choice above";

function firstSentenceInviting(text: string, allowBareImperative: boolean): string | null {
  // The bare-imperative pattern is last, and is only allowed against
  // GUIDANCE. Run against the question itself it misfires on every ask that
  // happens to begin with a verb — "Provide audit logging for all PHI access
  // and processing activities?" is the question, not an invitation to
  // elaborate on it, and would have opened a box under it.
  const patterns = allowBareImperative ? INVITATIONS : INVITATIONS.slice(0, -1);
  for (const sentence of text.split(/(?<=[.;])\s+/)) {
    const s = sentence.trim();
    if (!s || NOT_AN_INVITATION.test(s)) continue;
    for (const re of patterns) {
      const m = re.exec(s);
      if (m) return m[1].trim().replace(/\s+/g, " ");
    }
  }
  return null;
}

/**
 * `helpText` is checked before the question text: the workbook puts guidance
 * there, and the question itself is usually the bare ask.
 */
export function elaborationFor(
  questionText: string,
  helpText?: string | null,
): Elaboration {
  for (const [source, isGuidance] of [
    [helpText, true],
    [questionText, false],
  ] as const) {
    if (!source) continue;
    const found = firstSentenceInviting(source, isGuidance);
    if (found) {
      // Sentence-case it and drop a trailing "please".
      const cleaned = found.replace(/^please\s+/i, "");
      return {
        invited: true,
        placeholder: cleaned.charAt(0).toUpperCase() + cleaned.slice(1),
      };
    }
  }
  return { invited: false, placeholder: FALLBACK };
}
