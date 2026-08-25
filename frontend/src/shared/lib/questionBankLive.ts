import { API_BASE_URL } from "@/shared/api/client";
import { BANK_BY_ID, INTAKE_BANK, type BankQuestion } from "@/shared/lib/questionBank.generated";

/**
 * Keeps the bundled question bank in step with what Administration published.
 *
 * `questionBank.generated.ts` is baked into the bundle at build time, so an
 * admin edit could not reach a live browser without a redeploy. This fetches
 * the published bank and folds it into the SAME array and object instances the
 * nine consumers already imported, so nothing has to be rewritten to become
 * live — a module-level `INTAKE_BANK` that everyone holds a reference to stays
 * the one source they read from.
 *
 * The generated file remains the seed, deliberately. If the API is unreachable
 * the app renders the version it shipped with rather than an empty
 * questionnaire, which is the difference between a stale question and no
 * question at all.
 */

let currentVersion: string | null = null;

/** The version the client is actually rendering, for display and for support. */
export function questionBankVersion(): string | null {
  return currentVersion;
}

type Payload = { version: string; intake: BankQuestion[] };

function applyInPlace(intake: BankQuestion[]): void {
  // Mutate rather than reassign: every consumer imported the binding, and a
  // reassignment here would leave them all pointing at the previous array.
  INTAKE_BANK.length = 0;
  INTAKE_BANK.push(...intake);
  for (const key of Object.keys(BANK_BY_ID)) delete BANK_BY_ID[key];
  for (const q of intake) BANK_BY_ID[q.questionId] = q;
}

/**
 * Fetch the published bank and apply it. Returns whether anything moved.
 *
 * Never throws: a failed hydration must not stop the app booting, because the
 * bundled bank is already a usable answer.
 */
export async function hydrateQuestionBank(signal?: AbortSignal): Promise<boolean> {
  try {
    // Same base and credentials as every other call: the bank sits behind the
    // same session, and a request without the cookie gets a 401 rather than a
    // catalogue.
    const response = await fetch(`${API_BASE_URL}/question-bank`, {
      signal,
      credentials: "same-origin",
      headers: currentVersion ? { "If-None-Match": `"${currentVersion}"` } : {},
    });
    // 304: the version has not moved, so the bytes we hold are still correct.
    if (response.status === 304) return false;
    if (!response.ok) return false;

    const payload = (await response.json()) as Payload;
    if (!payload?.version || !Array.isArray(payload.intake) || payload.intake.length === 0) {
      // An empty or malformed bank is worse than a stale one — refuse it.
      return false;
    }
    const changed = payload.version !== currentVersion;
    if (changed) applyInPlace(payload.intake);
    currentVersion = payload.version;
    return changed;
  } catch {
    return false;
  }
}
