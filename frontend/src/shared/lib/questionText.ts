/**
 * Presentation-only tidying of governance question text.
 *
 * THE RULE: these are enterprise compliance questions. Nothing in this app —
 * not the seed pipeline, not the API, not the UI — may reword, shorten or
 * "improve" them. `Answer.text` and `TeamQuestion.text` are the workbook cell
 * VERBATIM, and that is what is sealed, audited and shown to reviewers.
 *
 * What this file does is strictly cosmetic and strictly reversible: it strips
 * decoration the SPREADSHEET carried in (a bullet glyph left over from a list
 * cell, a non-breaking space, a hard line break mid-sentence) so the sentence
 * renders as a sentence. The words, their order, and their punctuation are
 * never touched, and `full()` always returns the original for tooltips, the
 * ledger and anything a reviewer reads.
 *
 * An earlier version of the ingest script did this cleaning at WRITE time and
 * silently altered 79 stored questions. That is the mistake this module
 * exists to make impossible: cleaning happens here, at render, or nowhere.
 */

/** Bullet glyphs and list numbering a spreadsheet cell drags along. */
const BULLET = /^\s*(?:[o•▪·*–—-]\s+|\d+[.)]\s*(?=\S))/;

/** Boilerplate every artifact question repeats; the composer says it once. */
const ARTIFACT_PREFIX = "Please attach or describe the required artifact(s): ";

/** The trigger condition the workbook appends to some questions — e.g.
 * `… collected, used, disclosed? = YES`. It states when the question FIRES,
 * which is routing metadata, not part of what the submitter is being asked.
 *
 * The separator is any of `=`, `-`, `–`, `—`: the workbook uses all four, and
 * matching only `=` left `D.9 … maintained? – YES` (en dash, U+2013) on
 * screen next to an answer of "No", which reads as a flat contradiction.
 * Kept deliberately identical to `_TRIGGER` in
 * backend/src/govhub/engine/seed/question_type_rule.py — the two must agree on what counts
 * as a trigger or the renderer shows metadata the classifier already stripped. */
const TRIGGER_SUFFIX = /\s*[=–—-]\s*(?:YES|NO|Any\b.*)$/i;

/** A leading section code: `§ GI.13 `, `§ NEW: `, `§ PI.1 `. */
const SECTION_CODE = /^§\s*([A-Z]+\.?\d*|NEW):?\s*/;

/** Whitespace only: non-breaking spaces and hard line breaks become spaces. */
function flatten(text: string): string {
  return text.replace(/[\r\n ]+/g, " ").replace(/\s{2,}/g, " ").trim();
}

/** The section code, if the question carries one — worth showing as a badge
 * rather than as four characters of noise at the head of a sentence. */
export function sectionCode(text: string): string | null {
  const m = SECTION_CODE.exec(flatten(text));
  return m ? m[1] : null;
}

/**
 * The question as a sentence: whitespace flattened, spreadsheet bullet
 * dropped, section code and trigger suffix lifted out. No word is changed,
 * added, reordered or removed.
 */
export function display(text: string): string {
  let out = flatten(text);
  out = out.startsWith(ARTIFACT_PREFIX) ? out.slice(ARTIFACT_PREFIX.length) : out;
  out = out.replace(SECTION_CODE, "");
  let prev = "";
  while (prev !== out) {
    prev = out;
    out = out.replace(BULLET, "").trim();
  }
  return out.replace(TRIGGER_SUFFIX, "").trim() || flatten(text);
}

/** The stored text, untouched. What tooltips, the ledger and the sealed
 * record show — the version of record. */
export function full(text: string): string {
  return text;
}

/** `display()`, cut to fit a narrow rail. The full text stays on hover. */
export function truncated(text: string, at = 78): string {
  const body = display(text);
  return body.length <= at ? body : `${body.slice(0, at).trimEnd()}…`;
}
