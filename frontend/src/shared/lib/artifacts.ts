/**
 * Every team question in the seed is literally
 *
 *   "Please attach or describe the required artifact(s): {list}"
 *
 * so the only information in the string is the list, and the label is buried
 * in a 48-character prefix repeated 12 times down the page. This file pulls
 * the two apart. The verbatim text is never lost — it stays as the row's
 * `title` and is shown in full in the drawer.
 */

const PREFIX = /^\s*please\s+attach\s+or\s+describe\s+the\s+required\s+artifact\(s\)\s*:\s*/i;

/** Values that mean "this team asks for nothing" once the prefix is gone. */
const DEGENERATE = new Set(["no", "none", "n/a", "na", "not applicable", "-", "—"]);

export interface ArtifactSpec {
  /** Row title. Always "Required artifacts" for the artifact questions. */
  title: string;
  /** The parsed list, if the remainder is a numbered list. */
  items: string[] | null;
  /** The remainder as a single line, when it is prose rather than a list. */
  line: string | null;
  /** The team asks for nothing — the row collapses to a single Confirm. */
  degenerate: boolean;
}

export function parseArtifactQuestion(text: string): ArtifactSpec {
  if (!PREFIX.test(text)) {
    return { title: text.trim(), items: null, line: null, degenerate: false };
  }
  const remainder = text.replace(PREFIX, "").trim();

  if (DEGENERATE.has(remainder.toLowerCase())) {
    return { title: "Required artifacts", items: null, line: null, degenerate: true };
  }

  // "1.) Data samples … 2.) User access reviews …" — the OAGC case.
  if (/\d+\.\)/.test(remainder)) {
    const items = remainder
      .split(/\s*\d+\.\)\s*/)
      .map((s) => s.trim().replace(/[.,;]$/, ""))
      .filter(Boolean);
    if (items.length > 1) return { title: "Required artifacts", items, line: null, degenerate: false };
  }

  return { title: "Required artifacts", items: null, line: remainder, degenerate: false };
}

/** One-line summary of what the row is asking for, for the sub-label. */
export function artifactSummary(spec: ArtifactSpec): string | null {
  if (spec.degenerate) return null;
  if (spec.items) return spec.items.join(" · ");
  return spec.line;
}

/** "3 artifacts on record" / "1 artifact on record" for the seal table. */
export function artifactCountLabel(n: number): string {
  return `${n} ${n === 1 ? "artifact" : "artifacts"} on record`;
}
