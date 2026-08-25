import { IconFile } from "@/shared/ui/icons";

type DocumentCitation = {
  filename: string;
  excerpt: string | null;
};

/** The backend stores extraction provenance as one audit-safe string:
 * `document:<filename> — “<supporting excerpt>”`. Keep that storage contract,
 * but turn it into an actual citation when it reaches a person. */
function parseDocumentCitation(provenance: string): DocumentCitation | null {
  const value = provenance.trim();
  if (!value.startsWith("document:")) return null;

  const body = value.slice("document:".length).trim();
  const separator = body.indexOf(" — ");
  if (separator < 0) return { filename: body || "Uploaded supporting document", excerpt: null };

  const filename = body.slice(0, separator).trim() || "Uploaded supporting document";
  const rawExcerpt = body.slice(separator + 3).trim();
  const excerpt = rawExcerpt.replace(/^[“"]/, "").replace(/[”"]$/, "").trim();
  return { filename, excerpt: excerpt || null };
}

export function AnswerCitation({
  provenance,
  showSource = true,
}: {
  provenance: string;
  /** Off inside the submitter form views, where "Your documents" already
   *  names every upload once. On everywhere else. */
  showSource?: boolean;
}) {
  const citation = parseDocumentCitation(provenance);

  if (!citation) {
    return <p className="answer-source-note"><strong>Why this answer:</strong> {provenance}</p>;
  }

  // The filename is a property of the REQUEST, not of each answer: it is
  // listed once in "Your documents" beside the team picker. Repeating it on
  // every autofilled answer buried the one thing that IS per-answer — the
  // quote the value was read from. `showSource` puts it back for the surfaces
  // that render a citation on its own, away from that panel.
  return (
    <aside className="answer-citation" aria-label={`Citation from ${citation.filename}`}>
      {showSource && (
        <div className="answer-citation-source">
          <span><IconFile size={13} /></span>
          <div><small>Source document</small><strong>{citation.filename}</strong></div>
        </div>
      )}
      {citation.excerpt && (
        <div className="answer-citation-evidence">
          <small>Evidence used for this answer</small>
          <blockquote>{citation.excerpt}</blockquote>
        </div>
      )}
    </aside>
  );
}
