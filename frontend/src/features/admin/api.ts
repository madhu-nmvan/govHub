import { request } from "@/shared/api/client";

/** What a reset would remove — so the dialog can name it. */
export interface DataSummary {
  submissions: number;
  dispatched: number;
  answers: number;
  documents: number;
  /** Team reviews that EXIST — one per team per dispatch, written at dispatch
   *  time. Was the count of ReviewState rows, which are created only when
   *  somebody first opens a request, so this read 0 while thirteen teams sat
   *  waiting. */
  reviews: number;
  /** Of those, how many have been picked up. */
  started: number;
  decisions: number;
  clarifications: number;
  notifications: number;
}

export const adminApi = {
  summary: () => request<DataSummary>("/admin/data-summary"),
  // The confirm phrase is required by the server — a stray fetch, a replayed
  // request or a curl from shell history cannot wipe the board without it.
  resetReviews: () =>
    request<{ scope: string; deleted: Record<string, number> }>("/admin/reset/reviews", {
      method: "POST",
      body: JSON.stringify({ confirm: "DELETE" }),
    }),
  resetSubmissions: () =>
    request<{ scope: string; deleted: Record<string, number> }>("/admin/reset/submissions", {
      method: "POST",
      body: JSON.stringify({ confirm: "DELETE" }),
    }),
};
