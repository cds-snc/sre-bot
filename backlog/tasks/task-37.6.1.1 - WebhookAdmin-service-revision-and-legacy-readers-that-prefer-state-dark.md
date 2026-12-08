---
id: TASK-37.6.1.1
title: WebhookAdmin service, revision and legacy readers that prefer state (dark)
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-08T16:14:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-131.1
  - TASK-28.5
  - TASK-122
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
- Legacy readers prefer state (incident-management.md rule 1, migration.md rule 1, tagged TODO(TASK-37.5) or TODO(TASK-37.6.2)): the legacy route, the legacy toggle (writes state, bumps revision) and the legacy list (also a tolerant read of the counters); the instance upgrade job bumps revision.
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
- [ ] #8 The legacy route, toggle and list prefer state over active; the toggle and the upgrade job bump revision; behaviour is unchanged for records without state (tests, TASK-36 pins)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved), planning flag: Owner.contact is a team contact (a channel or a group mailbox), never a person's email, per people-and-accounts.md line 31; define and validate it as such, or it becomes a new human reference keyed by email.

2026-12-08 (TASK-28.5): a guarded write found already applied by its own call answers 2xx (errors-and-http.md); precondition failures are PERMANENT_ERROR PRECONDITION_FAILED (412) and PRECONDITION_REQUIRED (428), both in ErrorCode now.
<!-- SECTION:NOTES:END -->
