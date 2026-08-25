import { ReviewRequest } from "@/features/review/ReviewRequest";
import { ReviewerWorkspace } from "@/features/review/workspace/ReviewerWorkspace";

/**
 * One reversible switch for the demo-derived reviewer presentation.
 *
 * The classic components stay compiled and untouched. Set
 * `VITE_REVIEWER_UI=classic` to restore them without deleting or rebuilding
 * any workflow logic.
 */
const useClassicReviewer = import.meta.env.VITE_REVIEWER_UI === "classic";

export function ReviewerRoute() {
  if (useClassicReviewer) {
    return <ReviewRequest />;
  }
  return <ReviewerWorkspace />;
}
