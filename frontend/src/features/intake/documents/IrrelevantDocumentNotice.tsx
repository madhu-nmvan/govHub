import { useRef } from "react";
import type { ApiDocument } from "@/shared/api/types";
import { IconAlert } from "@/shared/ui/icons";

const ACCEPTED_EXTENSIONS = [".docx", ".pptx", ".pdf"];

/**
 * "This does not look like it belongs here — are you sure?"
 *
 * Shown when the backend's advisory relevance check (app/ai/doc_relevance.py)
 * says an upload is about something else entirely. Three rules govern it:
 *
 * 1. It ASKS, it does not refuse. The submitter can keep the document with one
 *    click. A governance intake tool that rejected a file because a model
 *    disliked it would be worse than one that occasionally asks a needless
 *    question — and the model is wrong sometimes.
 * 2. It says WHY, in the model's own words about their file, so the question
 *    is answerable rather than mysterious.
 * 3. It appears only on a real verdict. `relevance == null` means the check
 *    could not run, and silence is the honest response to that — absence of a
 *    verdict is not a verdict.
 *
 * Dismissal is per-document and lives with the caller, so confirming one file
 * never silences the warning for the next.
 */
export function IrrelevantDocumentNotice({
  documents,
  busy,
  onKeep,
  onReplace,
}: {
  documents: ApiDocument[];
  /** A replacement is uploading; both actions are held shut until it lands. */
  busy?: boolean;
  /** Acknowledge and carry on with these documents as uploaded. */
  onKeep: () => void;
  /** Upload these files INSTEAD: the caller uploads first, then discards the
   *  flagged ones, so a failed upload never leaves the request with nothing. */
  onReplace?: (files: File[]) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  if (documents.length === 0) return null;
  const one = documents.length === 1;

  return (
    <section className="document-relevance-warning" role="alert" aria-label="Check this document">
      <span className="document-relevance-icon" aria-hidden="true"><IconAlert size={15} /></span>
      <div className="document-relevance-body">
        <b>
          {one
            ? `${documents[0].filename} does not look like a governance document`
            : `${documents.length} uploads do not look like governance documents`}
        </b>
        <ul>
          {documents.map((document) => (
            <li key={document.documentId}>
              {!one && <strong>{document.filename}</strong>}
              <span>{document.relevance?.reason}</span>
            </li>
          ))}
        </ul>
        <p>
          You can still use {one ? "it" : "them"} — this is a check, not a rule. If this was the
          wrong file, add the right one and this request will read that instead.
        </p>
        <div className="document-relevance-actions">
          <button type="button" className="document-relevance-keep" disabled={busy} onClick={onKeep}>
            Use {one ? "it" : "them"} anyway
          </button>
          {onReplace && (
            <>
              <button
                type="button"
                className="document-relevance-replace"
                disabled={busy}
                onClick={() => inputRef.current?.click()}
              >
                {busy ? "Uploading…" : "Upload other document"}
              </button>
              <input
                ref={inputRef}
                type="file"
                accept={ACCEPTED_EXTENSIONS.join(",")}
                multiple
                hidden
                onChange={(event) => {
                  const files = Array.from(event.target.files ?? []);
                  // Cleared before the handler runs so picking the same file
                  // twice in a row still fires a change event.
                  event.target.value = "";
                  if (files.length) onReplace(files);
                }}
              />
            </>
          )}
        </div>
      </div>
    </section>
  );
}
