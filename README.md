# GovHub Unified

Four-role GovHub application rebuilt on the current UXFile submitter/reviewer
codebase. Task Force Lead and Administration remain modular workspaces backed
by their own service; they share the UXFile Advanced/Adnan 2 visual language.

## Source ownership

| Role | Frontend | Backend |
|---|---|---|
| Submitter | Current UXFile React flow | Current UXFile FastAPI/LangGraph service |
| Reviewer | Current UXFile React flow | Current UXFile reviewer service |
| Task Force Lead | Modular task-admin React workspace | Task-admin Python API |
| Administrator | Modular task-admin React workspace | Task-admin Python API |

The integration seam is intentionally narrow:

- `frontend/src/App.tsx` provides role-guarded top-level routes.
- `frontend/src/task-admin/session.ts` authenticates every role through one
  backend-issued HttpOnly session. No demo passwords or credential table are
  bundled into browser code.
- `frontend/vite.config.ts` namespaces the task/admin service under
  `/task-admin-api/*`.
- Submitter/reviewer engine calls use `/task-admin-api/ux/*`. The authenticated
  backend verifies the HttpOnly session, injects the server-only UX identity,
  and relays the existing UXFile API contract. No actor mapping, bearer token,
  provider key, or credential table is bundled into browser code.
- The server-only engine bridge is configured through
  `GOVHUB_SUBMITTER_ACTOR_ID`, `GOVHUB_REVIEWER_ACTOR_ID`, and
  `GOVHUB_UX_ENGINE_URL`.

## Repository layout

One backend distribution, one frontend, and nothing that is not code kept
beside code.

```
backend/
  src/govhub/
    core/        paths, config          — shared, imports nothing above it
    domain/      teams, shared facts    — imports only core
    engine/      submitter/reviewer     :8000  (FastAPI + LangGraph)
    workspace/   task force / admin     :4176  (relay + Lambda handler)
  migrations/    SQL applied by setup
  tests/         engine/ and workspace/, mirroring src
  scripts/       ingest, enrich, migrate, seed
frontend/
  src/
    app/         entry point and routes
    features/    intake, review, taskforce, admin, assistant, home, settings
    shared/      ui, layout, api, lib, theme
    styles/
infra/           deployment (Lambda template)
api/             OpenAPI contracts
docs/            PRD, architecture, workbooks, archive/
scripts/         setup.{sh,ps1}, dev.{sh,ps1}
```

The dependency direction is one-way — `engine`/`workspace` -> `domain` ->
`core` — so the two services cannot grow an import back into each other.
They are separate processes on separate ports and deploy separately; what they
share, they share by importing it, not by reading each other's files.

Frontend imports use the `@/` alias for everything inside `src/`, so a file's
imports do not encode where it sits in the tree.

## Visual contract

UXFile Advanced with Adnan 2 is applied before React mounts. Submitter,
Reviewer, Task Force and Administration share its typography, navy/cyan
palette, gradients, cards, dashboard canvas and navigation treatment. There
is no runtime treatment selector in the integrated product.

## Local services

| Service | Port |
|---|---:|
| Unified React frontend | 5173 |
| Submitter/Reviewer FastAPI | 8000 |
| Task Force/Admin API | 4176 |

### First-time setup

A single PostgreSQL database holds everything — the submitter/reviewer engine's
records, its LangGraph checkpoints, and the task/admin service's tables. There
is nothing else to provision, and moving to a managed instance (RDS) later is a
change to one connection string, `SUBMITTER_DATABASE_URL`.

One command. It installs dependencies, creates the Postgres database, applies
the schema, seeds the demo sign-in accounts and writes `backend/.env`:

```bash
./scripts/setup.sh
```

**On Windows**, use the PowerShell equivalents — same behaviour, same flags,
same output. They exist as separate files rather than asking for a POSIX shell
because a Windows virtualenv puts its executables in `.venv\Scripts`, not
`.venv/bin`, so the `.sh` scripts cannot work here even under Git Bash:

```powershell
.\scripts\setup.ps1
```

Flags map directly: `-Reset`, `-Yes`, `-SkipDeps`. Override the Postgres
target with `$env:DATABASE_URL` exactly as `DATABASE_URL` does on Unix.

**It is safe to run on a machine that already has PostgreSQL and a `govhub`
database.** By default nothing is dropped — it creates what is missing and
upserts the demo accounts, so an existing dataset survives untouched.

| Command | What it does |
|---|---|
| `./scripts/setup.sh` | Set up, keep any existing data |
| `./scripts/setup.sh --reset` | Wipe and rebuild the database — names the record count and makes you type the database name to confirm |
| `./scripts/setup.sh --reset --yes` | Same, without the prompt (CI) |
| `./scripts/setup.sh --skip-deps` | Databases only; leave virtualenvs and `node_modules` alone |

Pass your key on the same line and it is written into `backend/.env` and the
provider switched to Gemini:

```bash
GEMINI_API_KEY=your-key ./scripts/setup.sh
```

If your PostgreSQL is not the local `gov_hub` database, point `DATABASE_URL`
anywhere and nothing else changes:

```bash
DATABASE_URL=postgresql://user:pass@host:5432/gov_hub ./scripts/setup.sh
```

<details>
<summary>Manual setup, if you would rather not use the script</summary>

```bash
cd backend   && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cd ../frontend && npm install

createuser --login --pwprompt govhub          # enter: govhub
createdb --owner=govhub gov_hub
psql postgresql://govhub:govhub@localhost:5432/gov_hub -f backend/migrations/001_schema.sql
DATABASE_URL=postgresql://govhub:govhub@localhost:5432/gov_hub \
  backend/.venv/bin/python scripts/seed_accounts.py

cp backend/.env.example backend/.env      # then fill in the Gemini fields
```

`.env.example` already carries the matching
`SUBMITTER_DATABASE_URL=postgresql://govhub:govhub@localhost:5432/gov_hub`.
Change it if your
database is elsewhere — it is what points the engine at its storage, and the
engine creates its own tables there on first start. The schema file above only
covers the task/admin tables.
</details>

### Upgrading a checkout that predates the single database

Only if you already ran this app before and have real data in
`backend/submitter.db`. A fresh clone needs none of this — setup starts on
Postgres directly.

```bash
cd backend && .venv/bin/python scripts/migrate_to_postgres.py \
  --target postgresql://govhub:govhub@localhost:5432/gov_hub
```

It copies every engine table and every LangGraph checkpoint thread into the
database the task/admin service already uses, then re-counts both sides and
reports any row that did not arrive. It refuses to write into a database that
already holds engine data unless you pass `--force`, so running it twice cannot
silently double anything. Add `SUBMITTER_DATABASE_URL` to `backend/.env`
afterwards (setup writes it for you) and restart. Back up first — the SQLite
files are left untouched, so the old state stays available if you need it.

### AI provider credentials — Gemini

No key is needed to run the app. Routing, questions, review and decisions all
work on the built-in provider. A key is only needed for document extraction,
answer matching and the chat assistant.

This build is configured for **Google Gemini**.

**1. Get a key** from <https://aistudio.google.com/apikey>.

**2. Point the backend at it.**

```bash
cp backend/.env.example backend/.env
```

Then set exactly these three lines in `backend/.env`:

```
AI_PROVIDER=gemini
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-2.0-flash
```

Leave every `AZURE_OPENAI_*` field blank — they are ignored while
`AI_PROVIDER=gemini`.

**3. Or set it from the UI instead.** Sign in, open the left rail, click the
gear next to your avatar (bottom left), choose Gemini, paste the key, hit Test
connection, then Publish. No restart needed, and it writes through to
`backend/.env` so it survives the next start.

**Confirm it took:**

```bash
cd backend && .venv/bin/python -c "from dotenv import load_dotenv; load_dotenv('.env'); from app.ai import settings; print('gemini ready:', settings.is_configured('gemini'))"
```

`gemini ready: True` means the key and model are both in place. `False` means
one of them is still blank — the app will refuse to route to Gemini rather
than fail silently mid-request.

`.env` is gitignored everywhere in this repo, so no key reaches git. Bring
your own; there is nothing shared here to rotate. Never put a provider key in
`frontend/.env` or in a `VITE_*` variable — Vite ships those straight to the
browser.

### Selecting a different provider

One `AI_PROVIDER` value governs both the engine and the workspace. Every
call goes through the model-gateway seam and dispatches by this value at
call time, so a change takes effect on the next request — no restart.

| Value | What it is | How you pick it |
|---|---|---|
| `stub` | Deterministic, zero network calls; document extraction and free-text chat are unavailable, everything else works | Default. Set nothing, or `AI_PROVIDER=stub` |
| `azure_openai` | Real calls to an Azure OpenAI deployment | Fill `AZURE_OPENAI_*` in `backend/.env` — or from the in-app settings panel (gear next to your avatar) |
| `gemini` | Real calls to Google's Generative Language API | Fill `GEMINI_API_KEY` / `GEMINI_MODEL` in `backend/.env` — or from the same settings panel |
| `ehap` | **Production.** Elevance Health's sanctioned model gateway (Amazon Bedrock, ESG-approved models only) — the PRD's "Model governance" path | **Environment-only.** Set `AI_PROVIDER=ehap` in `backend/.env` and provide the org-issued credentials there — deliberately not offered by the settings panel (see [`docs/adr/0001-ehap-is-an-environment-only-provider.md`](docs/adr/0001-ehap-is-an-environment-only-provider.md)) |

#### Off-network development (`EHAP_MOCK_MODE`)

EHAP is reachable only from inside the Elevance network. To exercise the AI
paths on a laptop that cannot reach the gateway, set `EHAP_MOCK_MODE=1` in
`backend/.env` alongside `AI_PROVIDER=ehap`. Every EHAP call is short-
circuited to a canned response before any socket is opened, `is_configured()`
reports ready without credentials, and each canned reply logs at WARNING so
it cannot be confused for a real one. Off by default — an ordinary run and
every deployed run always call real EHAP.

### Run

```bash
./scripts/dev.sh          # Windows: .\scripts\dev.ps1
```

Starts all three local services — the engine (`:8000`), the task-admin relay
(`:4176`), and the frontend (`:5173`) — then open
<http://127.0.0.1:5173/>. Ctrl+C stops all three, and if any one of them dies
the other two are stopped with it rather than left running as a stack that
still loads but fails every request.

Every script is a matched pair — same steps, same flags, same output:

| Task | macOS / Linux | Windows |
|---|---|---|
| First-time setup | `./scripts/setup.sh` | `.\scripts\setup.ps1` |
| Run all three services | `./scripts/dev.sh` | `.\scripts\dev.ps1` |

Administration's **Trigger Mapping** view imports itself from the tracked
workbook at `docs/OneDrive_1_7-29-2026/Gov Team Reqs by Service Catalog
Types.xlsx` the first time it is opened — nothing to run by hand. Point it
elsewhere with `GOVHUB_TRIGGER_MAPPING_WORKBOOK=/path/to/file.xlsx`. A
questionnaire saved in Administration notifies the owning governance team
over a direct call from the relay to the engine (`GOVHUB_UX_ENGINE_URL`,
default `http://127.0.0.1:8000` — already what `dev.sh` starts on); only
change it if you run the engine on a different host or port.

### Demo sign-in accounts

Seven local accounts are seeded, one per role. They are backend records —
production identity can replace the authentication service without changing
any role workspace.

| Username    | Password    | Persona shown in the UI | Role            | Workspace                     |
|-------------|-------------|-------------------------|-----------------|-------------------------------|
| `demosub`   | `demosub`   | Demo Sub                | request-owner   | Submitter                     |
| `demorev`   | `demorev`   | Devon Pike              | expert-reviewer | Reviewer                      |
| `demodec`   | `demodec`   | Marcus Bell             | decision-owner  | Reviewer (decision rights)    |
| `demotfl`   | `demotfl`   | Demo TFL                | taskforce-lead  | Task Force Lead               |
| `demotflj`  | `demotflj`  | Jennifer Hartman        | taskforce-lead  | Task Force Lead (second lead) |
| `demotfll`  | `demotfll`  | Lysa Rowe               | taskforce-lead  | Task Force Lead (third lead)  |
| `demoadmin` | `demoadmin` | Maya Thompson           | administrator   | Admin                         |

Every password is the username itself.

These are **local demo accounts only**. There is no real authentication behind
them — the demo backend trusts the actor the client sends, and the user table
lives in a local Postgres. In the deployed architecture identity is an Okta
JWT validated by a Lambda Authorizer, and none of these records exist.

### Adding or changing an account

Passwords are stored as scrypt digests salted with the normalized username,
so they cannot be typed in by hand. Two ways to set one:

**From the admin workspace** — sign in as `demoadmin` and create the user
there (`POST /api/admin/users`). The service hashes the password for you.
This is the normal route.

**By re-seeding** — the seed reads `backend/govhub-local-table.json`,
which is **not tracked in git**, so a fresh clone has no accounts until that
file is present. Compute a digest with the same function the login path uses:

```bash
cd backend && python3 -c "
import hashlib
username, password = 'demosub', 'demosub'
print(hashlib.scrypt(password.encode(),
      salt=f'govhub-review-demo:{username.strip().lower()}'.encode(),
      n=2**14, r=8, p=1, dklen=32).hex())"
```

Put the digest in that user's `password` field, then:

```bash
cd backend && PYTHONPATH=src .venv/bin/python -m govhub.workspace.store.seed
```


## Verification

```bash
cd frontend
npm run lint
npm run build
npm test

cd ../backend
.venv/bin/python -m pytest -q          # engine and workspace, one suite
```

The UXFile routing property
`test_completeness_is_closed_under_any_remaining_answers` enumerates more than
160,000 states and is intentionally much slower than the remaining suite.
