# Project context — Submitter Flow

Orientation for anyone — or anything — picking this repo up cold. Keep it accurate as the project evolves; it is the fastest way to get correct context instead of re-deriving it from the code.

## What this project is

The Submitter flow of the Agentic Governance Hub — the intake front-end where a Submitter raises a governance request, gets adaptively interviewed, is routed to whichever governance team(s) their answers trigger, and seals a package that dispatches to every triggered team at once. It's built as **one LangGraph run per submission** on a managed agent runtime — not a stateless multi-step form — that interrupts on every human input and resumes from a checkpoint, including for a reviewer's post-dispatch clarification days later.

**Source of truth, in priority order:**
1. `docs/PRD.md` — functional requirements, user stories, agency discipline.
2. `api/openapi.yaml` — the exact request/response contract. If code and this file disagree, the file is right until deliberately changed.
3. Architecture diagram: `Submitter_Flow_AWS_Reference_Architecture.html` (currently at `~/Downloads/Canada-AI-initiative-POC/` — copy it into `docs/architecture/` once this repo is the real project home; it isn't yet, so don't assume it always lives at that path).

This repo currently holds **planning documents only** — no application code yet. Don't scaffold `src/`, install dependencies, or invent a framework choice beyond what's below; that's a separate, deliberate step.

## Tech stack (from the source architecture — treat as fixed unless the PRD changes)

| Layer | Choice |
|---|---|
| Orchestration | LangGraph on a **managed agent runtime** — one graph run per submission, interrupt/resume checkpointing |
| API entry | Amazon API Gateway, **private** REST, Okta JWT via a **Lambda Authorizer** (private REST APIs have no native JWT authorizer) |
| Compute | AWS Lambda — `api-handler`, `extraction-svc`, `criteria-runner`, `dispatch`, each its own least-privilege execution role |
| AI | **A sanctioned model gateway, ESG-approved models only.** Every model call, every phase, goes through it. Never call a third-party LLM API directly. |
| System of record | Amazon DynamoDB, single table — answers + provenance + relevance, audit trail, graph checkpoints |
| Knowledge base | Amazon S3 — team question banks + criteria, versioned, **published only** (this flow never reads a draft) |
| Frontend | React SPA, split-pane (form + AI assistant, same record), served via CloudFront + S3 |
| Observability | Langfuse (self-hosted, every phase traced — prompts + evals) + CloudWatch (one correlation ID per request, end to end) |

## Domain glossary

- **Graph run** — the single LangGraph execution for one submission, from session init to dispatch (and beyond, for clarifications).
- **Checkpoint / interrupt-resume** — the graph pauses at every point it needs a human and resumes exactly there later; a draft is a live checkpoint, not a saved form.
- **Model gateway** — the sanctioned path for every model call. **EHAP** is the gateway the PRD names (§ "Model governance"); the engine reaches it through `backend/src/govhub/engine/ai/llm.py` and the workspace through `backend/src/govhub/workspace/services/agentic_reporting.py`. Azure OpenAI, Gemini and the stub are local-development providers sitting behind the same seam.
- **EHAP** — Elevance Health's sanctioned model gateway (`api.horizon.elevancehealth.com`): an OAuth client-credentials token, then `POST /v2/text/chats`. Selected with `AI_PROVIDER=ehap`. Reachable only from inside the Elevance network.
  _Avoid_: Horizon (the API hostname, not the provider), Bedrock (the runtime behind the gateway, not the thing this app calls).
- **Provider** — which backend the model-gateway seam dispatches to: `stub`, `azure_openai`, `gemini`, or `ehap`. One `AI_PROVIDER` value governs both services.
  _Avoid_: model, backend, engine.
- **Environment-only provider** — a provider selectable solely through `AI_PROVIDER` in the environment and deliberately absent from the in-app settings panel. EHAP is the only one, because its credentials are org-issued rather than user-pasted. See ADR-0001.
- **Mock mode** — `EHAP_MOCK=true`, an explicit local opt-in that serves canned EHAP token and chat responses so the app runs off-network. Off by default: an ordinary run always calls real EHAP.
  _Avoid_: stub — that already names a first-class deterministic provider, and conflating the two hides which one answered.
- **Agency tag** — every phase is `RULE` (deterministic), `LLM` (bounded reasoning via the model gateway), or `HUMAN` (a person decides). See PRD §9 — this is an implementation constraint, not documentation.
- **Provenance** — how an answer arrived (pre-filled from a document, AI-inferred, typed, confirmed). Exact tag taxonomy is still open — see PRD §10.
- **Relevance score** — confidence attached to a pre-filled/AI-derived answer; low relevance warns, and can optionally block, at the confirm gate.
- **Equivalence map** — the table that collapses near-duplicate questions across teams to one canonical ask, so a submitter answers it once.
- **criteria-runner** — the deterministic rule engine (~30 published trigger rules) that decides which teams a submission activates. Never a model.
- **Dispatch gate** — the atomic, idempotent step that fires once a package is complete for every triggered team, so every team's SLA clock starts at the same instant.

## Conventions to establish once code starts

- **Idempotency is not optional**: `api-handler` (idempotent on session id) and `dispatch` (idempotent on submission id) must guarantee no duplicate graph run / no duplicate per-team record on retry, including at-least-once redelivery. Write the test for this before the happy path.
- **One IAM role per Lambda**, scoped to only the table/prefix it touches. Never share a role across `api-handler` / `extraction-svc` / `criteria-runner` / `dispatch`.
- **Every phase writes to the audit trail.** If a change doesn't produce an audit entry, it isn't done.
- **Extraction output is typed**: `extraction-svc` output should validate against a pydantic (or equivalent) model per document type (docx/pptx/pdf) — don't pass raw dicts downstream.
- **Never let an LLM phase skip the HUMAN gate that follows it.** Confirm pre-fills (phase 4) and final verification/seal (phase 7) are hard stops, not advisory.
- **Match `api/openapi.yaml` before writing a handler**, not after. If a new endpoint is needed, update the contract first, in the same change.
- **Respect the 29s integration timeout** by keeping every request short (one interrupt/resume step), not by increasing the timeout as a first resort.

## Explicitly open — confirm before hardening any of these

See PRD §10 in full. Highest-impact ones for early implementation: the provenance tag taxonomy, the DynamoDB key schema (an illustrative pattern exists, not a spec), and per-Lambda IAM policy boundaries. Don't treat any of these as decided just because a plausible value appears in the PRD.

## Commands

No build yet — TBD once the codebase is scaffolded. Fill this in as soon as `package.json` / `pyproject.toml` / equivalent exists, so future sessions don't have to rediscover them:
```
# install:
# test:
# lint:
# run locally:
```
