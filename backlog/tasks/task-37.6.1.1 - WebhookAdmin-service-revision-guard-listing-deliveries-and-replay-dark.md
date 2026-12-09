---
id: TASK-37.6.1.1
title: 'WebhookAdmin service: revision guard, listing, deliveries and replay (dark)'
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-09T00:06:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-131.1
  - TASK-28.5
  - TASK-122
  - TASK-37.6.1.4
parent_task_id: TASK-37.6.1
priority: high
ordinal: 572000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 1 of TASK-37.6.1 (plan v2, human-approved 2026-12-07), row 22.6e.

Scope:
- WebhookAdmin in service.py: get, list, update (PATCH with a field mask: owner, name, protocol, sender_kinds, topic_arns), disable and enable (write state), deliveries and replay; every write and refusal audited (TASK-122 capability, TASK-191.1 shape).
- revision: 1 on create, absent read as 0, bumped by every writer of an admin-visible attribute; writes guarded on it; a per-call last_write_id resolves a retried write that finds its own change. TASK-37.8 adopts it as the version.
- Listing: read_all under [webhooks] max_instances, sorted by instance_ref, paged in memory with an opaque token (cloud-portability.md contract 4 exception); records read tolerantly; never the URL token.
- Observations (observed_*) are a separate read, outside the revision.
- Deliveries: by_instance newest first, [webhooks] admin_deliveries_default 50 and admin_deliveries_max 200; fields: opaque URL-safe item id, received_at, item kind, state, outcome code, attempts; last_error becomes a StrEnum read tolerantly.
- Replay: dead or render_failed to retry, key built from the path, attempts reset, expires_at extended, targets and steps kept.
- Legacy readers prefer state: done by TASK-37.6.1.4 (row 22.6e.1), which this slice waits on. The legacy route and list prefer state; the legacy toggle writes the authoritative attribute (state when the record holds it, otherwise active), bumps revision and is guarded on the value it read; the instance upgrade job bumps revision. This slice builds on that and does not change it.
- The capability layers import contract (first capability-to-capability import).

Production: dark (no caller writes state until TASK-37.6.1.2). Revert: one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 WebhookAdmin is the only writer of instances outside the tolerated transitional writers, and every write is guarded on revision (test + grep)
- [ ] #2 A PATCH writes only its masked fields, refuses an unregistered kind, a handler kind on an unsigned protocol and an update leaving the record unclaimed without an owner (tests)
- [ ] #3 A lost guard is a refusal unless the record carries the call's last_write_id (test)
- [ ] #4 The listing pages with an opaque token, reads malformed records tolerantly and never returns the URL token (tests)
- [ ] #5 Deliveries list item id, received_at, item kind, state, outcome code and attempts, newest first, never a payload (test)
- [ ] #6 Replaying a dead or render_failed item resets its attempts, extends expires_at and keeps its recorded steps and finished targets; another instance's item cannot be addressed (tests)
- [ ] #7 Every write and refusal emits one audit event with the TASK-191.1 fields (test)
- [ ] #8 An unknown state, auth_tier or protocol is never defaulted: the record is listed as unreadable and every write to it is refused and audited (test)
- [ ] #9 An owner is a team identifier that is not a person and a team conversation; an email or a user entity reference is refused (test)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
## Plan v1 (2026-12-08, human-approved, Q1-Q5 as revised after the program-scope assessment)

Row 22.6e.2, dark: no caller until TASK-37.6.1.2. Plan v2 of TASK-37.6.1 (R6-R12) holds the design; this plan fixes it against the code. Q1 split the legacy readers (former AC #8) into TASK-37.6.1.4 (row 22.6e.1), which this task waits on.

### Decisions
- Q3 Admin read model. `InstanceRecord` (frozen, domain/admin.py) is read from any item with instance_ref, protocol optional (None: a legacy, unprovisioned instance), so the admin sees and can disable legacy instances (R3). Items without instance_ref are skipped and counted. A malformed optional attribute (name, owner, sender_kinds, topic_arns) is dropped and logged once (cloud-portability.md contract 4). An unknown state, auth_tier or protocol is never defaulted: the record is listed with `unreadable` and every write is refused (PERMANENT_ERROR INVALID_STATE, audited); tolerance applies to structure, not to the values a reader acts on (Fowler, Tolerant Reader). The record never holds the URL token or last_write_id. A PATCH may set protocol on a legacy record; TASK-37.4.2.2's assignment, guarded on an absent protocol, then skips it.
- Q4 Owner. webhooks.md 5b already defines owner = team + contact. `team` is a non-blank identifier (at most 100 characters) refused when it names a person (an `@`, or a `user:` entity reference); it is re-keyed onto the catalogue identifier once TASK-165.1 or TASK-165.6 (doc-15 D33) provides one. `contact` is a team conversation reference (system, tenant, conversation_id), checked against ConfiguredSystems as destinations are; never an email. A group mailbox waits for a directory check (TASK-131.2 could add it). No stored record holds an owner, so nothing migrates. Practice: Backstage spec.owner is a group entity reference; Cortex recommends team owners with a Slack channel.
- Q5 `AuditCaller` (capabilities/audit, exported by its api.py): actor (ActorReference), surface, source_address. request_id stays out: the audit store reads the bound contextvars request_id (capabilities/audit/store.py). WebhookAdmin methods take it first. Lane A's TASK-165.2 reuses it. Practice: Backstage's AuditorService takes the request and derives the actor from its credentials; this is the transport-neutral equivalent for api, chat and job.

### Files
- domain/admin.py (new, pure): InstanceRecord; InstancePatch with a field mask (owner, name, protocol, sender_kinds, topic_arns) and its checks (kinds registered and at most max_kinds_per_instance; a handler kind refused on an unsigned protocol; topic_arns only on aws_sns; a patch leaving the record unclaimed refused without an owner); the opaque page token (url-safe base64 of a versioned JSON of the last instance_ref); DeliveryView.
- domain/inbox.py: `DeliveryOutcome` StrEnum over the seven values the processor writes (transient, attempts, instance_not_found, instance_disabled, permanent, unmatched, render_failed); service.py's writers use it; the reader is tolerant (unknown: None, logged).
- service.py: `WebhookAdmin` (webhooks.md layout).
  - get, list(page_size, page_token), deliveries(ref, limit), observations(ref).
  - update(caller, ref, patch, if_match), disable and enable(caller, ref, if_match=None), replay(caller, ref, item_id).
  - Every write: read, check, then `SET <fields>, revision = r+1, last_write_id = <uuid4 per call>` guarded on revision = r (absent: None). A lost guard re-reads; this call's last_write_id means applied (2xx), otherwise PRECONDITION_FAILED. A mismatched If-Match is PRECONDITION_FAILED; update without one is PRECONDITION_REQUIRED (in the service, so every binding gets it). Disable or enable on an instance already in that state is a success with no write and no audit record.
- Audit: one AuditEvent per applied write and per refusal of an audited action (never a 403). Actions webhooks.instance.update, .disable, .enable, webhooks.delivery.replay; target kind webhook_instance, id instance_ref, revision the new one (the read one on a refusal); reason capped by [audit] reason_max_chars. A failed audit write is logged at ERROR and never undoes the change.
- Listing: read_all(max_items=[webhooks] max_instances), InstanceRecord, sorted by instance_ref, paged after the token's ref; page_size default [webhooks] admin_page_size_default 50, at most admin_page_size_max 200 (over: INVALID_REQUEST); READ_LIMIT_EXCEEDED passes through.
- Deliveries: by_instance newest first, [webhooks] admin_deliveries_default 50, admin_deliveries_max 200; id (url-safe base64 of delivery_id), received_at, kind, state, outcome, attempts; never the envelope, owner token or fingerprint.
- Replay: the key is built from the path ref and the decoded item id, so another instance's item cannot be addressed; dead or render_failed only (other states INVALID_STATE); written retry, due now, attempts 0, expires_at = now + inbox_ttl_seconds, done_targets kept, last_error cleared, through the inbox store's guarded replace; unknown NOT_FOUND.
- interfaces.py: WebhookAdmin Protocol; WebhookStore gains record_by_ref, all_records, update_guarded; InboxStore gains by_instance(ref, limit). store.py implements them; `_owner` reads the new contact shape.
- settings.py: max_instances 500, admin_page_size_default/max, admin_deliveries_default/max, a default never above its maximum.
- providers.py, api.py: build_webhook_admin(services) over RecordStore and build_audit_trail.
- app/pyproject.toml (TASK-113, first capability-to-capability import): a layers contract with the other capabilities (independent) above app.capabilities.audit; capabilities import only app.capabilities.audit.api; the new modules join webhooks-core-no-slack.

### ADR edits
- cloud-portability.md contract 4: a managed kind's admin listing may page read_all in memory under the kind's item limit (AIP-158).
- managed-content.md: the instance revision is the future version (TASK-37.8).
- webhooks.md 5b and line 155: update fields per R8, sunset_at and expires_at dropped, the owner rule (Q4), the admin read of unprovisioned instances (Q3), no URL token on the API.
- observability.md Audit records: AuditCaller (Q5).

### Tests (TDD), app/tests/unit/capabilities/webhooks/
test_webhooks_admin_instance_updates.py (ACs 1-3, 7, 9), test_webhooks_admin_instance_listing.py (4, 8), test_webhooks_admin_deliveries_lists.py (5), test_webhooks_admin_delivery_replays.py (6), test_webhooks_admin_record_reads.py (8), test_webhooks_delivery_outcome_reads.py; InMemoryRecordStore and InMemoryAuditTrail. AC #1 grep: no instance-table write outside service.py and the tolerated writers.

### Size
~640 production LOC in 11 files plus ADRs; one subsystem plus one small audit type; no caller, so one PR under the dark-slices exception (22.6c precedent). Rollback: one revert.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved), planning flag: Owner.contact is a team contact (a channel or a group mailbox), never a person's email, per people-and-accounts.md line 31; define and validate it as such, or it becomes a new human reference keyed by email.

2026-12-08 (TASK-28.5): a guarded write found already applied by its own call answers 2xx (errors-and-http.md); precondition failures are PERMANENT_ERROR PRECONDITION_FAILED (412) and PRECONDITION_REQUIRED (428), both in ErrorCode now.
<!-- SECTION:NOTES:END -->
