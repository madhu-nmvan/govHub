import { IconAlert } from "@/shared/ui/icons";
import { plural } from "@/shared/lib/format";
import { useDocumentWarnings, useDuplicateCheck } from "@/features/intake/reuse/hooks";

/**
 * SUB-13 — you may already have raised this.
 *
 * Warns and gets out of the way. A legitimately similar second request — a
 * renewal for another product line, the same change in a different LOB — is
 * common, and a check that BLOCKED would strand it with no route past. So
 * there is no dismiss button and no acknowledgement to click: it states what
 * it found, links to it, and the seal button beside it stays live.
 */
export function DuplicateWarning({ submissionId }: { submissionId: string }) {
  const { data } = useDuplicateCheck(submissionId);
  if (!data?.matches.length) return null;
  const top = data.matches[0];

  return (
    <div className="ru-warn">
      <IconAlert size={13} />
      <div>
        <b>
          This looks like {data.totalMatches > 1 ? `${data.totalMatches} requests` : "a request"} you
          already raised
        </b>
        <span>
          <a href={`/submissions/${top.submissionId}`}>{top.ticketId ?? top.label}</a> matches on{" "}
          {top.matchedOn.length} of your answers
          {top.differsOn.length > 0 && (
            <>
              {" "}
              and differs on {top.differsOn.length} — {top.differsOn[0].text}
            </>
          )}
          .
        </span>
        {/* Naming the fields is what makes this checkable. A bare percentage
            is not something anyone can act on. */}
        <ul>
          {top.matchedOn.slice(0, 3).map((m) => (
            <li key={m.questionId}>{m.text}</li>
          ))}
        </ul>
        <span className="ru-warn-note">
          If this is genuinely a separate request, carry on — nothing here blocks you.
        </span>
      </div>
    </div>
  );
}

/**
 * SUB-03 — a document that answered nothing.
 *
 * Extraction finished and got nothing out of the file. That is either the
 * wrong attachment or a scan with no text layer, and both are worth a sentence
 * BEFORE the submitter answers forty questions by hand believing the upload
 * did some of the work.
 */
export function DocumentWarnings({ submissionId }: { submissionId: string }) {
  const { data } = useDocumentWarnings(submissionId);
  if (!data?.warnings.length) return null;

  return (
    <div className="ru-warn">
      <IconAlert size={13} />
      <div>
        <b>
          {data.warnings.length} {plural(data.warnings.length, "file")} answered nothing
        </b>
        {data.warnings.map((w) => (
          <span key={w.documentId}>{w.message}</span>
        ))}
      </div>
    </div>
  );
}
