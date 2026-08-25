/**
 * Asking like a person, not reading a spreadsheet aloud.
 *
 * The team bank is 527 rows lifted out of a governance workbook, and a good
 * number of them are FORM LABELS rather than questions — "Business Owner
 * Supervisor Name", "Contact Phone Number", "APM Number". Rendered straight
 * into a chat bubble under an "AI" avatar they read as a machine dictating
 * field names, which is exactly the tone this product is trying not to have.
 *
 * PRESENTATION ONLY. Nothing here touches the question of record: the ledger,
 * the tooltips, the sealed package and the audit trail all keep the stored
 * text verbatim (`full()` in questionText.ts). This module decides how the
 * assistant SAYS a question, never what was asked. That separation is what
 * makes it safe to be liberal here — a rephrasing that misfires is a clumsy
 * sentence, not a corrupted record.
 *
 * Deterministic, and no model calls. Two reasons: a live rephrase per question
 * costs ~1.5s (the same judge round trip that made demo fill unusable), and a
 * demo that words its questions differently on every run is one you cannot
 * narrate. Same input, same sentence, every time.
 */

import type { Answer } from "@/shared/api/types";
import { formatAnswerValue, relevanceTier } from "@/shared/lib/format";
import { display } from "@/shared/lib/questionText";

// ---------------------------------------------------------------------------
// Field labels → questions
// ---------------------------------------------------------------------------

/** Trailing markers the workbook uses that a person would never say. */
const REQUIRED_STAR = /\s*\*+\s*$/;
/** "3.Initial Go-Live Date", "7.If an expansion…" — worksheet row numbers. */
const ROW_NUMBER = /^\s*\d+\s*[.)]\s*/;
/** Workbook identifiers belong to the record/form, not spoken dialogue. */
// `[a-z]?` for the sub-lettered rows the workbook uses for follow-ups —
// LOB.4b, PI.2a, RBI.5a, RI.2b. Without it the code matched only "LOB.4" and
// the trailing "b" stopped the whole pattern, so every one of those questions
// was spoken to the submitter with its spreadsheet code still on the front:
// "LOB.4b Which Carelon department or function will be impacted?".
const QUESTION_CODE = /^\s*[A-Z][A-Z0-9_-]*\.\d+[a-z]?\s+/;
/** "(Vendors only)", "(formerly ELT Member)" — asides, kept but demoted. */
const PARENTHETICAL = /\s*\(([^)]*)\)\s*$/;

/**
 * The attribute a field is after, and how a person asks for it.
 *
 * Order matters: "Business Owner Supervisor Name" must match `Name` on the
 * SUBJECT "Business Owner Supervisor", so the longest suffixes are tried
 * first and the remainder becomes the subject.
 */
const ATTRIBUTES: { suffix: RegExp; ask: (subject: string) => string }[] = [
  { suffix: /\s+Email Address$/i, ask: (s) => `What's the email address for the ${s}?` },
  { suffix: /\s+Phone Number$/i, ask: (s) => `What's the phone number for the ${s}?` },
  { suffix: /\s+Department$/i, ask: (s) => `Which department is the ${s} in?` },
  { suffix: /\s+Email$/i, ask: (s) => `What's the ${s}'s email?` },
  { suffix: /\s+Title$/i, ask: (s) => `What's the ${s}'s job title?` },
  { suffix: /\s+Name$/i, ask: (s) => `Who is the ${s}?` },
  { suffix: /\s+Number$/i, ask: (s) => `What's the ${s} number?` },
  { suffix: /\s+Date$/i, ask: (s) => `What's the ${s} date?` },
];

/**
 * Words that mean "a person holds this".
 *
 * Matched anywhere in the label rather than as an exact list, because the
 * workbook writes the same idea a dozen ways — "Business Owner", "Project
 * Manager/Business Owner", "Leadership Sponsor", "Business Owner/VP-level
 * contract owner". Asking "who" is right for every one of them, and enumerating
 * the variants would only work until the next workbook revision.
 */
const ROLE =
  /\b(owner|manager|lead|leader|sponsor|contact|submitter|approver|officer|director|supervisor|delegate|steward)\b/i;

/**
 * "Name of X" is the workbook's other shape, and it inverts: the attribute
 * leads and the subject follows.
 */
const NAME_OF = /^name of\s+(.+)$/i;

/** Proper nouns the workbook uses that must keep their capital. */
const PROPER = /^(elevance|health|wellpoint|carelon|anthem|medicare|medicaid)$/i;

/**
 * A label, lowered into the middle of a sentence.
 *
 * Word by word rather than just the first character: "Project
 * Manager/Business Owner" lowered only at the front reads "project Manager or
 * Business Owner", which looks like a bug and is one. Acronyms keep their
 * case (APM, VP, IT, PHI) because lowering them makes them unreadable, and so
 * do the handful of proper nouns above.
 */
function lower(s: string): string {
  return s
    .split(/(\s+|\/)/)
    .map((word) => {
      if (!word.trim()) return word;
      // ALL-CAPS of two or more is an acronym: APM, VP, PHI, OAGC.
      if (/^[A-Z0-9][A-Z0-9.-]+$/.test(word)) return word;
      if (PROPER.test(word.replace(/[^A-Za-z]/g, ""))) return word;
      return word.charAt(0).toLowerCase() + word.slice(1);
    })
    .join("");
}

/**
 * A field label, asked as a question — or the label unchanged when no rule
 * fits, which is the correct outcome far more often than a forced rewrite.
 */
export function fieldAsQuestion(raw: string): string {
  let text = display(raw).replace(ROW_NUMBER, "").replace(REQUIRED_STAR, "").trim();
  if (!text) return display(raw);

  // Already a question — the workbook has plenty that are.
  if (text.endsWith("?")) return text;

  // Hold any trailing aside back and re-attach it, so "(Vendors only)" does
  // not end up buried mid-sentence.
  let aside = "";
  const paren = text.match(PARENTHETICAL);
  if (paren) {
    aside = ` (${paren[1]})`;
    text = text.replace(PARENTHETICAL, "").trim();
  }

  const nameOf = text.match(NAME_OF);
  if (nameOf) return `Who is the ${lower(nameOf[1].trim())}?${aside}`;

  for (const { suffix, ask } of ATTRIBUTES) {
    if (suffix.test(text)) {
      const subject = text.replace(suffix, "").trim();
      // A one-word subject that IS the attribute ("Number", "Date") has
      // nothing left to name — better to leave the label alone.
      if (subject && subject.toLowerCase() !== text.toLowerCase()) {
        return `${ask(lower(subject))}${aside}`;
      }
    }
  }

  // "Enter the Database Assessment Request Number" — already imperative.
  if (/^(enter|provide|list|specify|attach|describe|identify|select|indicate)\b/i.test(text)) {
    return `${text}${aside}`;
  }

  // A bare label naming a role: ask who. "Project Manager/Business Owner"
  // becomes "Who's the project manager or business owner?" — the slash is the
  // workbook's shorthand for "either of these", so it reads as "or".
  if (ROLE.test(text) && text.split(/\s+/).length <= 8) {
    return `Who's the ${lower(text).replace(/\s*\/\s*/g, " or ")}?${aside}`;
  }

  // Any other short noun phrase — "Application Name" is handled above, but
  // "APM Number" style labels with no recognised suffix land here.
  if (!/[.?!]$/.test(text) && text.split(/\s+/).length <= 6) {
    return `What's the ${lower(text)}?${aside}`;
  }

  return `${text}${aside}`;
}

// ---------------------------------------------------------------------------
// Other kinds
// ---------------------------------------------------------------------------

const ARTIFACT_LEAD = /^please attach or describe the required artifact\(s\):\s*/i;
/** 'If you selected "yes," …' — refers to a selection that is not on screen.
 *
 * The quote class covers straight double, straight single, and both curly
 * forms. The workbook writes «"yes,"» and the reviewed phrasing writes
 * «'yes,'»; a pattern that only knew the workbook's quotes matched the raw
 * text and silently missed every rewritten question, which is exactly how a
 * conditional reached a submitter still saying "If you selected yes". */
const QUOTE = '["\'\u2018\u2019\u201C\u201D]?';
const IF_SELECTED = new RegExp(
  `^if you (?:selected|answered)\\s+${QUOTE}yes,?${QUOTE},?\\s*(?:to\\s+)?`,
  "i",
);
const IF_ANY = /^if you selected any\s+/i;

/**
 * How the assistant asks THIS question, given what kind of row it is.
 *
 * The conditional rewrite is the one that matters most. 'If you selected
 * "yes," list the previous AIO proposal number' points at a selection made
 * somewhere above — true on a paper form, meaningless in a conversation where
 * the parent question was the previous turn. In a chat the honest phrasing is
 * "Since you said yes:", because that is literally what just happened.
 */
export function asAsked(raw: string, kind?: string | null): string {
  const text = naturalize(display(raw).replace(QUESTION_CODE, ""));

  if (kind === "field") return fieldAsQuestion(raw);

  if (kind === "artifact") {
    const body = text.replace(ARTIFACT_LEAD, "").trim();
    return body ? `Could you attach ${body.charAt(0).toLowerCase()}${body.slice(1).replace(/[.?!]?$/, "?")}` : text;
  }

  if (kind === "conditional") {
    if (IF_ANY.test(text)) {
      return text.replace(IF_ANY, "For the ").replace(/\s+above,?\s*/i, " you picked, ");
    }
    if (IF_SELECTED.test(text)) {
      const rest = text.replace(IF_SELECTED, "").trim();
      return `Since that's a yes — ${lower(rest)}`;
    }
    return text.replace(ROW_NUMBER, "");
  }

  return text.replace(ROW_NUMBER, "");
}

/** Presentation-only rewrites for recurring workbook phrasing. The stored
 * question, sealed package, reviewer view and audit record remain verbatim. */
function naturalize(text: string): string {
  return text
    .replace(/\bgOV\b/g, "Gov")
    .replace(/^Does the technology solution\b/i, "Does this solution")
    .replace(/^Does the technology\b/i, "Does this technology")
    .replace(/^Is the technology solution\b/i, "Is this solution")
    .replace(/^What is\/are\b/i, "What are")
    .replace(/^Please indicate\b/i, "Please share");
}

// ---------------------------------------------------------------------------
// Connective tissue
// ---------------------------------------------------------------------------

export interface LeadInContext {
  /** The team asking now. */
  teamName: string;
  /** The team that asked the previous question, if any. */
  previousTeamName?: string | null;
  /** Outstanding for this team, including the one being asked. */
  remainingForTeam: number;
  /** Whether anything has been answered yet in this phase. */
  isFirst: boolean;
}

/**
 * One short sentence before the question, or null.
 *
 * Deliberately sparse. A line before EVERY question is chatter, and chatter is
 * what makes an assistant feel fake rather than human — a person says "right,
 * next team" when the team changes and otherwise just asks the next thing.
 * So this speaks at exactly three moments: the first question, a change of
 * team, and the last one a team is waiting on.
 */
export function leadIn(ctx: LeadInContext): string | null {
  const { teamName, previousTeamName, remainingForTeam, isFirst } = ctx;

  if (isFirst) {
    return `${teamName} is up first — ${countPhrase(remainingForTeam)} from them.`;
  }

  if (previousTeamName && previousTeamName !== teamName) {
    return `That's ${previousTeamName} done. Over to ${teamName} — ${countPhrase(
      remainingForTeam,
    )}.`;
  }

  if (remainingForTeam === 1) return `Last one for ${teamName}.`;

  return null;
}

function countPhrase(n: number): string {
  if (n <= 1) return "one question";
  if (n === 2) return "two questions";
  if (n <= 4) return `${n} quick ones`;
  return `${n} questions`;
}

/**
 * The live "how far along are we" line, shown above the question currently
 * being asked. Replaces a bare "Intake Questions · 27" — a number with no
 * stated total tells a submitter nothing about how much is left, only which
 * attempt this is.
 *
 * `remaining` counts the question on screen as part of what's left, so 1
 * means this is the last one. Above that, this asks the same thing a person
 * would after saying how many are left: do you want to keep going?
 */
export function progressLine(answered: number, remaining: number): string {
  if (remaining <= 1) return `${answered} down — just this one left.`;
  return `${answered} down, ${countPhrase(remaining)} to go — want to finish them now?`;
}

// ---------------------------------------------------------------------------
// Reacting to what was just answered
// ---------------------------------------------------------------------------

/** Deterministic (same id -> same pick), not random — same discipline as
 * `leadIn`: a demo that reacts differently on every run cannot be narrated,
 * and a person doesn't actually vary their acknowledgments at random either,
 * they just don't say the exact same four words every time. */
function pickByHash(list: string[], seed: string): string {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return list[h % list.length];
}

const HIGH = ["Got it.", "Perfect, noted.", "Got that, thanks."];
const MEDIUM = ["Noted — recorded.", "Okay, got it.", "Noted, thanks."];
const LOW = [
  "Noted — I'll flag that one for the reviewing team to take a closer look at.",
  "Got it, though I'd expect the team to come back on that one.",
  "Recorded — that one's worth a second look before it goes out.",
];

/**
 * The same three tiers, for answers short enough to echo back — `{v}` is the
 * answer's own words.
 *
 * Every one of these used to be a single hard-coded template, so a run of
 * yes/no questions produced "Yes — got it." / "No — got it." / "No — got it."
 * forever. That is the single thing that made the transcript read as a form
 * being filled in rather than a conversation: not the words, the REPETITION.
 *
 * Two rules make the difference. First, variety — same `pickByHash` discipline
 * as everywhere else in this file, so it is deterministic per question rather
 * than random. Second, and more important, NOT EVERY LINE ECHOES: a person
 * does not repeat your answer back to you eight times in a row. The variants
 * without `{v}` are the ones doing that work, so consecutive turns alternate
 * between echoing and simply acknowledging.
 */
const HIGH_WITH_VALUE = [
  "{v} — got it.",
  "Got it.",
  "Noted, thanks.",
  "{v}. Noted.",
  "Perfect.",
  "Got that — {v}.",
];
const MEDIUM_WITH_VALUE = [
  "{v} — noted.",
  "Okay, noted.",
  "{v}. Recorded.",
  "Noted, thanks.",
];
const LOW_WITH_VALUE = [
  "{v} — noted, though I'd flag that one for the team to look at closely.",
  "Noted, though I'd expect them to come back on that one.",
  "{v} — noted. That one's worth a second look before it goes out.",
];

/**
 * Yes/no answers, reacted to as yes/no answers.
 *
 * Booleans are the bulk of round one, and running them through the generic
 * lists above meant the two OPPOSITE answers to a risk question got the same
 * three words. "Does this carry regulatory risk?" → "No" → "Got it." says
 * nothing a person would say; "Nothing to flag there, then." says the thing
 * the answer actually means, and makes the next "Yes" land as a change of
 * direction rather than more of the same.
 *
 * Deliberately NOT interpretive beyond the polarity. This module has no idea
 * which teams a question routes to (`ichat-decides` tried that and was
 * removed), so it must never imply a consequence — "that keeps Legal out of
 * this" would be a claim about routing that nothing here can stand behind.
 * These say only "I heard a no" / "I heard a yes", in a person's words.
 */
const BOOLEAN_NO = [
  "No — noted.",
  "Nothing to flag there, then.",
  "Got it, that's a no.",
  "No — that keeps this one simple.",
];
const BOOLEAN_YES = [
  "Yes — noted.",
  "Good to know.",
  "Got it, that's a yes.",
  "Noted — thanks for flagging that.",
];

/**
 * A short, human reaction to an answer that's already on record — this IS
 * the "score the answer and give feedback" step, said the way a person says
 * it rather than shown as a confidence meter bolted under the submitter's
 * own words.
 *
 * The score decides WHICH reaction gets picked and is never spoken aloud.
 * Naming a percentage in the middle of a sentence is how a form talks, not
 * how a colleague does — "I'd flag that for the team" carries the same
 * information and reads like someone actually reacted to what you said. The
 * exact number is still one hover away on the answer itself, for anyone who
 * genuinely wants it.
 */
export function reactionTo(answer: Answer): string {
  // The deliberate blanks. These are answers of record, so they DO belong in
  // the transcript — but none of them is something to be pleased about, and
  // the score-based path below would read a scoreless answer as a confident
  // one and reply "Perfect, noted." to someone who just pressed Skip. Each
  // gets a reaction that matches what actually happened.
  if (answer.source === "skipped_by_user") {
    return "Skipped — I'll flag it for the team to follow up on.";
  }
  if (answer.source === "not_available") {
    return "Noted as unavailable.";
  }
  if (answer.source === "not_applicable") {
    return "Noted — doesn't apply here.";
  }

  const score = answer.relevanceScore;
  const tier = score === null || score === undefined ? "high" : relevanceTier(score);
  const value = answer.value === null || answer.value === undefined ? "" : formatAnswerValue(answer.value);
  const shortValue = value && value.length <= 40 && !Array.isArray(answer.value) ? value : null;

  const withValue = (list: string[]) =>
    pickByHash(list, answer.questionId).replace("{v}", shortValue as string);

  // Polarity first, but only when the answer is confidently right. A boolean
  // that scored low still needs the "worth a second look" line below — being
  // a yes/no does not make a thin answer a good one.
  if (typeof answer.value === "boolean" && tier === "high") {
    return pickByHash(answer.value ? BOOLEAN_YES : BOOLEAN_NO, answer.questionId);
  }

  if (tier === "high") {
    return shortValue ? withValue(HIGH_WITH_VALUE) : pickByHash(HIGH, answer.questionId);
  }
  if (tier === "medium") {
    return shortValue ? withValue(MEDIUM_WITH_VALUE) : pickByHash(MEDIUM, answer.questionId);
  }
  return shortValue ? withValue(LOW_WITH_VALUE) : pickByHash(LOW, answer.questionId);
}


/**
 * A conditional question, phrased so it can be read on its own.
 *
 * The workbook writes these as "If you selected \"yes,\" list the previous AIO
 * proposal number" — which works on a spreadsheet, where the row it refers to
 * is directly above it, and falls apart in a chat that shows one question at a
 * time. The referenced answer is off-screen, and can even have been filled from
 * an uploaded document, so the submitter is asked about a "yes" they have never
 * seen and did not give.
 *
 * `asAsked` has always fixed this for raw workbook text. It needs to be applied
 * to the REVIEWED phrasing too: the phrasing pass rewrote the question without
 * recognising "If you selected yes" as a sheet artifact — it reads like part of
 * the question rather than a cross-reference — so the rewrite preserved it, and
 * because reviewed phrasing bypasses `asAsked`, conditionals silently lost the
 * one treatment they most needed.
 *
 * "Since that's a yes" rather than "Since you said yes" on purpose. The gate is
 * frequently answered by the document extractor, not the submitter, and telling
 * someone they said something they never said is a small lie the rest of the
 * transcript gives them no way to check.
 */
export function asConditional(text: string): string {
  const trimmed = (text ?? "").trim();
  if (IF_ANY.test(trimmed)) {
    return trimmed.replace(IF_ANY, "For the ").replace(/\s+above,?\s*/i, " you picked, ");
  }
  if (IF_SELECTED.test(trimmed)) {
    return `Since that's a yes — ${lower(trimmed.replace(IF_SELECTED, "").trim())}`;
  }
  return trimmed;
}
