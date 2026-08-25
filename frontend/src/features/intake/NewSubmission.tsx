import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useNewSession } from "@/shared/api/queries";
import { ApiRequestError } from "@/shared/api/types";
import { AppShell } from "@/shared/layout/AppShell";
import { SubmitterRoleNavigation } from "@/shared/layout/RoleNavigationMenus";
import { ErrorBanner, LoadingBlock } from "@/shared/ui/Feedback";

/**
 * A new request now opens directly in the conversation. Document intake is a
 * required first chat step there, so a separate upload/setup page only made
 * the user complete the same transition twice.
 */
export function NewSubmission() {
  const navigate = useNavigate();
  const location = useLocation();
  const copyFrom = (location.state as { copyFrom?: string } | null)?.copyFrom;
  const [draftKey] = useState(() => crypto.randomUUID());
  const startSession = useNewSession(draftKey);

  useEffect(() => {
    if (!startSession.data) return;
    navigate(`/sessions/${startSession.data.sessionId}`, {
      replace: true,
      state: { submissionId: startSession.data.submissionId, copyFrom },
    });
  }, [copyFrom, navigate, startSession.data]);

  return (
    <AppShell showHeader={false} crumb={null} sidebar={<SubmitterRoleNavigation active="new" />}>
      <div className="cv">
        {startSession.isError ? (
          <div className="stage fade">
            <ErrorBanner
              title={startSession.error instanceof ApiRequestError ? startSession.error.error.code : undefined}
              message={startSession.error instanceof ApiRequestError
                ? startSession.error.error.message
                : "Could not start a new request."}
            />
            <button className="bg2" type="button" onClick={() => void startSession.refetch()}>
              Try again
            </button>
          </div>
        ) : (
          <LoadingBlock label="Opening your governance request…" />
        )}
      </div>
    </AppShell>
  );
}
