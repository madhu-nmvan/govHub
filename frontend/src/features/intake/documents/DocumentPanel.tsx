import { useRef, useState } from "react";
import type { ApiDocument } from "@/shared/api/types";
import { cn } from "@/shared/lib/format";
import { IconFile, IconUpload } from "@/shared/ui/icons";

const ACCEPTED_EXTENSIONS = [".docx", ".pptx", ".pdf"];
// The required first upload used to be one .pptx and nothing else, which meant
// a submitter whose solution was written up in Word had no way in, and one
// with a deck PLUS a data inventory had to abandon the second file. The
// backend has always read all three formats (app/ai/text_extraction.py) and
// has always taken a list, so the restriction bought nothing.
const SOLUTION_OVERVIEW_EXTENSIONS = ACCEPTED_EXTENSIONS;
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

interface DocumentPanelProps {
  documents: ApiDocument[];
  busy?: boolean;
  disabled?: boolean;
  /** Compact = sidebar variant; otherwise the full drop zone. */
  compact?: boolean;
  /** The first upload is the required Solution Overview, not a generic
   * supporting attachment. Keeping the distinction in this component makes
   * it impossible for the two upload surfaces to drift apart in wording. */
  solutionOverview?: boolean;
  onFiles: (files: File[]) => void;
}

const DOC_COLOR: Record<string, string> = {
  docx: "#2C6ACB",
  pptx: "#BE4239",
  pdf: "#B0731A",
};

/** Upload surface plus the list of what has been read so far. */
export function DocumentPanel({
  documents,
  busy,
  disabled,
  compact,
  solutionOverview,
  onFiles,
}: DocumentPanelProps) {
  const [over, setOver] = useState(false);
  const [validationMessage, setValidationMessage] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const acceptedExtensions = solutionOverview ? SOLUTION_OVERVIEW_EXTENSIONS : ACCEPTED_EXTENSIONS;
  const blocked = Boolean(disabled || busy);

  function acceptFiles(files: File[]) {
    const unsupported = files.find(
      (file) => !acceptedExtensions.some((extension) => file.name.toLowerCase().endsWith(extension)),
    );
    if (unsupported) {
      setValidationMessage(
        `${unsupported.name} is not supported. Choose a DOCX, PPTX, or PDF.`,
      );
      return;
    }

    const oversized = files.find((file) => file.size > MAX_UPLOAD_BYTES);
    if (oversized) {
      setValidationMessage(`${oversized.name} is larger than the 10 MB upload limit.`);
      return;
    }

    setValidationMessage(null);
    onFiles(files);
  }

  const dropHandlers = {
    onClick: () => !blocked && inputRef.current?.click(),
    onKeyDown: (e: React.KeyboardEvent) => {
      if (!blocked && (e.key === "Enter" || e.key === " ")) {
        e.preventDefault();
        inputRef.current?.click();
      }
    },
    onDragOver: (e: React.DragEvent) => {
      e.preventDefault();
      if (!blocked) setOver(true);
    },
    onDragLeave: () => setOver(false),
    onDrop: (e: React.DragEvent) => {
      e.preventDefault();
      setOver(false);
      if (!blocked && e.dataTransfer.files.length) acceptFiles(Array.from(e.dataTransfer.files));
    },
  };

  return (
    <div className={cn("docs", compact && "compact")}>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={acceptedExtensions.join(",")}
        style={{ display: "none" }}
        disabled={blocked}
        onChange={(e) => {
          if (e.target.files?.length) acceptFiles(Array.from(e.target.files));
          e.target.value = "";
        }}
      />

      <div
        className={cn("drop", compact && "mini", over && "over", blocked && "off")}
        role="button"
        tabIndex={blocked ? -1 : 0}
        aria-disabled={blocked}
        aria-busy={Boolean(busy)}
        aria-label={busy ? "Reading uploaded documents" : (solutionOverview ? "Upload the documents describing your request" : "Add optional supporting documents")}
        {...dropHandlers}
      >
        {compact ? (
          <>
            <IconUpload size={13} />
            <span>{busy ? "Reading…" : "Add a document"}</span>
          </>
        ) : (
          <>
            <div className="drop-ic">
              <IconUpload />
            </div>
            <div className="drop-t">
              {busy
                ? "Reading your documents…"
                : "Drop files, or click to browse"}
            </div>
            <div className="drop-s">
              {solutionOverview
                ? `Required · one or more documents (${ACCEPTED_EXTENSIONS.join(", ")})`
                : `Optional supporting evidence (${ACCEPTED_EXTENSIONS.join(", ")})`}
            </div>
          </>
        )}
      </div>

      {validationMessage && <p className="document-upload-error" role="alert">{validationMessage}</p>}

      {documents.length > 0 && (
        <div className="doclist">
          {documents.map((d) => (
            <div className="file" key={d.documentId}>
              <div className="fi" style={{ background: DOC_COLOR[d.docType] ?? "#6B6B6B" }}>
                {d.docType.toUpperCase()}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="fname">{d.filename}</div>
                <div className="fmeta">
                  {d.extractionStatus === "complete"
                    ? "read"
                    : d.extractionStatus === "failed"
                      ? "could not be read"
                      : "reading…"}
                </div>
              </div>
              <IconFile size={12} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
