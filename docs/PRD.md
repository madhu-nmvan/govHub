# PRD — Agentic Governance Hub · Submitter Flow

| | |
|---|---|
| **Status** | Draft — for dev kickoff |
| **Source of truth (architecture)** | `Submitter_Flow_AWS_Reference_Architecture.html` (L3, v1.0) — this PRD is derived from it; where the two disagree, the diagram wins until this doc is updated |
| **Scope** | Submitter persona only. Reviewer, Task Force Lead, and Admin are separate flows/PRDs and are referenced here only where the Submitter flow hands off to them |
| **Owner** | TBD |
| **Version** | 0.1 |

---

## 1. Overview

The Submitter flow is the intake front-end of the Agentic Governance Hub: **one graph run per submission**, checkpointed at every human interrupt. A Submitter raises a request, answers an adaptive interview, gets routed to the governance team(s) whose rules the request triggers, answers any team-specific follow-ups once (not once per team), and seals a package that dispatches to every triggered team simultaneously so every team's SLA clock starts at the same moment.

The architecture is agentic by design: the interview isn't a static form, it's a single **LangGraph run on Amazon Bedrock AgentCore Runtime** that pauses (interrupts) whenever it needs a human, and resumes from exactly that point — including hours or days later, including for a post-dispatch clarification a reviewer raises mid-review. A draft is a live checkpoint, not a saved form.

## 2. Goals

- Let a Submitter raise a governance request without knowing in advance which teams it will trigger.
- Ask every question at most once, even when multiple teams' question sets overlap.
- Make every pre-filled answer traceable to where it came from and how confident the system is in it, with a human gate before anything counts.
- Start every triggered team's SLA clock at the same instant, from one atomic dispatch.
- Let a reviewer's mid-review clarification reach the Submitter without opening a second, disconnected conversation.

## 3. Non-goals (this flow)

- Reviewer's approve/reject/condition UI and decision logic — separate flow.
- Task Force Lead's portfolio, SLA/RAG, and escalation views — separate flow.
- Admin's question-bank/rule/threshold authoring — separate flow. This flow only *reads* the published output of that one (S3 Knowledge Base).
- Anything not in the source architecture diagram is out of scope for v1 unless explicitly listed as "committed v1" below.

## 4. Actors

| Actor | Role here |
|---|---|
| **Submitter** | Primary user. Okta SSO, MFA, RBAC. Raises, answers, confirms, seals, and later answers clarifications on their own submissions. |
| **api-handler** (Lambda) | Starts or resumes exactly one graph run per session. Idempotent on session id. |
| **EHAP (Amazon Bedrock — Claude)** | The sole sanctioned AI path. ESG-approved models only. Every model call, in every phase, goes through it — there is no direct third-party LLM call anywhere in this flow. |
| **Reviewer** (downstream) | Approves/rejects/conditions per team; can raise a post-dispatch clarification that resumes this same graph run. |

## 5. User journey

### Round 1 — Intake

| # | Phase | Agency | What happens |
|---|---|---|---|
| 1 | Session init | **RULE** | Runtime + identity resolved. First durable checkpoint written. |
| 2 | Evidence intake | **LLM** | `extraction-svc` — one parallel run per uploaded document (docx / pptx / pdf → pydantic). Pre-fills carry **provenance** and a **relevance score**, not just a value. |
| 3 | Round 1 — case interview | **LLM** | Adaptive loop: graph interrupts, human answers, graph resumes. Asks only the gaps extraction didn't already fill. |
| 4 | **Gate** — Confirm pre-fills | **HUMAN** | Nothing counts unconfirmed. A low-relevance pre-fill warns; blocking is a configurable option. |

*Same graph run continues directly into team routing — no new session, no re-auth.*

### Round 2 — Team-specific

| # | Phase | Agency | What happens |
|---|---|---|---|
| 5 | Team detection & routing | **RULE** | `criteria-runner` evaluates ~30 trigger rules **once** → teams, risk tier, SLA. Deterministic — never a model guess. |
| 6 | Round 2 — team questions | **LLM** | Every triggered team's question set is unioned, deduped via the **equivalence map**, and pre-filled. Each question is asked **once**, and its answer counts for every team that asked it. |
| 7 | Final verification | **HUMAN** | Provenance diff + relevance flags surfaced. Submitter seals the package — an explicit act, not an implicit timeout. |
| 8 | **Gate** — Emit & dispatch | **RULE** | Ticket + one record per triggered team, created idempotently. Dispatch gate: only fires once **every** triggered team's package is complete — all teams start together, same instant. |

### Post-dispatch clarification — committed v1

Async, any time during review. Resumes the **same graph run** from its checkpoint — not a new session, not a second conversation.

| Step | Agency | What happens |
|---|---|---|
| Reviewer asks | **RULE** | Deduped across teams before it reaches the Submitter — one ask, even if two teams both had the question. Status → *Clarification requested*. |
| Same conversation resumes | **LLM** | From checkpoint. Same chat surface the Submitter already used — no new session. |
| Answer cascades | **LLM** | Relevance-scored exactly like any typed answer, and cascades to **every** package that asked it. Outcome recorded to the audit trail. |
| Teams notified | **RULE** | Every asking team sees the update. Status → *In Review*. Repeats as needed. |

### 9 · Decision & close — per team

**HUMAN.** Any one reviewer approves for their team; rationale is recorded to the append-only audit trail. Submitter is notified — *My Requests* shows Approved / Rejected / Conditions, per team. The graph run completes; its checkpoint is retained for audit, not discarded.

## 6. Functional requirements (user stories)

1. **As a Submitter**, I want to upload supporting documents and have the system pre-fill what it can from them, so I don't retype information that already exists.
   *Given* a document is uploaded, *when* extraction completes, *then* each extracted answer carries a provenance tag and a relevance score, and none of it counts toward the record until I confirm it (phase 4).

2. **As a Submitter**, I want the interview to only ask me what wasn't already answered, so a long document doesn't turn into a long form anyway.
   *Given* extraction has pre-filled N of M questions, *when* Round 1 runs, *then* only the remaining gaps are asked.

3. **As a Submitter**, I want to be routed to the right team(s) automatically based on my answers, not have to know the governance structure myself.
   *Given* my Round 1 answers, *when* team detection runs, *then* `criteria-runner` evaluates the current published trigger-rule set exactly once and returns the triggered teams, each team's risk tier, and its SLA — deterministically, with no model involved in this decision.

4. **As a Submitter**, I want to answer each team-specific question once even if two teams ask a version of the same thing, so I'm not repeating myself.
   *Given* two or more triggered teams' question sets overlap, *when* Round 2 is built, *then* the equivalence map collapses them to one ask, and my one answer is recorded against every team that asked it.

5. **As a Submitter**, I want to see and correct anything the system inferred before it becomes part of my record, so an AI guess never silently becomes fact.
   *Given* any pre-filled or AI-derived answer, *when* I reach the confirm/verification gates, *then* I can see its provenance and relevance, and edit or reject it before it's sealed.

6. **As a Submitter**, I want every triggered team to start reviewing at the same time, so no team gets a head start or a late start because of how my package happened to complete.
   *Given* a sealed package with N triggered teams, *when* dispatch fires, *then* it fires exactly once, atomically, for all N teams together, and retrying the dispatch call never creates duplicate per-team records.

7. **As a Submitter**, I want to answer a reviewer's follow-up question in the same place I did the original interview, so I don't have to find a separate thread.
   *Given* a reviewer raises a clarification post-dispatch, *when* I open it, *then* it resumes the same graph run from its checkpoint in the same chat surface, and my answer cascades to every package that asked the underlying question.

8. **As a Submitter**, I want to see the final decision per team with the reasoning on record, so I know why, not just what.
   *Given* a reviewer decision, *when* it's recorded, *then* the rationale is written to the append-only audit trail and my *My Requests* view reflects Approved / Rejected / Conditions for that team.

## 7. Data & provenance

- **System of record**: one DynamoDB table — answers + provenance + relevance, the audit trail, and graph checkpoints all live here. No second copy of the case data exists elsewhere in this flow.
- **Knowledge base**: S3 — team question banks + criteria, versioned, **published versions only** (never draft). This is the same store the Admin flow's config-publish capability writes to; this flow only ever reads the currently published version.
- **Provenance**: every answer must be traceable to how it arrived. *(The source diagram states pre-fills "carry provenance + relevance score" without naming the exact tag set — candidate taxonomy for confirmation: `user-stated` / `doc-extracted` / `ai-inferred` / `confirmed`. **OPEN — CONFIRM** before implementation.)*
- **Illustrative single-table key pattern** *(stated as illustrative, not confirmed, in the source design — a starting point, not a spec)*:
  - `PK = SUBMISSION#<id>`
  - `SK = META | ANSWER#<qid> | CHECKPOINT#<ts> | AUDIT#<ts>`
  - S3 evidence prefix: `evidence/<submission_id>/<filename>`

## 8. Non-functional requirements

- **Timeout safety**: API Gateway's default integration timeout is 29s. Every human interrupt is a discrete request/response — the graph pauses and returns immediately rather than holding a connection open, so a human taking minutes (or longer) to answer never sits inside that window.
- **Idempotency**: `api-handler` is idempotent on session id (a retry never starts a duplicate graph run); dispatch is idempotent on submission id (a retry never creates duplicate per-team records).
- **Auth**: Okta-issued JWT, validated by a Lambda Authorizer at API Gateway (Private REST APIs have no native JWT authorizer — this is the only mechanism AWS supports for this setup).
- **IAM**: `api-handler`, `extraction-svc`, `criteria-runner`, and `dispatch` should each run under their own least-privilege execution role scoped to only the table/prefix they touch — no shared role. *(Exact policy boundaries: **OPEN — CONFIRM**, not defined in the source design.)*
- **Availability**: only Private Subnet A is defined in the source. Production would typically mirror `api-handler` and VPC endpoints into a second AZ for HA. **OPEN — CONFIRM**, the source design doesn't specify one.
- **Observability**: every phase traced in Langfuse (prompts + evals); one CloudWatch correlation ID per request, threaded end to end.
- **Model governance**: every model call, in every phase, must go through EHAP (Bedrock, ESG-approved models only) — never a direct third-party LLM call.

## 9. Agency discipline (applies to every requirement above)

Every phase in this flow is explicitly tagged one of three ways, and that tag is a constraint on implementation, not documentation flavor:

- **RULE** — deterministic code. Same input, same output, every time. (Session init, team detection & routing, emit & dispatch, reviewer-ask dedup, team notification.)
- **LLM** — reasoning, bounded and non-deterministic, always through EHAP. (Evidence intake, Round 1/2 interview, clarification conversation and cascade.)
- **HUMAN** — a person decides. Nothing here is inferred by the agent. (Confirm pre-fills, final verification/seal, per-team decision.)

A phase must never silently move from one column to another during implementation — e.g., an LLM step must never be allowed to skip the HUMAN confirm gate that follows it.

## 10. Open questions (carried from the source design's own "OPEN" flags)

1. Exact provenance tag taxonomy for answers.
2. Exact IAM policy boundaries per Lambda role.
3. Exact DynamoDB key schema (the illustrative pattern above needs sign-off or replacement).
4. Second-AZ / HA posture for Private Subnet A.
5. Whether the confirm-gate "block if enabled" behavior is a global flag or configurable per question/team (ties to the Admin flow's per-risk-tier relevance floor — likely the same value, needs confirming).

## 11. Success metrics (proposed — not in source design, needs sign-off)

- % of Round 1/2 questions answered by pre-fill (extraction or equivalence-cascade) vs. typed fresh.
- Median time from session start to sealed package.
- Dispatch duplication incidents: target 0 (idempotency guarantee).
- % of dispatches where every triggered team's SLA clock starts within the same second.
- Post-dispatch clarification round-trip time (ask → cascaded answer → teams notified).
