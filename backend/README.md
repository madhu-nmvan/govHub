# Submitter Flow — Backend (local-only)

FastAPI + **LangGraph** + SQLite + local filesystem. A working implementation of
`api/openapi.yaml` with no AWS services and no managed model gateway.

The submission lifecycle is **one LangGraph run per submission**, checkpointed to
SQLite and interrupted at every point a human is needed. Each HTTP request
resumes that same graph thread. There is no phase column, no service-side state
machine, and nothing that re-derives "where were we" — the checkpointer is the
only thing that knows, and everything else reads it.

---

## Quickstart

```bash
# 1. venv + install
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. run — both SQLite files are created on first use; the governance catalog
#    is read straight from app/seed/*.json, so there is no migrate/seed step.
.venv/bin/uvicorn app.main:app --reload --port 8000

# 3. (optional) watch the whole flow run, printed as it happens
.venv/bin/python scripts/smoke_test.py

# 4. tests — throwaway temp DBs, AI_PROVIDER pinned to the stub, zero network
.venv/bin/python -m pytest -q
```

Interactive docs at `http://localhost:8000/docs`. Every endpoint takes
`Authorization: Bearer <anything>` (see "Local stand-ins").

---

## The idea

A naive intake form asks all N questions and then routes. This one treats routing
as constraint satisfaction over **partial** knowledge, which lets it answer three
things a form cannot:

1. **Which teams are already decided?** A team is TRIGGERED the moment any one of
   its rules is fully satisfied, and RULED_OUT once every one of its rules has a
   known-false condition.
2. **Can this question still change anything?** Only if some team is still
   undecided *and* that team has a rule waiting on this question's field.
   Everything else is dead weight and is never asked — and is reported in
   `skipped[]` with a reason, rather than silently dropped.
3. **Are we done?** When zero teams are undecided. At that instant the interview
   stops, with a proof that no further answer could add or remove a team.

That third point is the safety property, and it is the one place an intake tool
would normally risk missing a governance team. It is enforced by
`app/routing_engine.py` and proved exhaustively in
`tests/test_routing_engine.py::test_completeness_is_closed_under_any_remaining_answers`,
which verifies ~160k distinct complete states.

In practice, on the seeded catalog of 23 teams and 9 questions: **one** answer
(`request_type`) settles 17 of 23 teams; **seven** answers settle all 23.

---

## The graph

`app/graph/submission_graph.py` — one `StateGraph`, compiled with a
`SqliteSaver` whose `thread_id` is the `submissionId`.

```
START ──> route ──[dispatched]──> END
            │
            └──[still live]──> await_input ──(interrupt: human)
                                    │
    ┌───────────────┬───────────────┼──────────────┬────────────┐
record_answer   chat_turn    ingest_documents    seal       dispatch
    └───────────────┴───────────────┴──────────────┴────────────┘
                                    │
                                    └──> route
```

| Node | Agency | What it does |
|---|---|---|
| `route` | RULE | Re-derives routing, phase, next question, skips and progress from `answers` alone. The only writer of those fields. |
| `await_input` | HUMAN | A real `interrupt()`. Its payload is the full `AgentState`. Deliberately side-effect-free — an interrupt node re-executes from the top on resume. |
| `record_answer` | HUMAN | A typed answer to the question on screen. |
| `chat_turn` | LLM | `AIProvider.interview_turn` over the live pending bank. |
| `ingest_documents` | LLM | `AIProvider.extract_prefills`, per file, against the bank recomputed between files. |
| `seal` | HUMAN | Marks the package sealed. Does not dispatch. |
| `dispatch` | RULE | One ticket, one instant, one record per triggered team. |

Resume payloads are tagged dicts — `{"kind": "answer" | "chat" | "documents" |
"seal" | "dispatch", ...}` — dispatched to a node by a conditional edge.

**The AI runs inside the graph, not alongside it.** An answer the interview agent
captured is an ordinary state mutation, checkpointed with everything else and
indistinguishable downstream from a typed one apart from its `source`. The tests
prove this by injecting fake providers at the *node*, not at the HTTP layer.

### Why this is genuinely interrupt/resume

`tests/test_graph_resume.py` throws away the compiled graph **and its database
connection** mid-submission, rebuilds both, and carries on. State, position and
the pending interrupt all survive, because they were never in this process.

---

## The contract

`AgentState` is the whole submitter-visible world, returned by every
state-changing endpoint, and a direct projection of checkpointed graph state:

```jsonc
{
  "phase": "INTAKE" | "TEAM_QUESTIONS" | "SEAL" | "DISPATCHED",
  "currentQuestion": { "questionId", "text", "type", "required",
                       "options", "evidenceHints", "rationale" } | null,
  "answers":  [ { "questionId", "text", "value", "source",
                  "relevanceScore", "provenance" } ],
  "routing":  { "triggered": [...], "ruledOut": [...], "undecided": [...],
                "complete": bool },
  "skipped":  [ { "questionId", "text", "skipReason" } ],
  "progress": { "asked", "remaining", "skipped", "teamsDecided", "teamsTotal" },
  "teamQuestions": [ { "questionId", "text", "type", "required", "options",
                       "appliesToTeams", "existingAnswer" } ],
  "ticketId": string | null
}
```

| Method | Path | Returns |
|---|---|---|
| POST | `/sessions` | `{sessionId, submissionId, state}` |
| GET | `/sessions/{sessionId}` | `{sessionId, submissionId, status, state}` |
| POST | `/sessions/{sessionId}/answer` | `{state}` |
| POST | `/sessions/{sessionId}/chat` | `{reply, captured, state}` |
| POST | `/sessions/{sessionId}/documents` | `{documents, state}` |
| POST | `/sessions/{sessionId}/seal` | `{state}` |
| POST | `/submissions/{submissionId}/dispatch` | `{ticketId, dispatchedAt, teamRecords, state}` |
| GET | `/submissions/{submissionId}/status` | `SubmissionStatus` |
| DELETE | `/submissions/{submissionId}` | `204` |
| GET | `/submissions/{submissionId}/clarifications` | `[Clarification]` |
| POST | `/submissions/{submissionId}/clarifications/{id}/answer` | `Clarification` |
| GET | `/submissions/{submissionId}/audit` | `[AuditEntry]` |

`api/openapi.yaml` is the contract, and `tests/test_openapi_contract.py` fails if
code and contract disagree about a route, a schema's fields, or an enum.

---

## Where state lives

| Concern | Home | Why |
|---|---|---|
| Graph position, answers, lifecycle facts | LangGraph checkpointer (`graph_checkpoints.sqlite`) | The single source of truth. |
| Audit trail, answers of record, activations, ticket + team records, documents, clarifications | SQLAlchemy tables (`submitter.db`) | Durable records other systems key off. Written as a one-way projection of graph state (`app/records.py`) — never read back to decide flow. |
| Teams, trigger rules, question banks | `app/seed/*.json`, read directly | Immutable published reference data, not a record. Mirroring it into tables would only create a second thing to keep in sync. |

`Session.status` (`active` / `sealed` / `dispatched` / `discarded`) is computed at
response time. There is no stored phase anywhere.

---

## Guards & invariants

| Invariant | Where |
|---|---|
| Session start is idempotent on `sessionId` — a retry resumes, never restarts | `submission_service.start_or_resume_session` |
| Dispatch is idempotent on `submissionId` — 201 once, 200 forever after, same ticket and record ids | `dispatch` node (the graph passes through it once, then ends) + unique constraints |
| Every triggered team's SLA clock starts at the same instant | `dispatch` node computes one timestamp, writes it to every record |
| Only a live question — or one already answered, so mistakes are fixable — can be answered | `submission_service._answerable_ids` → 422 `NOT_ASKABLE` |
| A correction re-derives everything, and drops answers the new value made inapplicable | `state.derive` / `_prune_inapplicable` |
| A reused answer is a real answer to the question it lands on, or is not made | `carryover.adapt_value` |
| A reused answer never overwrites one the submitter typed or edited | `state._apply_carryover` |
| Rejecting a prefill puts the question back on the list, it does not file a blank | `routing_engine.is_blank` + `state.derive` |
| A provider can only fill questions from the bank it was handed | `chat_turn` / `ingest_documents` nodes |
| Sealed and dispatched packages are closed for writes | `_guard_writable` → 409 |
| Seal is only reachable with nothing outstanding | `phase == SEAL` |
| Every state change writes an audit entry | `records.sync` |
| Clarification answers never rewrite a sealed package | stored on the `Clarification` row |

---

## Local stand-ins for the deployed architecture

| Production | Here |
|---|---|
| LangGraph on a managed agent runtime | LangGraph in-process, `SqliteSaver` checkpointer |
| DynamoDB single table | SQLite via SQLAlchemy |
| S3 published Knowledge Base | `app/seed/*.json` |
| S3 evidence prefix | `./uploads/<submissionId>/` |
| Managed model gateway | `AI_PROVIDER=stub` (default), `azure_openai`, `gemini`, or `ehap` |
| Okta JWT via Lambda Authorizer | any `Bearer` token accepted, unverified, used only as an audit actor |
| Async `extraction-svc` | synchronous call inside the `ingest_documents` node |

### `AI_PROVIDER`

- **`stub`** (default, and what tests always run): zero network calls, zero
  credentials. `extract_prefills` returns `[]`; `interview_turn` declines to
  parse free text and says so. Every deterministic path still works.
- **`azure_openai`**: real calls to an Azure OpenAI deployment — a working
  `app/ai/extraction_graph.py` and `app/ai/interview_graph.py`. Requires
  `AZURE_OPENAI_API_KEY` / `AZURE_OPENAI_ENDPOINT` in `backend/.env`
  (gitignored — never hardcode a key in source).
- **`gemini`**: real calls to Google's Generative Language API. Requires
  `GEMINI_API_KEY` and `GEMINI_MODEL` in `backend/.env`.
- **`ehap`**: real calls to Elevance Health's sanctioned model gateway
  (Amazon Bedrock, ESG-approved models only). This is the **production**
  provider the PRD's "Model governance" section names. Selected
  **environment-only** (see [`docs/adr/0001-ehap-is-an-environment-only-provider.md`](../docs/adr/0001-ehap-is-an-environment-only-provider.md)):
  set `AI_PROVIDER=ehap` in `backend/.env` and provide the org-issued
  credentials in the same file. Deliberately not offered by the in-app
  settings panel — credentials are org-issued rather than user-pasted, and
  the request-side of `PUT /settings/ai` refuses `ehap` for the same reason.

Every provider degrades the same way: a model or network failure means "ask
the submitter directly", never a crash. Model output is never trusted — every
match is re-validated against the question's real declared type and options
(`app/ai/matching.py`) before it can become an answer.

### `EHAP_MOCK_MODE` — off-network development

EHAP is reachable only from inside the Elevance network. To let a developer
working off-network exercise the AI paths anyway, set `EHAP_MOCK_MODE=1` in
`backend/.env` alongside `AI_PROVIDER=ehap`. The transport is short-circuited
to a canned response before any socket is opened; `is_configured()` reports
ready without credentials; every call logs at WARNING once so a canned answer
cannot be mistaken for a real one. Off by default — an ordinary run and
every deployed run always call real EHAP. Truthy values: `1`, `true`, `yes`,
`on` (case-insensitive); a bare `0` or `false` is treated as OFF.

---

## Seed data

`app/seed/teams.json` — 23 governance teams transcribed from the source
workbook's per-team tabs. Rules are
`{ruleId, engagement, riskTier, slaHours, allOf: [{field, op, value}], sourceText}`:
a rule fires when **all** its conditions hold, a team fires when **any** of its
rules fires. `sourceText` is surfaced to the submitter so an activation is never
unexplained. Teams also carry the artifact questions they ask once triggered,
gated by `appliesToRequestType`.

The rule transcription is deterministic: `scripts/sync_trigger_rules.py`
updates the rules from the workbook's Trigger Logic semantics, including
Compliance-Tech's "any two" threshold. Run it with `--check` in verification.
Request type is required context, not a shortcut that activates a team by
itself.

`app/seed/round1_questions.json` — 28 intake questions, each with an optional
`askWhen` gate and a submitter-facing `rationale` ("why am I being asked this").

`app/seed/intake_carryover.json` + `app/seed/equivalence_map.json` — the two
halves of **answer reuse**. See below.

---

## Answer reuse — say it once

511 team questions were written by 23 teams working in isolation, so the same
fact is asked over and over, and a good third of what they ask the intake round
has already established. Two catalogs record it:

| Catalog | Hop | What it says |
|---|---|---|
| `intake_carryover.json` | intake → team | This intake answer fully answers these team questions |
| `equivalence_map.json` | team → team | These questions across teams are one ask in different words |

`app/carryover.py` applies both, and `state.derive` calls it on every pass
through `route`. Three properties hold, and each is a test:

- **Nothing is suppressed.** Every team's question is still asked, in that
  team's own wording. Reuse only means it arrives pre-filled as `cascaded` —
  which the UI renders as an unconfirmed prefill with Accept / Edit / Reject.
  Dropping a compliance team's question because someone else asked something
  similar is not a call this codebase gets to make.
- **A copy is type-checked, not blind.** The catalogs cluster by meaning, and
  meaning is indifferent to answer type — 9 clusters mix a boolean question
  with a free-text one. `carryover.adapt_value` either produces a real answer
  to the *target* question or refuses. Without it you get
  `"What types of data will be involved?" -> "Yes"` filed as an answer of
  record. A refusal costs one question; a bad copy costs a reviewer their
  trust in the whole package.
- **It is a function of what the submitter actually said.** Recomputed from
  scratch every pass, from *given* answers only. Revise an intake answer and
  every prefill it produced follows; edit a prefill and it becomes `typed`, at
  which point it is never overwritten and never used as a source; reject one
  and the question goes back on the list.

**Known gap.** `routing_engine.skipped_questions` retires an intake question
once it can no longer change which teams trigger — it has no idea some of those
questions would have pre-filled team questions. On the EDU walk that skips 5
carrying questions (`GI.13`, `LOB.1`, `MPI.9`, `PI.1`, `RBI.7`) worth ~15 team
questions. Nothing is lost — the facts get captured in round two instead, under
a team's wording, and still fan out from there — but asking them during intake
would be strictly cheaper. That is a product call (a longer intake for a shorter
round two), so it is flagged here rather than made unilaterally.

---

## The `/dev` harness — NOT in the contract

Raising a clarification is the Reviewer flow's action, and the Reviewer flow is
out of scope. `POST /dev/submissions/{id}/clarifications` is a clearly-labelled
local stand-in so the Submitter-facing half of the lifecycle can be exercised end
to end. Delete `app/routers/dev.py` and its one line in `main.py` any time
without touching the real API surface.

---

## Deliberate simplifications

- **No confirm gate.** The old `CONFIRM_GATE` phase is gone. Extracted and
  AI-inferred answers count immediately, carrying their `source`,
  `relevanceScore` and `provenance` for the UI to flag; the submitter corrects
  one by answering the question again. The hard human gate is the seal.
- **Clarification answers do not rewrite the sealed package.** They live on the
  clarification record. An addendum after dispatch is a different artifact from
  an answer given before the seal.
- **Extraction is synchronous.** No queue, no worker.
- **Auth is not real.** Any bearer token is accepted without verification.
- **Discard is soft.** Nothing is ever erased, including the graph checkpoint.

---

## Project layout

```
app/
  main.py                  FastAPI app + routers
  config.py                env-overridable constants (two SQLite paths, AI provider)
  database.py deps.py      SQLAlchemy plumbing; bearer-token actor
  routing_engine.py        the completeness engine — pure, no I/O
  question_bank.py         the published catalog, read from app/seed/*.json
  graph/
    submission_graph.py    THE state machine: nodes, edges, SqliteSaver
    state.py               graph state shape + derivation of AgentState
  records.py               one-way projection of graph state into records + audit
  models.py                SQLAlchemy records (no phase column, by design)
  schemas.py               the wire contract
  services/                submission_service (drives the graph), clarifications, audit
  routers/                 sessions, submissions, clarifications, audit, dev
  ai_provider.py           AIProvider interface + stub + Azure OpenAI
  ai/                      real-provider internals (extraction + interview agents)
  seed/                    teams.json, round1_questions.json
tests/
  test_routing_engine.py   pinned behaviour + the exhaustive safety property
  test_graph_resume.py     checkpoint survives dropping and rebuilding the app
  test_idempotency.py      session start, dispatch, seal, discard
  test_api_contract.py     full lifecycle, AI seams, guard rails
  test_openapi_contract.py code vs api/openapi.yaml drift
scripts/smoke_test.py      manual end-to-end walkthrough, printed
```

---

## Test results

```
61 passed
```

The suite runs in ~20s; almost all of that is the exhaustive routing-completeness
property test.
