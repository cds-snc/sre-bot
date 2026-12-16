---
id: TASK-178.2
title: >-
  Managed-content write path: version store, one write pipeline per kind
  (validate, set check, authorize, append, audit), restore and export
status: To Do
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-16T17:37:00Z'
labels:
  - content
milestone: m-7
dependencies:
  - TASK-178.1
references:
  - decisions/managed-content.md
  - decisions/observability.md
parent_task_id: TASK-178
priority: medium
ordinal: 623000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. managed-content.md: every managed kind is written through one service that validates the item and the set, authorizes, appends a version and audits; readers skip invalid items; export in the provisioned format. Built now for its first consumer, TASK-221.4 (split of TASK-178, 2026-12-16, human), generic, with no oncall policy in it. DESIGN (TASK-221.4 plan v1 slice A, tmp/task-221.4/plan.md in Lane A): capabilities/managed_content/ with ItemKey(kind, scope, item_id), Version(n, body, schema_version, actor, at, deleted, expires_at), a VersionStore over RecordStore (latest by a descending limit-1 read, history, list_scope with expired items filtered, append as put_if_not_exists of n+1 so two concurrent writers of one item end with one version and one conflict), an in-memory fake, ManagedWriter[T] (validate, kind set-check callback, Authorizer.require or the kind's object check, append, AuditTrail.record after the commit: a failed audit write logs ERROR and keeps the write), restore as a new version copying an old one, deletion as a tombstone version, export of the latest items in the provisioned shape, the table name as a setting. Dark: no caller in production.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Two concurrent appends of the same next version end with exactly one stored and the other answered CONFLICT; latest, history and list_scope read versions in order, skip expired items and treat a tombstone as absent
- [ ] #2 A write refused by the model, the set check or the permission stores nothing and is audited (a permission refusal is the authorizer's decision event); an applied write appends a version and an AU-3 audit event; a failed audit write keeps the write and logs ERROR
- [ ] #3 Restore appends a copy of an old version and a deletion is restorable; export writes the latest items in the kind's provisioned shape
- [ ] #4 Gates: ruff, targeted tests, make checks (import contracts, settings ownership, package shape, test seams, fake coverage), mypy (no new errors in touched files), full pytest
- [ ] #5 A version key is v# and six digits (v#000001); a write that would pass version 999999 is refused and stores nothing (decisions/managed-content.md)
- [ ] #6 A kind with a time-based expiry is stored in sre_bot_managed_content_expiring and every other kind in sre_bot_managed_content, each table named by its own setting; the kind's declared retention picks the table
<!-- AC:END -->
