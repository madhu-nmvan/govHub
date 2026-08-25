# GovHub frontend shell

GovHub is a dependency-free, multi-persona governance application shell. It is built for product-launch permission, AI governance, security-risk acceptance, routed team review, Task Force Lead coordination, and administration—not generic project management.

The package contains five complete surfaces:

- `index.html`: shared command center and persona entry point
- `submitter.html`: chat-first intake with synchronized forms, document autofill, routing, review, submission, status, and request history
- `reviewer.html`: portfolio dashboard, review queue, request workbench, evidence, notes, clarification, and team decisions
- `taskforce.html`: operational portfolio, intervention signals, transfers, nudges, escalations, holds, meetings, cancellation, and portfolio chat
- `admin.html`: people, team routing, questionnaire versions, SLA rules, controls references, publishing, and audit export

## Run locally

From this directory:

```bash
python3 -m http.server 4173
```

Open `http://127.0.0.1:4173/`. All links are relative, so the folder can also be served behind an existing web server or static hosting path.

## Frontend behavior

- Every persona accepts data through `window.GOVHUB_DATA`, an inline `#govhub-data` JSON script, or the included local seed.
- Interactive changes survive refresh through namespaced browser storage.
- Every collection accepts empty, short, long, missing, or partially malformed records without relying on showcase counts.
- Dynamic values are escaped before rendering; rich assistant content is restricted to a small safe markup set.
- External repository links are protocol-validated.
- Every material action emits a `govhub:*` browser event for backend or analytics adapters.
- A shared request client is ready for REST integration without changing persona renderers.
- Empty and render-failure states are part of the shell.

Use `INTEGRATION.md` for the data contract, events, API boundary, and backend handoff sequence.

## Submitter walkthrough

1. Start a request in chat and answer the shared intake naturally.
2. Optionally upload `AI-Prior-Authorization-Request-Brief.docx`. The extraction fixture fills questions 3–12, retains confidence, and leaves every value editable.
3. The form icon opens a synchronized questionnaire drawer. General is the only available form before routing.
4. After the shared intake, the routing engine exposes nine team questionnaires, maps overlapping data, and groups remaining detail into guided follow-ups.
5. The combined review shows the exact questions, answers, routed teams, and roles before submission.
6. Submission records a request reference, routes, service levels, timestamps, and the horizontal lifecycle status.
7. The request sidebar opens and closes, starts independent requests, switches their saved conversations, and separates final decisions into Archive.

The included seed represents eight decision-bearing questionnaire destinations plus Enterprise Architecture as Informed. It keeps the domain routes requested in the source material: RAI, Compliance-Tech, Privacy, InfoSec-Office, Enterprise Architecture, Procurement through the ESG Request process, Catalyst, InfoSec-VSRM, and OAGC through the Offshore form.

## Data and privacy

The shell runs entirely in the browser unless `GOVHUB_CONFIG.apiBase` is configured. Local data is intended only for interface evaluation. Do not enter real PHI, credentials, or sensitive production information into a static evaluation build.

To clear saved evaluation state:

```js
GovHubCore.clear()
location.reload()
```

## Visual treatments

The treatment switcher is available on every surface:

- Current: the established GovHub application treatment
- EDS colors: Elevance palette and brand treatment
- EDS full: palette plus the flatter EDS component geometry and type scale

The selected treatment travels between pages through `#eds-colors` or `#eds-full`. `EDS_DESIGN_TOKENS.md` records the extracted reference decisions.

## Source grounding

The domain model, qualification logic, questions, routing destinations, roles, evidence, and SLA labels were derived from the supplied GovHub workbooks and requirements documents, including the governance-team service-catalog matrix, AI Production requirements, implementation specification, and persona user stories. AI Production qualification requires production go-live scope, AI/ML/LLM involvement, and protected or sensitive data. Vendor, offshore, member/provider, regulated-function, architecture, and security facts act as additional routing triggers.
