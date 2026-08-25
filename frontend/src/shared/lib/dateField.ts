/**
 * Making `<input type="date">` show the answer it was given.
 *
 * A native date input accepts exactly one format — `yyyy-MM-dd`. Hand it
 * anything else and it does not complain, it renders BLANK. That is how a
 * date question that had been extracted from a deck as "12/01/2026" or
 * "2026-12-01T00:00:00Z" came back to the submitter looking unanswered, and
 * how re-saving the form then wrote the empty string over a real answer.
 *
 * So two jobs here, and the second matters as much as the first:
 *
 * 1. `toDateInputValue` normalises what CAN be represented.
 * 2. `isDateInputValue` says when it cannot — a governance answer is often
 *    "Q4 2026" or "on renewal", which is a legitimate thing for a person to
 *    have written and which no date picker can hold. The caller falls back to
 *    a text input for those rather than showing an empty box, because losing
 *    the answer is worse than losing the calendar widget.
 *
 * Parsing is deliberately narrow and local — no Date.parse on free text,
 * which cheerfully turns "March" into a date in the current year and would
 * invent answers nobody gave.
 */

const ISO = /^(\d{4})-(\d{2})-(\d{2})/;
const SLASHED = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/;

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

function valid(year: number, month: number, day: number): boolean {
  if (month < 1 || month > 12 || day < 1 || day > 31) return false;
  const probe = new Date(Date.UTC(year, month - 1, day));
  return probe.getUTCMonth() === month - 1 && probe.getUTCDate() === day;
}

/**
 * `yyyy-MM-dd` for a value a date input can hold, or "" when it cannot.
 *
 * Accepts a bare ISO date, an ISO datetime (the timestamp is dropped — these
 * questions ask for a day, not an instant), and `dd/MM/yyyy`. Anything else
 * returns "" and is the caller's cue to render text instead.
 */
export function toDateInputValue(raw: string): string {
  const text = (raw ?? "").trim();
  if (!text) return "";

  const iso = ISO.exec(text);
  if (iso) {
    const [, year, month, day] = iso;
    return valid(Number(year), Number(month), Number(day)) ? `${year}-${month}-${day}` : "";
  }

  const slashed = SLASHED.exec(text);
  if (slashed) {
    // Day first. The workbook and every submitter behind it is writing UK
    // order, and guessing wrong here silently swaps 03/04 for 04/03.
    const day = Number(slashed[1]);
    const month = Number(slashed[2]);
    const year = Number(slashed[3]);
    return valid(year, month, day) ? `${year}-${pad(month)}-${pad(day)}` : "";
  }

  return "";
}

/** True when a date input can display this value without dropping it. */
export function isDateInputValue(raw: string): boolean {
  return !raw.trim() || toDateInputValue(raw) !== "";
}
