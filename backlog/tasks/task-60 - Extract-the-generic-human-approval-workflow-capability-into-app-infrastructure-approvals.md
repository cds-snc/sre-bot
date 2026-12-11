---
id: TASK-60
title: >-
  Extract the generic human-approval workflow engine into the
  app/capabilities/approvals/ capability
status: To Do
assignee: []
created_date: 2026-07-28 14:33
updated_date: '2026-12-11T21:16:00Z'
labels:
  - infrastructure
  - phase-4
  - approvals
  - plugin-architecture
milestone: m-7
dependencies:
  - TASK-27
  - TASK-58
  - TASK-106
  - TASK-108
  - TASK-109
  - TASK-110
  - TASK-113
  - TASK-114.2
references:
  - decisions/approvals.md
  - https://github.com/cds-snc/sre-bot/issues/1368
  - decisions/plugin-architecture.md
priority: high
ordinal: 90000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
ON HOLD, rescoped 2026-09-24 (decisions/plugin-architecture.md Migration: 'hold TASK-60 and rescope it to capabilities/approvals/'). The approval engine is a capability at app/capabilities/approvals/, not app/infrastructure/approvals/. It is a domain-agnostic engine that features extend, not hosting code (decisions/approvals.md). The hold is encoded as dependencies: contracts (TASK-106), the records contract (TASK-108), the service registry (TASK-109), entry-point loading (TASK-110), the extension-point phase (TASK-113, which lands in this series as its first consumer), the package generator (TASK-114), the coordination contract (TASK-58) and the records redesign (TASK-27).

Target shape (decisions/approvals.md):
- api.py exposes start, submit_decision, get_state and cancel, plus their domain types; everything else is private.
- hookspecs.py is the extension point. Each workflow type registers one ApprovalPolicy (pure, deterministic, no I/O) and one EffectHandler (idempotent, keyed by request id), collected once at startup.
- The engine persists through the records contract resolved from the registry and never imports infrastructure. Once-only transitions go through the coordination contract. Cross-package continuation arrives over the queue contract (TASK-34), never an in-process event.

The original description follows for context; where it names app/infrastructure/approvals/ or an ApprovalWorkflowService provider import, the target above wins.

Aligns with decisions/approvals.md. Extract the domain-agnostic human-approval workflow machinery out of app/packages/access/request into a shared capability at app/infrastructure/approvals/, behind an ApprovalWorkflowService Protocol with an in-memory fake (Path A per layers.md / cloud-portability.md). This is the enabling change for every future approval workflow (access grants, SaaS subscription requests, AI gateway API keys) and must not embed any access-specific policy.

Desired end state:
1. app/infrastructure/approvals/ owns the generic engine: the state machine (pending_approval -> approved -> completed, plus rejected / cancelled / expired / failed and failed -> retry), N-of-M approval thresholds, separation-of-duties enforcement, immutable audit trail, and TTL/expiry.
2. ApprovalWorkflowService Protocol is capability-shaped (submit / approve / reject / cancel / advance / query), with an in-memory fake exercised by the test suite and a DynamoDB-backed implementation via RecordStore (TASK-27).
3. Automatic once-only transitions ride the conditional-write / ConditionalWriteStore primitive (TASK-58) so parallel replicas (desired_count=2) never double-advance.
4. Cross-package effect steps are handed off over the outbox / QueueService (TASK-34), never executed inline.
5. Features inject their own ApprovalPolicy (who must approve, thresholds, SoD) and EffectHandler (what to do once approved) strategies; the engine holds no domain logic.
6. ApprovalsSettings is a partitioned settings slice owned by the capability; the service receives only its slice.

Behavior-preserving for the existing access-request flow. The task-planner agent must assess whether this ships as one PR or is decomposed into safe incremental subtasks that keep access/request working throughout the migration.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 app/capabilities/approvals/ owns the generic engine (state machine, N-of-M thresholds, separation of duties, per-transition audit, expiry) with no access-specific logic; its README states the classification and feature consumers
- [ ] #2 api.py exposes start, submit_decision, get_state and cancel with their domain types; an in-memory fake of the approval store is exercised by tests, and the store persists through the records contract resolved from the registry
- [ ] #3 Once-only automatic transitions use the coordination contract (ConditionalWriteStore), so parallel replicas never double-advance (test: two concurrent threshold-meeting approvals produce one effect)
- [ ] #4 Cross-package effect continuations are handed off over the queue contract, never executed inline and never through an in-process event
- [ ] #5 Features register ApprovalPolicy and EffectHandler strategies through app/capabilities/approvals/hookspecs.py, collected once at startup; a boot test fails when a workflow type lacks either
- [ ] #6 ApprovalsSettings is a partitioned settings slice at capabilities/approvals/settings.py; the service receives only its slice
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Existing access-request flow behavior is preserved end to end with tests green
- [ ] #2 PR references decisions/approvals.md
<!-- DOD:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
## Readiness (verified in code, 2026-12-11)

Implemented, usable now:
- Records contract: `RecordStore` in app/contracts/records/store.py:277 with `put_if_not_exists`, typed `query`, and an atomic single-item `update(..., expected=...)` guard (store.py:341). TASK-27.1 to 27.5 are all Done; only the TASK-27 coordinator record is still open. Fake: `InMemoryRecordStore` (app/infrastructure/records/in_memory.py).
- Coordination contract: `ConditionalWriteStore` claim/complete/release with ownership tokens (app/contracts/coordination/store.py:43) and its idempotency and lease facades (TASK-58, 58.2 Done).
- Extension points: `ExtensionPoint`/`ExtensionPointContext` (app/contracts/plugins/extension_points.py), `register_extension_points` hookspec (app/contracts/plugins/hookspecs.py:126). Precedent: capabilities/webhooks/plugin.py:73 and service.py:195.
- Guarded-transition precedent: webhooks inbox advances state with `RecordStore.update(expected={"state": ..., "owner": ...})` (capabilities/webhooks/store.py:591).
- Actor identity: `ActorReference(kind, issuer, subject, display_email)` (app/contracts/security/actor.py).
- Package generator: `make new-package ARGS="capability approvals ..."` (app/bin/new_package.py).

Planned only (no code):
- TASK-34 queue contract and outbox: no Protocol, implementation or fake exists under app/contracts or app/infrastructure.
- TASK-83.2 (atomic conditional write across several items): To Do.
- TASK-83.4 people capability and person ids: To Do. There is no `app/capabilities/people/` and no person id on `ActorReference`.

Blockers and decisions needed:
- B1 (AC #4): the queue contract does not exist. Proposal: move AC #4 to TASK-61, the first real cross-package continuation (the Access Sync result). TASK-60 instead exposes an engine operation that records an effect outcome, so the queue consumer added later only calls `api.py`.
- B2 (audit atomicity): a transition and its audit entry are two items, and the records contract has no multi-item atomic write until TASK-83.2. Proposal: guarded update of the request item first, then the audit item written with `put_if_not_exists`, keyed by the version it records. That write is idempotent and a gap is detectable by version. Alternative: make slice 60.3 depend on TASK-83.2.
- B3 (canonical person): self-approval prevention compares a `PersonKey` through a `PersonKeyResolver` port. The interim resolver keys on the normalised IdP-asserted email when present, which people-and-accounts.md Migration tolerates until requests carry person ids, and otherwise on `ActorReference.identity`. The people capability (TASK-83.x) replaces it with person ids after following `merged_into`, with no change to the engine.
- B4 (TASK-27 dependency): its remaining work is done. Close the TASK-27 coordinator or drop it from TASK-60's dependencies.
- B5 (storage): a new `sre_bot_approvals` table (PK/SK plus a `by_expiry` index), not reuse of `sre_bot_access_requests`; TASK-61 owns any data move.

## Size gate

Whole task: about 900 production LOC across about 18 files plus Terraform, so two subsystems. It fails the gate and ships as five slices. Each slice is deployable alone and leaves access behaviour unchanged; nothing in app/packages or app/modules changes.

- 60.1 Engine core and extension point: pure domain, strategies, boot validation, settings. No persistence. AC #5, AC #6, and the rules part of AC #1.
- 60.2 Terraform: `sre_bot_approvals` table and its IAM index grant. Infrastructure only, no app code.
- 60.3 Store and operations: the single-partition aggregate over `RecordStore`, `start`/`submit_decision`/`get_state`/`cancel`, guarded transitions, an idempotent once-only effect, and per-transition audit. AC #2, AC #3, the audit part of AC #1. Depends on 60.1 and 60.2 (B2).
- 60.4 Expiry sweep: a Tier-2 leased background job that moves stale `pending_approval` requests to `expired` through the same guard. The expiry part of AC #1. Depends on 60.3.
- 60.5 Queue continuation (AC #4): blocked on TASK-34; see B1.

## Slice 60.1 in detail

Generate with `cd app && uv run python bin/new_package.py capability approvals --classification generic --hookspecs --settings` (area: shared). Then:

New files (app/capabilities/approvals/):
1. `__init__.py`: docstring only (generated).
2. `README.md`: Classification generic. Feature consumers: access.request (TASK-61), saas_subscriptions (TASK-62), ai_keys (TASK-63), and a future GitHub containment feature.
3. `domain.py`: frozen dataclasses and enums. `ApprovalStatus` (pending_approval, approved, completed, rejected, cancelled, expired, failed), `ApprovalRequest` (opaque feature-owned context, requester, expiry, version), `ApprovalDecision`, `PolicyVerdict`, `TransitionRecord`, `PersonKey`. Pure functions: the allowed-transition table including failed→approved retry, N-of-M counting (one vote per `PersonKey`, requester excluded), rejection handling, and `is_expired(request, now)`.
4. `api.py`: public surface. Re-exports the domain types; Protocols `ApprovalPolicy` (async, pure, deterministic), `EffectHandler` (async, idempotent and keyed by request id), `PersonKeyResolver`; frozen `ApprovalWorkflow` (workflow type, policy, effect handler).
5. `hookspecs.py`: `ApprovalsSpecs.register_approval_workflows() -> Sequence[ApprovalWorkflow]`.
6. `extensions.py`: `initialize_workflows(context) -> ApprovalWorkflows`, an immutable mapping by workflow type. Boot fails naming the type when the policy or effect handler is missing or does not satisfy its Protocol, when a type is registered twice, or when a type is outside the contributing plugin's namespace. With no contributions it returns an empty mapping.
7. `identity.py`: the interim `PersonKeyResolver` described in B3.
8. `plugin.py`: `register_requirements() -> []`; `register_extension_points` declares `ExtensionPoint(specs=ApprovalsSpecs, provides=ApprovalWorkflows, initialize=initialize_workflows)`.
9. `settings.py`: `ApprovalsSettings` for the `[approvals]` table: `table_name` (default `sre_bot_approvals`) plus a getter. Per-workflow thresholds and TTL stay in the features' settings.

Changed files:
10. `app/pyproject.toml`: entry point `approvals = "capabilities.approvals.plugin"`; add it to the import-linter capability contracts (the plugin list near line 472 and the public-module list), with `api` and `hookspecs` as the only public modules.
11. `app/config/base.toml`: `[plugins.shared] approvals = true`. The capability is harmless with no workflows.

Tests (app/tests/unit/capabilities/approvals/):
- `test_approvals_request_transition.py`: allowed and forbidden transitions, terminal states, the failed→approved retry.
- `test_approvals_threshold_evaluate.py`: N-of-M met and unmet; a rejection; duplicate votes from one person count once; the requester's own approval is refused when two different accounts resolve to one `PersonKey`; a sample policy returns the same verdict twice.
- `test_approvals_request_expire.py`: expiry before, at and after the deadline.
- `test_approvals_person_key_resolve.py`: the same email under Slack and Backstage issuers maps to one key, case-insensitively; with no email the key falls back to account identity.
- `test_approvals_workflow_register.py`: startup collection through the extension-point context; a valid workflow is registered; missing policy, missing handler, duplicate type and foreign namespace each fail boot naming the type; no contributions gives an empty registry.

Rollback: revert the PR, or set `PLUGINS__SHARED='{"approvals": false}'`. There are no tables, data or consumers.

## Slices 60.2 to 60.5 (summary; each is planned in full when started)

- 60.2: `terraform/dynamodb.tf` (table with PK/SK and the `by_expiry` GSI), `terraform/iam.tf` (index ARN). Rollback: the table holds no data until 60.3 is consumed; `terraform destroy` the resource.
- 60.3: `store.py`, `service.py`, `providers.py`, and `api.py` gains the `Approvals` Protocol and `build_approvals(services)`. The effect runs under an idempotency claim keyed by request id and attempt. Tests: `test_approvals_request_start.py`, `test_approvals_decision_submit.py` (including `asyncio.gather` of two threshold-meeting approvals producing one effect), `test_approvals_request_cancel.py`, `test_approvals_effect_apply.py` (a re-run applies once; a failure followed by a retry), `test_approvals_audit_record.py`, all over `InMemoryRecordStore` and the in-memory conditional-write fake. Rollback: revert; no consumers.
- 60.4: `entrypoints/jobs.py` and a `register_background_jobs` hookimpl. Test: `test_approvals_request_sweep.py`. Rollback: revert the hookimpl.
- 60.5: after TASK-34, or moved to TASK-61 (B1).

## AC traceability

- AC #1: 60.1 (rules, README), 60.3 (audit), 60.4 (expiry).
- AC #2: 60.3.
- AC #3: 60.3, through the concurrency test.
- AC #4: 60.5 or TASK-61 (B1).
- AC #5: 60.1, through `test_approvals_workflow_register.py`.
- AC #6: 60.1, `settings.py`.
- DoD #1: no file under app/packages or app/modules changes; the existing access tests stay green.
- DoD #2: each PR references decisions/approvals.md.

## Dependencies

ADRs: approvals.md, plugins.md, plugin-architecture.md, feature-packages.md, people-and-accounts.md (separation of duties), reliability.md, dependency-injection.md. Tasks: TASK-113, TASK-58, TASK-108 and TASK-109 (all Done); TASK-34 (AC #4 only); TASK-83.2 (optional, B2); TASK-83.x (later replacement of the B3 resolver).

## Verification

```
cd app && uv run ruff check .
cd app && uv run pytest tests/unit/capabilities/approvals
cd app && uv run python -m bin.check_package_shape && uv run python -m bin.check_fake_coverage && uv run lint-imports
cd app && uv run mypy . --exclude '(?:^|/)\.venv(?:/|$)'
cd app && uv run pytest tests --ignore=tests/smoke
```
<!-- SECTION:PLAN:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-09T21:11:00Z

---

2026-12-09 (people-and-accounts.md review, authorization.md cascade): the engine's separation-of-duties check (approver never the requester) compares person ids after following merged_into once TASK-83 gives requests a person id; until then email comparison is tolerated (people-and-accounts.md Migration). A test should refuse two actors that resolve to one person whatever email or account each used.

---
<!-- COMMENTS:END -->
