# GovHub backend integration contract

## Runtime configuration

Set configuration before `govhub-core.js` loads:

```html
<script>
window.GOVHUB_CONFIG = {
  apiBase: "/api/govhub/v1",
  timeoutMs: 10000,
  storage: true,
  namespace: "govhub.frontend.v1"
};
</script>
```

`storage: false` disables local persistence when the backend owns all state.

## Supplying initial data

Provide a partial or complete data graph before page scripts load:

```html
<script>
window.GOVHUB_DATA = {
  dashboard: { workItems: [] },
  submitter: { requests: [], activeRequestId: null },
  reviewer: { requests: [] },
  taskforce: { requests: [] },
  admin: {
    people: [],
    teams: [],
    bundles: [],
    complexitySlas: [],
    slaRules: [],
    audits: []
  }
};
</script>
```

An inline `<script id="govhub-data" type="application/json">` block is also supported. Injected data takes precedence over browser storage; browser storage takes precedence over the packaged seed.

Collections may be empty. Unknown properties are ignored by persona normalizers, missing display fields receive safe fallbacks, invalid dates are repaired, and invalid numeric values are bounded.

## Shared client

`GovHubCore.request(path, options)` is the single fetch boundary. It prefixes `apiBase`, adds JSON headers, enforces a timeout with `AbortController`, parses JSON or text responses, and returns a non-throwing result:

```js
const result = await GovHubCore.request("requests/GOV-2026-0142", {
  method: "PATCH",
  body: JSON.stringify({ status: "Submitted" })
});

if (result.ok) window.GOVHUB_DATA.reviewer.requests = result.data;
```

Recommended endpoint groups:

| Surface | Read | Mutations |
| --- | --- | --- |
| Command center | `GET /work-items` | none required |
| Submitter | `GET /requests?owner=me`, `GET /requests/:id` | create request, save answer, upload evidence, submit, clarification response |
| Reviewer | `GET /reviews?assignee=me`, `GET /requests/:id/review` | review item, private note, clarification, team decision |
| Task Force Lead | `GET /portfolios/mine` | transfer, nudge, escalate, hold/resume, meeting, comment, cancel |
| Admin | configuration collections and audit history | people, roles, team routing, questionnaire bundle, SLA, controls, publish |

Use server-issued request IDs, versions, actor identity, and timestamps as authoritative values after each mutation.

## Browser events

The shell emits integration events on `window`:

| Event | Purpose |
| --- | --- |
| `govhub:data-change` | Any shared store write; detail contains `path` and `value` |
| `govhub:submitter-action` | Submitter interaction; detail contains action, request ID, and phase |
| `govhub:reviewer-action` | Review progress, chat, notes, clarification, or decision |
| `govhub:taskforce-action` | Portfolio intervention and resulting request status |
| `govhub:admin-change` | Administrative configuration mutation |
| `govhub:render-error` | A guarded surface failed to render |
| `govhub:storage-error` | Browser storage was unavailable or full |

Example adapter:

```js
window.addEventListener("govhub:reviewer-action", async (event) => {
  await GovHubCore.request(`reviews/${event.detail.requestId}`, {
    method: "PATCH",
    body: JSON.stringify(event.detail)
  });
});
```

For production, call the backend inside the action handler, replace the optimistic collection with the authoritative response, then call the page renderer or reload the route.

## Core record shapes

### Work item

Required display identity is `id` and `title`. Supported operational fields include `persona`, `status`, `stage`, `timing`, `tag`, `detail`, `team`, `risk`, `updatedAt`, and `decision`.

### Submitter request

The thread shape includes `id`, `reference`, `title`, `status`, `statusKey`, `updatedAt`, `archived`, `session`, and `conversationHtml`. `session` contains phase, answer maps, autofill provenance, active form, follow-up count, and lifecycle timestamps. A backend can replace `conversationHtml` with structured messages later without changing the answer or routing state contract.

### Reviewer request

The reviewer accepts request identity, type, risk, status, current team and role, owner assignment, lifecycle dates, answers, qualification criteria, intake items, team-question items, evidence, route groups, chat, private notes, activity, clarification state, team decision, and optional final decision. Route items support independent role, state, SLA, engagement, due, and decision metadata.

### Task Force Lead request

The portfolio record includes request identity, LOB, business unit, lead, age, inactivity, nearest due position, status, holding point, flags, optional meeting, team routes, and history. The UI never exposes approve or reject actions to this persona.

### Administration

The admin graph is split into people, governance teams, versioned questionnaire bundles, request-level complexity SLAs, route-specific SLA rules, and append-only audit events. Keep published configuration immutable, create a new version for changes, and pin in-flight requests to the version active at intake.

## Handoff sequence

1. Inject API data into the existing normalized shapes and disable browser storage in integration environments.
2. Replace event listeners with authenticated API mutations while preserving optimistic UI behavior.
3. Rehydrate server IDs, versions, timestamps, permissions, and concurrency results after each mutation.
4. Add authorization at both route and action level; hiding a control is not an authorization boundary.
5. Replace the document extraction fixture with upload, scanning, extraction, provenance, and confidence endpoints.
6. Replace deterministic chat responses with the approved orchestration service while retaining escaped/sanitized rendering.
7. Add server-side audit, notification, SLA clock, and workflow-transition enforcement.

The frontend deliberately keeps rendering, workflow presentation, empty states, responsive behavior, and persona-specific interactions separate from transport so backend work does not require redesigning the application shell.
