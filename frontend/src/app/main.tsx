import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { hydrateQuestionBank } from "@/shared/lib/questionBankLive";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "@/app/App";
import "@/styles/theme.css";
import "@/features/review/reviewer.css";
import "@/features/review/workspace/reviewer-workspace.css";
import "@/features/intake/reuse/reuse.css";
import "@/styles/uxified.css";
import "@/styles/intake-form-view.css";
import "@/styles/compliance-ui.css";
import "@/styles/compact-dashboard-list.css";
import "@/styles/request-status.css";
import "@/styles/elevance-app.css";

// The document carries the same marker in index.html so the first paint and
// the hydrated application always use one deterministic Elevance system.
document.documentElement.dataset.designSystem = "elevance";

// Pull the published question bank over the wire and fold it into the bundled
// one. Fire-and-forget on purpose: the generated bank is already a usable
// answer, so a slow or failed fetch must not delay first paint or block the
// app on a catalogue it can render without. See lib/questionBankLive.ts.
void hydrateQuestionBank();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

const rootEl = document.getElementById("root");
if (!rootEl) throw new Error("Root element #root not found");

createRoot(rootEl).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
