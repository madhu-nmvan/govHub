/** Presentation aliases for the shared demo credentials.
 *
 * Authentication and authorization remain backend-owned. This module only
 * keeps placeholder names such as "Demo Rev" out of the customer-facing UI,
 * and can be deleted once the seeded directory carries production-like names.
 *
 * Submitter, Task Force Lead, and every governance-team Reviewer now log in
 * as themselves (username IS the person's real name, e.g. "Carol Haupt",
 * "Elena Vasquez") -- those roles no longer need an alias here at all, the
 * raw name already reads correctly. Only the roles NOT covered by that
 * change (the generic demo reviewer/decision-owner/admin accounts) still
 * need one.
 */
const USERNAME_PERSONA: Record<string, string> = {
  demorev: "Devon Pike",
  demodec: "Marcus Bell",
  demoadmin: "Maya Thompson",
};

const PLACEHOLDER_PERSONA: Record<string, string> = {
  "demo rev": USERNAME_PERSONA.demorev,
  "demo reviewer": USERNAME_PERSONA.demorev,
  "demo dec": USERNAME_PERSONA.demodec,
  "demo decision owner": USERNAME_PERSONA.demodec,
  "demo admin": USERNAME_PERSONA.demoadmin,
};

export function demoPersonaName(name: string | null | undefined, username?: string | null): string {
  const byUsername = username ? USERNAME_PERSONA[username.trim().toLowerCase()] : undefined;
  if (byUsername) return byUsername;
  const clean = name?.trim() ?? "";
  return PLACEHOLDER_PERSONA[clean.toLowerCase()] ?? clean;
}

export function personaInitials(name: string): string {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase() || "GH";
}
