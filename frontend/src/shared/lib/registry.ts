import { useEffect, useState } from "react";
import { draftRequestTitle } from "@/shared/lib/uiLanguage";

/**
 * "My requests" registry — a client-side index of every request this
 * browser has started.
 *
 * KNOWN CONTRACT GAP: the contract has no `GET /submissions` (list)
 * operation — only per-id reads. There is therefore no server-side way to ask
 * "what are all of my submissions", so this is the ONE piece of state the
 * client owns: {sessionId, submissionId, label, createdAt} recorded the moment
 * a session is created (see api/queries.ts `useNewSession`), with each entry's
 * live status hydrated from `GET /submissions/{id}/status` on the Dashboard.
 *
 * Everything else the UI renders comes from `AgentState` and is never cached
 * locally. This file is called out explicitly rather than silently invented —
 * see frontend/README.md "Known contract gaps".
 */

const STORAGE_KEY = "agh.submitter.registry.v1";

export interface RegistryEntry {
  sessionId: string;
  submissionId: string;
  /** User-facing nickname captured at creation time (not part of the API contract). */
  label: string;
  createdAt: string;
  lastOpenedAt: string;
  /**
   * Set once dispatch succeeds, so a draft card can show its ticket without
   * re-opening the session. `SubmissionStatus` does not carry a ticket id.
   */
  ticketId?: string;
}

function readAll(): RegistryEntry[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return (parsed as RegistryEntry[]).map((entry) => {
      const label = entry.label?.trim();
      const legacyFallback = !label || /^(?:untitled(?: ai)? submission|governance request|ai submission|ai request)$/i.test(label);
      return legacyFallback ? { ...entry, label: draftRequestTitle(entry.createdAt) } : entry;
    });
  } catch {
    return [];
  }
}

function writeAll(entries: RegistryEntry[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
  // Let other components (e.g. the Dashboard, if mounted elsewhere) know.
  window.dispatchEvent(new CustomEvent("agh:registry-changed"));
}

export function listRegistryEntries(): RegistryEntry[] {
  return readAll().sort((a, b) => b.lastOpenedAt.localeCompare(a.lastOpenedAt));
}

export function getRegistryEntry(submissionId: string): RegistryEntry | undefined {
  return readAll().find((e) => e.submissionId === submissionId);
}

export function upsertRegistryEntry(entry: {
  sessionId: string;
  submissionId: string;
  label?: string;
}): RegistryEntry {
  const all = readAll();
  const now = new Date().toISOString();
  const existing = all.find((e) => e.submissionId === entry.submissionId);
  let next: RegistryEntry;
  if (existing) {
    next = {
      ...existing,
      sessionId: entry.sessionId,
      label: entry.label ?? existing.label,
      lastOpenedAt: now,
    };
    writeAll(all.map((e) => (e.submissionId === entry.submissionId ? next : e)));
  } else {
    next = {
      sessionId: entry.sessionId,
      submissionId: entry.submissionId,
      label: entry.label || draftRequestTitle(now),
      createdAt: now,
      lastOpenedAt: now,
    };
    writeAll([...all, next]);
  }
  return next;
}

export function touchRegistryEntry(submissionId: string): void {
  const all = readAll();
  const now = new Date().toISOString();
  writeAll(all.map((e) => (e.submissionId === submissionId ? { ...e, lastOpenedAt: now } : e)));
}

export function setRegistryTicket(submissionId: string, ticketId: string): void {
  const all = readAll();
  writeAll(all.map((e) => (e.submissionId === submissionId ? { ...e, ticketId } : e)));
}

export function removeRegistryEntry(submissionId: string): void {
  writeAll(readAll().filter((e) => e.submissionId !== submissionId));
}


/**
 * Forget every submission this browser knows about.
 *
 * The registry is browser-local — it is how "My Requests" exists without a
 * login — so clearing the server alone leaves a dashboard full of rows whose
 * submissions are gone, each one a 404 waiting to be clicked. A reset has to
 * clear both sides or it has not reset anything.
 */
export function clearRegistry(): void {
  localStorage.removeItem(STORAGE_KEY);
}


/**
 * The registry, kept live.
 *
 * `useMemo(listRegistryEntries, [])` reads localStorage exactly once and then
 * never again, so a row pruned anywhere else in the tree stays on screen until
 * a full reload. `writeAll` already broadcasts `agh:registry-changed` for
 * precisely this reason — this subscribes to it, so any add or prune is
 * reflected everywhere the list is rendered.
 *
 * Kept here rather than in a component so there is one definition of "what is
 * in this browser's request list", the same way there is one `listRegistryEntries`.
 */
export function useRegistryEntries(): RegistryEntry[] {
  const [entries, setEntries] = useState<RegistryEntry[]>(listRegistryEntries);

  useEffect(() => {
    const sync = () => setEntries(listRegistryEntries());
    window.addEventListener("agh:registry-changed", sync);
    // Another tab clearing its own list should not leave this one stale either.
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("agh:registry-changed", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  return entries;
}
