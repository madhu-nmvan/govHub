import type { IngestProgress as Progress } from "@/shared/api/types";

interface IngestProgressProps {
  progress: Progress | null | undefined;
  fallbackNames: string[];
}

/** Deliberately quiet: extraction detail belongs to the backend, not the chat. */
export function IngestProgress(_: IngestProgressProps) {
  return <div className="ingest ingest-simple" role="status">Extracting information…</div>;
}
