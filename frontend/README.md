# Submitter Flow — Frontend (local-only)

The React frontend for the Agentic Governance Hub's **Submitter flow**. Its
job is not to render a form: it is to make an intelligent intake agent
*legible* — which governance teams are already decided, which questions the
agent chose not to ask and why, and the proof that stopping early cannot miss
a team.

**LOCAL ONLY.** No AWS. The browser talks only to the same-origin role backend,
which authenticates the user and relays allowed calls to the local FastAPI UX
engine. Actor identities and provider credentials remain server-side.

## Quickstart

```bash
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173
```

The backend must be running separately (see `../backend/README.md`):

```bash
cd ../backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

The API path is deliberately fixed to the same-origin authenticated relay;
do not place API origins or credentials in `VITE_*` variables because they are
compiled into the browser bundle. To type-check and build:

```bash
npm run build     # tsc -b && vite build → dist/
npm run preview
```

## The one idea: the graph state IS the API response

Every state-changing endpoint returns the whole `AgentState`, and
`GET /sessions/{id}` carries it as `state`. So the client keeps exactly one
cache entry per session — `["session", sessionId]` — and every mutation folds
the returned state straight into it. No invalidation, no refetch, no polling,
no second source of truth: the UI can never be a step behind the graph.

```
AgentState = { phase, currentQuestion, answers, routing, skipped,
               progress, teamQuestions, ticketId }
```

The only client-owned state is a `localStorage` index of submissions this
browser has started (see Known contract gaps) plus genuinely local UI state —
what is typed in a box, which team card is expanded.

## Screens

| Screen | Route | Files |
|---|---|---|
| Dashboard / My Requests | `/` | `src/screens/dashboard/Dashboard.tsx` |
| New submission (documents / from scratch) | `/submissions/new` | `src/screens/newSubmission/NewSubmission.tsx` |
| Workspace — all four phases | `/sessions/:id` | `src/screens/workspace/Workspace.tsx` |
| Submission status | `/submissions/:id` | `src/screens/status/SubmissionStatus.tsx` |

### Removable reviewer presentation

The demo-derived reviewer shell is isolated in `src/reviewer/workspace/` and
selected by `src/reviewer/ReviewerRoute.tsx`. The original `ReviewerQueue.tsx`
and `ReviewRequest.tsx` remain intact. To compare or restore the classic
presentation without deleting code, start or build with:

```bash
VITE_REVIEWER_UI=classic npm run dev
```

Both presentations use the same reviewer hooks and backend contracts; the
switch changes layout and interaction only.

The new presentation deliberately separates reviewer navigation into three
levels: `/home` owns portfolio intelligence, `/review/queue` is the searchable
and sortable all-requests index, and `/review/:id` is the focused request
workspace. The workspace does not mount the portfolio dashboard or a second
queue beside the request.

`Workspace.tsx` owns the session query and every mutation, and switches the
centre panel on `state.phase` (`INTAKE` → `TEAM_QUESTIONS` → `SEAL` →
`DISPATCHED`). The right-hand **live routing board** is rendered in every
phase, because it is the story.

## What each surface is arguing

- **`components/routing/RoutingBoard.tsx`** — Triggered / Still deciding /
  Ruled out, with a "17 of 23 teams decided" headline and a completeness strip
  that flips to a confident green *"Routing complete — no further answer can
  change this set"* when `routing.complete` is true. Teams physically move
  between groups via FLIP (`lib/flip.ts`), because a team sliding across reads
  as a decision being made while a team teleporting reads as a re-render. Each
  triggered team expands to its verbatim rule source text and matched rule ids.
- **`components/interview/QuestionCard.tsx`** — one question, its published
  `rationale` ("why I'm asking"), and the teams that specific answer decides,
  derived client-side from `routing.undecided[].pendingFields`.
- **`components/interview/FreeTextDock.tsx`** — always available, never scoped
  to the question on screen. When a single message comes back with several
  `captured` answers, the UI says so explicitly ("One message, 3 answers").
- **`components/interview/SkippedPanel.tsx`** — what the agent chose *not* to
  ask, split by reason (`not_applicable_to_request_type` /
  `cannot_change_routing`). Quiet, but never hidden: a shorter interview is
  only trustworthy if the dropped questions are inspectable.
- **`components/interview/AnswerLedger.tsx`** — everything on record with its
  provenance. Machine-derived answers (`doc_extracted` / `ai_inferred`) are
  rendered as *proposals* with their evidence and relevance score, and a human
  must accept, edit or reject each one. Reject writes `null`, which the
  routing engine reads as "still unanswered" — so no team is ever routed off
  an unconfirmed guess.

## Stack

React 18 + TypeScript + Vite, `react-router-dom` v6, plain `fetch` behind a
small typed client (`src/api/client.ts`), `@tanstack/react-query` v5 for
server state. No UI or CSS library: `src/styles/theme.css` holds the design
tokens and every component class, and every class in it is used by a
component in `src/`.

`src/api/types.ts` is hand-authored to mirror the contract field-for-field.
The surface is nine endpoints — a codegen step would add build complexity for
little benefit, and hand-authoring keeps every field traceable in one file.

## Branding

Elevance Health's, and taken from the source rather than eyeballed.

| Asset | Where it came from |
|---|---|
| Palette (`--eh-navy` `#1a3673`, `--eh-blue` `#1e58aa`, `--eh-cyan` `#44b8f3`, the sky/ice/mist tints, the gray ramp) | the `--color-rgb-*` design tokens elevancehealth.com ships |
| `public/elevance-health-logo.svg` | the corporate lockup, byte-identical to `/content/dam/.../logos/Apex-Header.svg` |
| `src/components/brand.tsx` | the chevron and supergraphic geometry, lifted from that same lockup — not redrawn |
| `public/fonts/*.woff2` | ElevanceSans (400/500/600) + Lato (400/400i/700), the pairing the corporate site uses |

`--brand` is the product accent and resolves to the brand navy. It replaced a
`--vio` violet that had nothing to do with Elevance; **there is no purple left
in the app**, and re-introducing one would put the product visibly outside the
brand. Semantic colours (`--grn` / `--amb` / `--red`, driving risk tier and
relevance) deliberately did **not** move to Elevance's alert tokens: `#3bb273`
and `#f2bc35` sit near 2.5:1 on white, which is fine on a marketing banner and
illegible on the 10px badge text these actually drive.

Typography splits the way the brand splits it — ElevanceSans on titles
(`h1`–`h4`, `.ti`, `.qtext`, `.wr-name`, `.bt`), Lato on everything else.
ElevanceSans is a display face and loses its counters at the 9.5–11px this UI
runs at, so Lato carrying the dense text is a legibility decision as much as a
brand one.

Fonts and logo are self-hosted (no CDN): the app renders identically offline,
and ElevanceSans has no public CDN. They are licensed corporate assets — fine
for an internal Elevance tool, worth a check with Brand before this UI is
shown outside the company.

## AI provider selection

The panel at the gear icon (bottom left of the workspace) shows the two
credential-driven providers — **Azure OpenAI** and **Google Gemini** — plus
"Test connection" and "Publish". Backend supports a third card, the built-in
**stub** (deterministic, zero-network), which the panel filters out because
this surface is for picking which real model backs the app, not for turning
the model off.

A fourth provider — **EHAP**, Elevance Health's sanctioned Amazon Bedrock
gateway — is the production path and is deliberately **absent** from the
panel: EHAP credentials are org-issued rather than user-pasted, so it is
selected environment-side only (`AI_PROVIDER=ehap` in `backend/.env`; see
[`../docs/adr/0001-ehap-is-an-environment-only-provider.md`](../docs/adr/0001-ehap-is-an-environment-only-provider.md)).
When EHAP is live, opening this panel shows the Azure and Gemini cards with
none highlighted — expected, not a bug. The response TypeScript type
`Provider` in `src/features/settings/api.ts` names all four so the
`data.provider` field is not silently mistyped as `any`.

For **off-network development** — the panel and the app must run without
reaching the Elevance network — set `EHAP_MOCK_MODE=1` in `backend/.env`
alongside `AI_PROVIDER=ehap`. See [`../backend/README.md`](../backend/README.md)
for details; the frontend requires no change.

## Known contract gaps — and how the frontend handles them

- **No `GET /submissions` (list).** Only per-id reads exist, so "My Requests"
  is reconstructed from a local registry (`src/lib/registry.ts`,
  `localStorage`) of every `{sessionId, submissionId}` this browser created,
  hydrated live via `GET /submissions/{id}/status`. A different browser won't
  see submissions started elsewhere — no endpoint could tell it to.
- **No accept/reject endpoint for pre-fills.** `POST /answer` is the only
  write, so accepting re-sends the extracted value (the server records it as a
  human answer), editing sends the corrected one, and rejecting sends `null`.
- **`POST /seal` is not idempotent** (a second call 409s). The workspace
  treats a 409 as "already sealed" and moves straight to dispatch, so a page
  reload between sealing and dispatching never dead-ends.
- **No `GET .../documents`.** The uploaded-file list is accumulated from
  upload responses in this visit; a reload loses the file chips but not the
  pre-filled answers, which live in `state.answers`.

## Verification performed

- `npx tsc --noEmit -p tsconfig.app.json` and `npx vite build` — both clean.
- Full flow driven in a live browser, end to end: new submission → intake
  interview (select, boolean and multiselect affordances, plus a free-text
  turn that captured two answers at once) → accepting AI-derived pre-fills →
  routing reaching provable completeness at 23/23 → team questions → seal →
  dispatch (ticket issued, all 19 SLA clocks started at the same instant) →
  dispatched summary. Verified against the real `routing_engine` and the real
  seed data, and matching its known behaviour (23 undecided at start; 15
  triggered / 2 ruled out / 6 pending immediately after `request_type =
  Expansion of Data Use`; `SVR.AI_NEW` and `SVR.PRIOR_PIA` skipped as
  `not_applicable_to_request_type`).

## Project layout

```
frontend/
  src/
    api/
      types.ts        the contract, hand-authored — AgentState and friends
      client.ts       fetch wrapper, one function per endpoint
      queries.ts      React Query hooks; screens never import client.ts
    lib/
      flip.ts         FLIP animation for teams moving between routing groups
      format.ts       provenance badges, risk/engagement tags, SLA + time
      registry.ts     local "My Requests" index (see Known contract gaps)
    components/
      routing/        RoutingBoard — the live routing panel
      interview/      QuestionCard, AnswerControls, FreeTextDock,
                      AnswerLedger, SkippedPanel
      documents/      DocumentPanel (full drop zone + sidebar variant)
      layout/         AppShell, Sidebar (dashboard + workspace), StatRail
      ui/             ErrorBanner, LoadingBlock, EmptyState
      icons.tsx
    screens/
      workspace/      Workspace + one panel per phase
      dashboard/ newSubmission/ status/
    styles/theme.css  design tokens + every component class
```
