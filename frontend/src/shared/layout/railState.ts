import { createContext, useContext } from "react";

/**
 * Whether the left rail is showing as icons.
 *
 * A context rather than a prop because the rail reaches the shell through an
 * opaque `sidebar: ReactNode` slot — the shell renders whatever it is handed
 * and cannot pass anything into it. The alternative was for every screen to
 * thread a `collapsed` flag down to its own rail, which is four call sites
 * that must agree with a piece of state they do not own.
 *
 * Default `false` so anything rendered outside a provider — the plain
 * `Identity` sidebar on the list screens — keeps its full width and is
 * unaffected by this existing at all.
 */
export interface RailState {
  collapsed: boolean;
  toggle: () => void;
}

export const RailContext = createContext<RailState>({ collapsed: false, toggle: () => {} });

export function useRail(): RailState {
  return useContext(RailContext);
}

// Deliberately not persisted. AppShell chooses the responsive default on each
// route and keeps a manual override only for the life of that mounted shell.
