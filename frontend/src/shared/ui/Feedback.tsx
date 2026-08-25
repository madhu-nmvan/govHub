import type { ReactNode } from "react";
import { IconAlert } from "@/shared/ui/icons";

export function ErrorBanner({ message, title }: { message: string; title?: string }) {
  return (
    <div className="errbar" role="alert">
      <IconAlert size={13} />
      <div>
        {title && <b>{title}</b>}
        {message}
      </div>
    </div>
  );
}

/** Authored loading state: a label change, never a spinner. */
export function LoadingBlock({ label = "Loading" }: { label?: string }) {
  return (
    <div className="loadrow" role="status">
      <span className="ph-bar" style={{ width: 120 }} aria-hidden="true" />
      {label}
    </div>
  );
}

/** Quiet centred placeholder for a list that has nothing in it yet. */
export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty2">{children}</div>;
}
