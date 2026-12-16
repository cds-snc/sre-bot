---
id: TASK-178.2
title: >-
  Managed-content write path: version store, one write pipeline per kind
  (validate, set check, authorize, append, audit), restore and export
status: Done
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-16T19:50:00Z'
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
- [x] #1 Two concurrent appends of the same next version end with exactly one stored; a write that named the version it was based on is answered PRECONDITION_FAILED, one that named none re-reads and re-checks up to [managed_content] write_attempts and then answers WRITE_CONFLICT; latest, history and list_scope read versions in order, skip expired items and treat a tombstone as absent
- [x] #2 A write refused by the model, the set check or the kind's object check stores nothing and is audited; a permission refusal is the authorizer's decision event only; the permission or object check runs before validation and the set check; an applied write appends a version and an AU-3 audit event; a failed audit write keeps the write
- [x] #3 Restore appends a copy of an old version through the whole pipeline, refused once the item's expiry has passed, and a deletion is restorable; export writes the latest items as provisioned-content YAML files <owner>/<kind>/<scope>/<id>.yaml without server fields
- [x] #4 Gates: ruff, targeted tests, make checks (import contracts, settings ownership, package shape, test seams, fake coverage), mypy (no new errors in touched files), full pytest
- [x] #5 An item's partition is <owner>/<kind>#<scope> and a version's key is the item id, #v# and six digits (<id>#v#000001); a write that would pass version 999999 is refused with INVALID_STATE and stores nothing (decisions/managed-content.md)
- [x] #6 A kind with a time-based expiry is stored in sre_bot_managed_content_expiring and every other kind in sre_bot_managed_content, each table named by its own setting; the kind's declared retention picks the table
- [x] #7 A kind that keeps a version count keeps only its last count versions: older ones are pruned after an applied write, best effort, and a failed prune never undoes the write
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 implementation decisions F1-F14 (tmp/task-178.2/decisions.md v2 in Lane A, program-scope assessment) approved by the human (H150), F2b pruning now. Key layout per scope (F3, no index on the tables; TASK-178.1's description said kind#scope#item); conflict per errors-and-http.md:36 and outbound-clients.md:37 (F5); permission before validation (F6, AIP-211); export as provisioned-content.md YAML files (F8); registration through register_content_kinds moves to TASK-178.3 (F2). The TASK-221.4 plan v1 slice A text (one table, JSON export, validate before authorize) is superseded by these (F13).

Gates 2026-12-16: ruff clean; targeted tests/unit/capabilities/managed_content 75 passed; make checks OK (import contracts 20 kept, settings ownership, package shape, test seams, fake coverage, task references, deploy configuration); full mypy 28 errors in 8 files (main's baseline, none in touched files); full pytest run 1: 1 failed (the lifespan test pins the enabled plugin set; managed_content added, file passes), run 2: 11295 passed, 8 skipped, 1 failed: tests/unit/capabilities/webhooks/test_webhooks_sender_kind_engine_additions.py timing assertion (1.0 s against 0.5 s under load; unrelated, passed in run 1 and alone). Size: about 610 production code lines in 8 files, over the ~400 gate; shipped as one PR under the dark-slice exception (one capability, no caller); moving export to TASK-178.3 (F14) would save about 15 lines, so it stays.

2026-12-16 #2029 Copilot review, four findings fixed: (1) an exported file carries the ContentDocument header with id equal to the file name, and kind names and item ids follow contracts/content's patterns (ids: no dot, up to 64); (2) a kind declares non_public fields, which export leaves out (organisation-content.md:45); (3) restore reads its source version only after authorization, so a caller the permission refuses cannot probe versions; (4) for a caller without the permission the object check answers before the proposal's validity, an unreadable proposal is never allowed, and a missing restore source or an absent deleted item answers PERMISSION_DENIED unless hidden (NOT_FOUND). Targeted 83 passed; ruff, mypy on touched files, import contracts, package shape, test seams OK.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
New shared capability capabilities/managed_content: ManagedKind declarations (retention picks one of the two tables, each named by its own [managed_content] setting), ManagedWriter (permission or object check, validation, set check, conditional create of version n+1, audit after commit; based_on -> PRECONDITION_FAILED, otherwise bounded recompute then WRITE_CONFLICT; cap 999999; tombstones, restore, version-count pruning), readers that skip expired and invalid items, and export as provisioned-content YAML files. Key layout item_key <owner>/<kind>#<scope>, version_key <item id>#v#000001. Dark: no caller. managed-content.md updated; notes on TASK-178.3, 221.4.1, 221.4.2, 37.8.
<!-- SECTION:FINAL_SUMMARY:END -->
