# GovHub integrated demo backend

The supported demo runtime is deliberately local and straightforward:

- Python 3.10+ HTTP/API layer with Pydantic request validation
- native PostgreSQL as the single system of record
- one database user row per person, with one role and one derived workspace
- server-issued HttpOnly demo sessions and backend-enforced role boundaries
- complete team packages dispatched together
- one clock per decision-bearing team, with team-specific clarification pauses
- one request-level 30/60/90-business-day clock based on complexity
- append-only audit events and database-backed Task Force reporting
- React clients for the command center and every persona workspace
- versioned backend report artifacts with KPI strips, holder attribution,
  supporting tables, and bar, donut, line, grouped, stacked, progress, deadline,
  timeline, and dashboard renderers in React
- one role-scoped assistant endpoint shared by the command center, Reviewer,
  Administration, and Task Force reporting surfaces

The demo does not need Docker or AWS. `template.yaml` is retained only as an
older deployment reference and is not used by the supported local runtime.

## Native PostgreSQL setup

Start the PostgreSQL server already installed on the machine, then create and
seed the demo database once:

```bash
createuser --login --pwprompt govhub          # enter: govhub
createdb --owner=govhub gov_hub
.venv/bin/python seed_postgres.py
```

The default connection is
`postgresql://govhub:govhub@localhost:5432/gov_hub`. To use another
native PostgreSQL instance, set `DATABASE_URL` before running the seed or server.
The seed is idempotent and can be rerun to restore the supplied demo records.

## Administration configuration

The Administration workspace keeps `govhub_users` deliberately limited to
`name`, `username`, `password`, and `role`. Activation state, team membership,
and product-manager ownership are stored as governed records in
`govhub_items`. Administrators can add or edit people, deactivate accounts,
assign members from either People or Team configuration, and identify one
product manager per team. Deactivated accounts cannot create or reuse a
session.

Team questionnaire saves create immutable version snapshots automatically.
Each team also has a default SLA and Low/Medium/High SLA tiers. Policy records
store validated HTTP(S) links; the browser embeds them in a sandbox and always
offers a separate external link.

On first access, Trigger Mapping safely reads only the Open XML worksheet and
shared-string parts of `Gov Team Reqs by Service Catalog Types-07092026.xlsx`.
It never follows workbook external links or executes embedded content. The
resulting teams, concrete questions, and many-to-many connections are persisted
in PostgreSQL. Set `GOVHUB_TRIGGER_MAPPING_WORKBOOK` to use another approved
workbook path.

## Local run

Create a Python 3.10–3.12 virtual environment, install the backend dependencies,
build the React application in `../reviewer`, and start the integrated server:

```bash
python3.10 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd ../reviewer && npm install && npm run build
cd ../backend && .venv/bin/python local_server.py
```

Open `http://127.0.0.1:4175/`.

## GovAI conversation and reporting

Copy `.env.example` to the ignored `.env` file and set a server-side
`GEMINI_API_KEY`. The key is loaded only by the Python server and is never
included in the React bundle. Gemini receives the user's conversation, role,
and the names/descriptions of available report intents. PostgreSQL counts,
request records, holders, and chart values remain local; the validated intent
is executed by GovHub after the model responds.

Structured report responses use a 4,096-token output budget by default. Set
`GEMINI_REPORT_MAX_OUTPUT_TOKENS` to override it for a deployed model.

Ordinary messages produce chat or clarification responses. A chart is only
allowed after the user says the standalone word `report`, including a follow-up
that resolves an earlier report clarification. Agent-selected visuals are
restricted to application-owned pie, bar, and unfilled line templates.

## Demo personas

- `submitter` / `submitter`: Submitter workspace
- `demorev` / `demorev`: Reviewer workspace
- `demodec` / `demodec`: Decision-owner reviewer workspace
- `Carol Haupt` / `Carol Haupt`: Demo TFL portfolio
- `Jennifer Hartman` / `Jennifer Hartman`: Demo TFL 2 portfolio
- `Lysa Rowe` / `Lysa Rowe`: Demo TFL 3 portfolio
- `demoadmin` / `demoadmin`: Administration workspace with people, teams,
  questionnaire versions, policies, tiered SLAs, and Trigger Mapping

Each account receives exactly one workspace from its PostgreSQL role assignment.
The command center and protected API routes both enforce that assignment.

Run `GOVHUB_STORE=local GOVHUB_LOCAL_TABLE=/tmp/govhub-tests.json .venv/bin/pytest -q`
to execute the isolated regression suite without changing the PostgreSQL demo data.
