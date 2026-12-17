---
id: TASK-37.6.1.4
title: >-
  Legacy webhook readers prefer state; the legacy toggle and the upgrade job
  bump revision
status: Done
assignee: []
created_date: '2026-12-08T21:53:00Z'
updated_date: '2026-12-09T00:12:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies: []
references:
  - decisions/incident-management.md
  - decisions/webhooks.md
parent_task_id: TASK-37.6.1
priority: high
ordinal: 577000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.6e.1, split from TASK-37.6.1.1 (its plan v1, human-approved 2026-12-08, Q1-Q2): the legacy half of row 22.6e, which edits live paths and so ships apart from the dark WebhookAdmin (22.6e.2).

Scope (incident-management.md Migration rules 1 and 5; readers before writers):
- The legacy route (app/api/v1/routes/webhooks.py) decides by state when the record holds it, else by active; a missing or unknown value is not active. TODO(TASK-37.5).
- /sre webhooks (modules/slack/webhooks_list.py): the active and disabled lists, the Disable or Enable button and the toggle message read the same way; the invocation and acknowledged counters read 0 when absent (the tolerant list read of plan v2 R2). TODO(TASK-37.6.2).
- The legacy toggle (modules/slack/webhooks.py) makes a translated write: it writes the record's authoritative attribute (state when the record holds it, else active), never both, adds 1 to revision, and is guarded on the value it read (and, on the active branch, on state being absent). A lost guard or an unreadable record writes nothing, posts no message and is logged. TODO(TASK-37.6.2).
- The instance upgrade plan adds 1 to revision in its guarded write.
- The state and revision attribute names and InstanceState are exported from the capability's api.py, so the legacy readers name them once.
- webhooks.md Migration: state, once written, is authoritative, and active decides until then; the revert target is named.

Production: the live legacy route and /sre webhooks list and toggle. Behaviour is identical for every record today, since none holds state. The toggle now adds revision, which reverted code ignores, and refuses a concurrent change instead of overwriting it. Revert: one revert, safe until the first WebhookAdmin state write (row 22.6g); after it, fix forward (rule 1).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The legacy route decides by state when the record holds it, else by active; a missing or unknown value is not active (tests)
- [x] #2 The /sre webhooks lists, the Disable or Enable button and the toggle message read state the same way, and missing invocation or acknowledged counters read as 0 (tests)
- [x] #3 The legacy toggle writes only the record's authoritative attribute, adds 1 to revision and is guarded on the value it read; a lost guard or an unreadable record writes nothing, posts no message and is logged (tests)
- [x] #4 The instance upgrade adds 1 to revision in its guarded write (test)
- [x] #5 Records without state behave as before: every legacy surface pin passes with its assertions unchanged (test run)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
## Plan v1 (2026-12-08, human-approved as TASK-37.6.1.1 plan v1 Q1-Q2)

Row 22.6e.1. Readers before writers (incident-management.md Migration rule 1): nothing writes `state` until row 22.6g, so every reader learns it first.

1. capabilities/webhooks/domain/kinds.py: `STATE_ATTRIBUTE` and `REVISION_ATTRIBUTE` beside InstanceState; store.py's tolerant reader uses the name. api.py exports them with InstanceState (the legacy modules already import api.py).
2. modules/slack/webhooks.py, TODO(TASK-37.6.2):
   - `webhook_enabled(item) -> bool | None` over the low-level item: `state` when present (active or disabled; any other value None), else the `active` BOOL, else None.
   - `toggle_webhook(id) -> bool | None`: reads, then makes one translated write: `SET #state = :new ADD #revision :one` guarded on `#state = :read` when the record holds state; otherwise `SET active = :new ADD #revision :one` guarded on `active = :read AND attribute_not_exists(#state)`. Returns the new value; None when the record is absent, unreadable (logged `webhook_toggle_unreadable`, no write) or the guard is lost (ConditionalCheckFailedException, logged `webhook_toggle_conflict`, no raise). Other failures raise as today. A Slack click is not retried by the SDK into a false conflict: the write is a target-state write guarded on the read value.
3. modules/slack/webhooks_list.py, TODO(TASK-37.6.2): the lists, the button label and the toggle message use `webhook_enabled` (None counts as disabled, fail closed); the handler posts the message only when the toggle returned a value; counters read 0 when absent.
4. app/api/v1/routes/webhooks.py, TODO(TASK-37.5): `webhook_enabled(webhook) is not True` answers the existing 404.
5. domain/instance_upgrade.py: `IncrementAttribute(REVISION_ATTRIBUTE, 1)` before the marker; changes typed `tuple[RecordChange, ...]`.
6. Tests: tests/modules/slack/test_slack_webhooks.py (toggle branches, webhook_enabled), test_webhooks_list.py (state-preferred lists, counters), test_webhooks_instance_upgrade_plans.py (revision); the legacy_surface fake client learns the guarded translated write and a seeded `state`, with every existing pin assertion unchanged, plus state-preferred route and toggle pins.
7. decisions/webhooks.md Migration: the translated toggle write, `state` authoritative once written, the revert target.

Estimate: ~90 production LOC in 6 files plus the ADR; one subsystem path (the legacy webhook surface) with the capability's names. Within the gate.
Blast radius: the live legacy route and /sre webhooks; identical for every record today. Rollback: one revert, safe until 22.6g's first state write, then fix forward.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 implemented (plan v1, human-approved as TASK-37.6.1.1 plan v1 Q1-Q2).

Changed:
- capabilities/webhooks/domain/kinds.py: STATE_ATTRIBUTE and REVISION_ATTRIBUTE; api.py exports them with InstanceState; store.py's reader names the attribute.
- modules/slack/webhooks.py: webhook_enabled(item) (state when present, else the active BOOL, else None); toggle_webhook makes the translated write (SET #state or active = :new ADD #revision :one, guarded on the read value, and on the active branch on state being absent) and returns the new value, or None when the record is missing, unreadable (webhook_toggle_unreadable) or changed meanwhile (webhook_toggle_conflict, no raise).
- modules/slack/webhooks_list.py: lists, button label and announcement through webhook_enabled (None lists as disabled); no announcement when nothing was written; counters 0 when absent.
- api/v1/routes/webhooks.py: webhook_enabled(...) is not True answers the existing 404.
- domain/instance_upgrade.py: IncrementAttribute(revision, 1) before the marker.
- decisions/webhooks.md Migration and Changes.
- Tests: legacy surface pins (existing assertions unchanged; three route pins and two toggle pins added; the fake client evaluates the guarded update); unit tests for the toggle, webhook_enabled, the list and the upgrade plan.

Correction to the plan: an SDK retry of the toggle after a lost response finds its own write and reads as a conflict. The result is benign: no announcement, and the refreshed list shows the stored value.

Evidence:
- ruff check: all checks passed.
- make check-import-contracts (17 kept), check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references: OK.
- mypy: 30 errors in 9 files, the recorded baseline, none in a touched file.
- pytest tests --ignore=tests/smoke: 9609 passed.

Size: ~120 production LOC in 7 files plus the ADR. No human check is open: a successful deploy closes it.

Review (Copilot, #1950, three threads), 2026-12-09: (1) the /sre toggle announcement read the enabled value before the toggle, which reads again, so a change between the two reads was misreported; the announcement now names the state the toggle returned, and the earlier read is gone (test: the read sees enabled, the toggle reports enabled, the message says enabled; failed first). (2) The instance upgrade docstring now names the readers' fallback: state when the record holds it, otherwise active. (3) TASK-37.6.1.1's scope bullet now names the translated write (state when present, otherwise active) and points at this task.
Gates 2026-12-09 (cd app, under flock, sequential): ruff clean; tests/modules/slack/test_webhooks_list.py and tests/unit/capabilities/webhooks 638 passed; make check-import-contracts (17 kept), check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references OK; mypy . --exclude .venv: Found 30 errors in 9 files, all untouched (the recorded baseline); pytest tests --ignore=tests/smoke: 9610 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Legacy webhook readers (route, /sre webhooks list and toggle) decide by state when a record holds it, else by active; the toggle makes a guarded translated write and bumps revision, as does the upgrade job. Behaviour unchanged for every record today; one revert, safe until 22.6g's first state write.
<!-- SECTION:FINAL_SUMMARY:END -->
