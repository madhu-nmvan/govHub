# UXified backend and API change report

Date reviewed: 2026-08-15

## Scope

This report compares the requested August 14/15 behavior against both live codebases:

- **UXified:** `/Users/anikaitkadamb/corpo/elevance/UXFile`
- **Standalone original demo:** `/Users/anikaitkadamb/corpo/elevance/demo`

It also uses the following product sources as the controlling requirements:

- `UI Spec Addendum - First Thirty Seconds-08152026 1.docx`
- `GovHub UI Specification-08142026 1.docx`
- `GovHub Wireframes-08142026 1.pptx`
- The August 14 story amendments supplied in chat for SUB-02, SUB-03, SUB-25,
  SUB-27, REV-04, TFL-04, ADM-19 and ADM-22.

Where the amended stories conflict with the earlier specification or demos,
the amended story is treated as authoritative.

## Executive conclusion

Backend and API changes are required.

The two backends contain complementary functionality:

- UXified has the stronger submitter intake engine: LangGraph checkpointing,
  document extraction, deterministic routing, dynamic team questions,
  answer provenance, reviewer decisions and an initial scoring implementation.
- The standalone demo has the stronger organization/work-management layer:
  authenticated sessions, role authorization, server-side submitter portfolios,
  Task Force Lead assignment/actions/reporting, Admin people/team/question/SLA
  configuration, request-level clocks and PostgreSQL-backed reporting.

The standalone demo should **not** replace the UXified backend wholesale. It
uses a different custom handler and JSONB PK/SK storage model, while UXified is
a FastAPI/LangGraph/SQLAlchemy application. The correct merge is to retain
UXified as the workflow/system-of-record backend and port selected service
semantics, endpoint behavior and tests from the demo into UXified models and
routers.

## Status legend

- **Extend UXified:** a meaningful foundation already exists in UXified.
- **Port from demo:** the standalone demo already has useful working behavior,
  but it must be adapted to UXified's architecture.
- **New in both:** neither backend implements the amended requirement.

## Amended-story backend comparison

| Story | UXified now | Standalone demo now | Required backend change | Strategy |
|---|---|---|---|---|
| SUB-02 mandatory Solution Overview | Any uploaded DOCX/PPTX/PDF satisfies a generic document gate. Documents have file format but no business purpose. Seal does not validate the deck. | Contains seeded evidence records, but no live submitter intake/upload enforcement for a Solution Overview deck. | Add an artifact role/category, designate the Solution Overview, validate extraction/readability, and reject final submission when absent. Supporting documents remain optional and separate. | Extend UXified; new validation in both |
| SUB-03 Quality of Submission | Ten-item quality rubric, 0-100 score, threshold and failing items exist. Result is process-memory cached, attachment changes do not invalidate the digest, and Seal/Dispatch do not enforce it. | No Quality of Submission scoring pipeline or persisted score. | Score the final answer-and-attachment package at submission, persist score/breakdown/threshold/rubric version, invalidate on any package change, block below threshold and return failing items. | Extend UXified |
| SUB-25 Risk score | Ten-item weighted rubric and forced-High rule exist, but apply to every request. A separate routing-rule risk tier can conflict with the score. | Request records carry a static risk tier. No rubric evaluation or Responsible AI integration. | Branch by AI involvement. AI requests consume the authoritative Responsible AI tier; non-AI requests use the weighted rubric. Persist one canonical request score/band/source/version and propagate it to SLA and all views. | Extend UXified plus new integration |
| SUB-27 submitter SLA | Team clocks pause for clarifications and expose paused days, but there is no single submitter deadline, submitter clock or reminder scheduler. | Tracks current holder, holding-since and team clarification pauses; reporting attributes clarification days to the submitter. It still has no flat submitter SLA, deadline or escalating timed reminders. | Add one request-level submitter clock, flat allowance, due date, attributed days, reminder stages, overdue state and scheduled notification processing. Shared clarifications must not multiply submitter time across teams. | New in both; reuse demo holder concepts |
| REV-04 two dials | Score endpoint and reusable score schemas exist, but reviewer package does not include them. | Reviewer snapshot has no score objects. | Add persisted Quality and Risk results to reviewer request/package responses, including threshold, breakdown, explanations, source and computed version. | Extend UXified |
| TFL-04 Domain Lead | Only an `on_hold_tfl` state label exists. No TFL role, portfolio or actions. | Full TFL role, assignment, portfolio, detail, transfer, hold/release, cancel, meeting, interventions, notifications and reporting exist. No Domain Lead role. | Port TFL services into UXified, then add Domain Lead as a role over the same read model with note permission only. Backend must deny Hold, Transfer and Cancel for Domain Leads. | Port TFL from demo; Domain Lead new in both |
| ADM-19 risk-band SLA | SLA is embedded statically in trigger rules/team activation records. | Admin can edit Low/Medium/High team SLA tiers, but UI/service language treats them as complexity tiers and they are not connected to UXified submission dispatch. Overall request SLA is still complexity-based. | Create versioned team and request SLA configuration keyed by the canonical Risk band; resolve and snapshot effective values during submission. | Port Admin editor pattern; replace semantics/runtime wiring |
| ADM-22 future design tasks | Old Solution Design document questions remain in the team seed. Enterprise Architecture is generally routed as informed. There is no explicit Final Design Review task. | One seed makes EA informed for architecture visibility; other TFL demo data makes it an approver. No explicit Final Design Review task exists. | Publish a future-state question/config version that removes Solution Design prompts prospectively and add an explicit Enterprise Architecture Final Design Review reviewer task with state, assignment, outcome and audit history. | New in both |

## Required data-model changes in UXified

### 1. Submission/package fields

Add durable fields or related records for:

- submitted timestamp distinct from created/sealed time;
- request type as a queryable field rather than only an answer;
- one-line generated summary and the model/provider/version that created it;
- canonical Quality score and Risk score references;
- canonical Risk band and source (`RESPONSIBLE_AI` or `NON_AI_RUBRIC`);
- current holder and holder-since timestamp;
- request-level due date and SLA configuration/version;
- Task Force group/lead assignment and assignment rule/version;
- submitter SLA start, due date, elapsed/attributed time and reminder stage;
- future-state task records, including Enterprise Architecture Final Design Review.

### 2. Document/evidence fields

Extend `Document` with:

- artifact role such as `SOLUTION_OVERVIEW` or `SUPPORTING`;
- content/checksum digest so attachment changes invalidate scores;
- validation status and validation explanation;
- artifact/config version used for validation;
- optional visibility/access metadata for reviewer downloads.

### 3. Persisted scoring records

Add a score/evaluation record that contains:

- submission ID;
- score type (`QUALITY` or `RISK`);
- numeric score, band and threshold;
- accepted/blocked result;
- per-item credits, weights, points and explanations;
- failing items;
- forced-High reason when applicable;
- rubric/platform source and version;
- complete package digest, computed timestamp and actor/system identity.

The current process-memory score cache in
`UXFile/backend/src/govhub/engine/services/scoring_service.py` is a demo optimization, not a
durable source of truth.

### 4. SLA configuration and ownership records

Add versioned configuration records for:

- team SLA per Low/Medium/High Risk band;
- request-level SLA per Low/Medium/High Risk band;
- flat submitter SLA;
- reminder/escalation thresholds and channels;
- business/calendar-day unit and holiday calendar version.

Add a canonical holder/clock ledger so one interval is attributed to exactly
one request holder. Team pause intervals remain separate from the single
request-level submitter interval.

### 5. Roles, assignments and notes

Add or integrate durable records for:

- users and authenticated sessions;
- roles: Submitter, Reviewer, Task Force Lead, Domain Lead, Administrator,
  Product Owner and Executive as applicable;
- team membership, assignment groups and designated approvers;
- TFL group/lead assignments;
- Domain Lead domain scope;
- reviewer/TFL/Domain Lead notes;
- meeting outcomes and attachment metadata.

### 6. Configuration/versioning

Move mutable configuration out of static JSON/Python into versioned records:

- teams and memberships;
- question sets;
- trigger rules/mappings;
- SLA bands;
- controls links;
- rejection, hold and cancellation reasons;
- task definitions.

UXified already stores a ruleset version on submissions and activations. That
is useful infrastructure, but Admin publish/draft/history and in-flight pinning
still need to be implemented.

### 7. Database migrations

UXified currently uses `create_all` plus a one-column compatibility helper.
This scope requires a real migration system for new tables, constraints,
indexes and data backfills. The migration approach should remain compatible
with the current local SQLite runtime while keeping the schema portable to the
intended deployed database.

## Required API/payload changes

### Submitter and submission APIs

1. **Document upload**
   - Add `artifactRole` to the upload request or a follow-up classification call.
   - Return role, validation state and validation explanation per document.
   - Preserve optional supporting-document uploads.

2. **Final submit operation**
   - Introduce one atomic Submit operation, or an equivalent orchestration over
     Seal/Dispatch, that validates the mandatory deck, evaluates/persists both
     scores, enforces the Quality threshold, freezes versions, assigns the TFL
     and dispatches only after every gate passes.
   - On Quality failure, return the score, visible threshold and failing items.

3. **Scores**
   - Promote `/sessions/{sessionId}/scores` from an internal/excluded endpoint
     to a documented contract.
   - Return persisted results and their source/version, not a transient cache.

4. **Submitter request portfolio**
   - Add `GET /submissions` or a submitter-scoped equivalent.
   - The standalone demo already supplies `/api/submitter/requests`; port its
     server-authoritative portfolio concept.
   - Include title, type, submitted date, request state, current holder,
     waiting-on, request due date, submitter due date and copy/reuse eligibility.

5. **Status**
   - Expand status with request due date, request SLA, current holder, holder
     since, submitter SLA state and each team's due/elapsed/paused values.
   - Implement the agreed post-dispatch withdrawal rule.

### Reviewer APIs

6. **Queue payload**
   - Add generated summary, canonical Risk score/band, claimed-by person,
     elapsed versus allowed SLA, near-due state and request-level due date.

7. **Reviewer request/package payload**
   - Add both persisted score objects and hover explanations.
   - Add downloadable evidence URLs or authorized document tokens.
   - Add complete audit history and note records.

8. **Clarification creation/response**
   - Extend the request body with an optional referenced intake question/answer.
   - Add attachment metadata/upload support for both reviewer question and
     submitter response.
   - Preserve UXified's clarification deduplication and automatic team-clock
     pause/resume behavior.

9. **Notes**
   - Add a dedicated notes endpoint. A rejection note is not a substitute for
     general reviewer, TFL or Domain Lead notes.

### Task Force and Domain Lead APIs

10. Port/adapt the demo's working endpoints for:
    - portfolio;
    - lead/group lookup and assignment preview;
    - request detail;
    - transfer;
    - hold and release;
    - cancel;
    - meeting outcome;
    - interventions: Nudge, Message, Status Request and Escalate;
    - notifications and reporting.

11. Add Domain Lead access to the same portfolio/detail read models and notes.
    Domain Lead authorization must reject Transfer, Hold, Release and Cancel
    even if those endpoints are called directly.

### Admin APIs

12. Port/adapt the demo's working Admin patterns for:
    - users/people;
    - team membership and product/domain ownership;
    - immutable questionnaire versions;
    - team policies/controls;
    - trigger mapping;
    - tiered SLA editing.

13. Extend beyond the demo with:
    - explicit draft/publish workflow for all governed configuration;
    - trigger-rule dependency validation;
    - request-level SLA bands;
    - flat submitter SLA and reminder thresholds;
    - canonical rejection/hold/cancellation reasons;
    - task-definition publishing;
    - in-flight configuration/version pinning.

### Integration and scheduled processing

14. Add a Responsible AI adapter that:
    - accepts a stable request/use-case key;
    - retrieves the authoritative AI tier;
    - validates and maps its response;
    - records source/version/retrieval time;
    - fails safely when the platform is unavailable.

15. Add an SLA reminder scheduler/worker that:
    - finds open submitter-owned intervals;
    - sends staged reminders;
    - records every reminder idempotently;
    - escalates overdue items according to configuration;
    - stops after resolution/closure.

16. Add approved-list adapters/catalog APIs for APM and PRJ/Demand selectors if
    those source systems remain part of the required intake contract.

## Functionality reusable from the standalone demo

The following demo capabilities should be adapted rather than redesigned from
scratch:

- HttpOnly login/logout/session behavior and server-side role checks;
- server-authoritative submitter request listing;
- request holder and holder-since concepts;
- Task Force auto-assignment by primary/additional LOB/BU;
- TFL portfolio/detail/clock projections;
- Hold/Release/Transfer/Cancel/Meeting/Intervention behavior and audit events;
- repeat-rejection alerts;
- Admin users, teams, memberships, policies and questionnaire version history;
- Low/Medium/High SLA configuration UI/API shape;
- role-scoped reporting, allow-listed report plans and local data execution;
- TFL and Admin regression tests.

These must be rewritten against UXified's services and SQLAlchemy models, not
copied with the demo's JSONB table access calls.

## Functionality that must remain from UXified

The merge must preserve UXified's stronger workflow components:

- one LangGraph run/checkpoint per submission;
- adaptive intake and resume behavior;
- document extraction and answer provenance;
- deterministic routing and rule explanations;
- one answer shared across relevant teams;
- question relevance and confirmation workflow;
- current normalized submission, answer, document, activation, ticket,
  clarification and audit records;
- idempotent Seal/Dispatch mechanics;
- clarification deduplication;
- per-team reviewer claiming and decision authorization;
- current non-AI rubric and score breakdown components as a starting point.

## Demo behavior that should not be copied unchanged

- Do not replace UXified with the demo's custom handler/JSONB PK/SK storage.
- Do not keep the demo's static seeded Risk tier as the canonical value.
- Do not keep complexity as the source of SLA bands; ADM-19 now says Risk.
- Do not treat the demo's EA `INFORMED` package as satisfying Final Design
  Review; ADM-22 requires an explicit reviewer-side task.
- Do not expose Administrator as an all-powerful operational substitute for
  TFL/Domain Lead roles.
- Do not add the demo-only Decision Owner persona automatically; the amended
  role model should be confirmed before importing persona-specific behavior.
- Do not copy static evidence or seeded portfolio records into UXified.

## Reporting and analytics backend work

The standalone demo already contains useful TFL/Admin reporting and a safe
pattern where the model selects an allow-listed report plan while GovHub
executes it locally. Port that pattern for:

- TFL workload and aging;
- current-holder attribution;
- overdue and near-SLA reviews;
- repeat rejections;
- requests waiting on submitters;
- team SLA performance;
- product/adoption reporting;
- executive inventory and trend views.

Product Owner and Executive roles/datasets remain new work in both codebases.

## Security and authorization changes

UXified currently trusts `X-GovHub-Actor`; the original demo has stronger
HttpOnly sessions and backend-enforced role boundaries. At minimum, the merged
backend needs enforceable permissions for Reviewer, TFL, Domain Lead and Admin
actions. Hiding a button is not authorization.

For a production path, add or preserve an identity-provider adapter while
keeping the local demo credentials available only in the local profile.

## Required migrations and automated tests

Add migrations and regression coverage for:

- mandatory Solution Overview enforcement;
- attachment-triggered score invalidation;
- Quality threshold blocking and failing-item responses;
- AI/non-AI Risk branching;
- Responsible AI response mapping/failure handling;
- forced-High non-AI Risk behavior;
- Risk-band SLA selection and version pinning;
- single submitter-time attribution across multiple affected teams;
- reminder idempotency and escalation timing;
- team clock pause/resume balance preservation;
- scores in reviewer packages;
- TFL assignment, Hold, Release, Transfer, Cancel and audit behavior;
- Domain Lead read/note permission and prohibited actions;
- future-state removal of Solution Design prompts;
- Enterprise Architecture Final Design Review task lifecycle;
- server-side submitter portfolio and due-date fields;
- configuration draft/publish/history and in-flight version pinning.

## Recommended implementation sequence

1. Add real migrations and the canonical persisted score, artifact-role, Risk,
   SLA, holder and task models.
2. Implement mandatory Solution Overview validation and atomic score-enforced
   submission.
3. Implement AI/non-AI Risk branching and the Responsible AI adapter.
4. Implement Admin Risk-band/request/submitter SLA configuration.
5. Implement the submitter holder clock, due date and reminder worker.
6. Expand submitter portfolio/status and reviewer package APIs.
7. Port TFL assignment/actions/reporting from the standalone demo.
8. Add the Domain Lead role and note-only authorization.
9. Publish the ADM-22 future-state question/task version.
10. Port/extend Admin configuration and add Product Owner/Executive reporting.

## Final determination

Yes: there are substantial backend and API payload changes.

The best path is a selective merge:

- **Keep and extend UXified** for intake, routing, extraction, scoring and
  reviewer workflow.
- **Port from the standalone demo** for authentication, submitter portfolios,
  TFL, Admin and reporting.
- **Build new in UXified** for the mandatory Solution Overview contract,
  persisted score enforcement, Responsible AI Risk integration, canonical
  submitter SLA/reminders, Domain Lead permissions and Final Design Review.
