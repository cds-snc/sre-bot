---
id: TASK-145.10.6.1
title: >-
  M4b.1 Dark: compare-and-set on an incident reference through nested-path
  record guards
status: Done
assignee: []
created_date: '2026-12-09T19:03:00Z'
updated_date: '2026-12-09T23:26:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.10.5
references:
  - decisions/reliability.md
  - decisions/incident-management.md
  - decisions/cloud-portability.md
parent_task_id: TASK-145.10.6
priority: medium
ordinal: 582000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4b.1 (dark), plan v2 approved 2026-12-09 (TASK-145.10.6 comment). The records contract's update guard accepts AttributePath, a typed nested attribute path (DynamoDB document path; PostgreSQL jsonb paths and Cosmos DB conditional patch keep it portable), so a reference map can be guarded by its vendor_id without guarding scalars only. IncidentStore.replace_reference(incident_id, kind, reference | None, *, expected_vendor_id) replaces or removes a reference map only while the stored one names expected_vendor_id (or is absent when None), guarded on record_version too; a lost guard is INCIDENT_RECORD_CONFLICT. The Google Calendar adapter's deleted-key booking result carries ErrorCode.NOT_FOUND (was the string 409). No caller yet: M4b.2 and M4b.3 use them. reliability.md (nested path guards are guarded updates) and incident-management.md:44 (a reference is replaced or removed by compare-and-set on its vendor_id) amended. Branch stack-m/task-145.10.6.1-reference-guard.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 contracts/records AttributePath: two or more non-empty segments without dots, the first not reserved and not a key attribute; a guard keyed by it compares the nested value, None meaning absent; plain string keys behave as before
- [x] #2 The DynamoDB store renders a path guard as a document path with one name placeholder per segment, and the in-memory store applies the same rule; protocol conformance tests cover both
- [x] #3 IncidentStore.replace_reference replaces or removes a reference by compare-and-set on its vendor_id on the record store and the in-memory fake; a lost guard is INCIDENT_RECORD_CONFLICT, a missing incident NOT_FOUND, a repeat a no-op
- [x] #4 The calendar adapter's deleted-key booking result is PERMANENT_ERROR with ErrorCode.NOT_FOUND, and MeetingScheduler.create says so
- [x] #5 reliability.md and incident-management.md:44 amended with Changes lines; doc-17 updated; ruff, mypy (no new errors in touched files), the four make checks and the full pytest pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (human, plan v2 as recommended; TASK-145.10.6 comment). About 170 production lines, 7 files, two subsystems (records contract and stores; incident core): a dark slice with no caller.
1. contracts/records/store.py: AttributePath, a str subclass built from two or more segments (non-empty, no dot; the first neither reserved nor a key attribute), its value the dotted name so update's expected: Mapping[str, ExpectedValue] keeps its type and every fake still type-checks; segments property; validate_record_update checks its first segment; the RecordStore docstring states the nested guard; exported from contracts.records.
2. infrastructure/records/service.py _update_request: a path guard renders as '#eI_0.#eI_1' with one name placeholder per segment, None as attribute_not_exists(path) OR path = :null. infrastructure/records/in_memory.py _guard_holds walks the maps.
3. features/incident/core/store.py: IncidentStore.replace_reference(incident_id, kind, reference | None, *, expected_vendor_id: str | None) on the Protocol, the blocking calls (SetAttribute of the map or RemoveAttribute, expected record_version and AttributePath(kind.value, 'vendor_id')), the threaded store; adapters/in_memory.py fake. Unmet guard = INCIDENT_RECORD_CONFLICT; missing incident NOT_FOUND; a repeat is a no-op success (the guard reads the result's state: removing an absent map with expected None succeeds; replacing with the same vendor id succeeds).
4. core/adapters/google_calendar.py _replayed: PERMANENT_ERROR with ErrorCode.NOT_FOUND; core/api.py MeetingScheduler.create docstring.
5. decisions/reliability.md (guarded updates may test a nested attribute path; portable to PostgreSQL jsonb and Cosmos DB conditional patch; sources) and incident-management.md:44 (a reference is replaced or removed only by compare-and-set on its vendor_id; set_reference stays for declare's writes), Changes lines; doc-17.
Tests: tests/unit/infrastructure/records/test_records_store_update_expression.py (path rendering), test_records_store_protocol_conformance.py or a new test_records_store_path_guard.py (equal, unequal, absent map, absent field, None; both stores), contracts AttributePath construction; tests/unit/features/incident/core/test_incident_core_incident_store_replace_reference.py (real over InMemoryRecordStore and the fake: replace when matching, remove, absent expected, lost guard conflict, legacy item conflict, missing incident, wrong reference type, repeat no-op); the calendar adapter test for NOT_FOUND.
Blast radius: none (no production caller); one revert.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-09 TDD above #1951 (68d821df), in clone /home/vscode/clones/m4b-plan-184117 on the /workspace venv. AttributePath is a str subclass (value = the dotted name) so update's expected keeps Mapping[str, ExpectedValue] and no fake or caller changes type (Mapping is invariant in its key); a plain dotted string stays one top-level name. DynamoDB renders #eI_0.#eI_1; the in-memory store walks maps (a non-map on the way holds no field). replace_reference re-reads after a lost guard: an item already holding the wanted reference (the caller's own write, SDK retry) is a success, otherwise INCIDENT_RECORD_CONFLICT. Deleted-key booking: ErrorCode.NOT_FOUND on the adapter and the fake; schedule.py maps it as before (error.failed). Gates: ruff check and format; lint-imports 19 kept; settings key ownership, package shape, test seams, task references, fake coverage OK; mypy 28 errors in 8 files (main baseline, no touched file); full pytest 9767 passed (19:09 UTC start).

Review fixes 2026-12-09 (#1962 Copilot threads, TDD): (1)(2) a guard expecting None holds on an absent attribute and on a stored null, at the top level and at an AttributePath, on both stores; this was already the behaviour (top-level DynamoDB guard attribute_not_exists OR = :null since before this task), now stated in the RecordStore.update contract, reliability.md's guarded-updates paragraph and doc-17, and pinned by the moto-backed conformance suite (TestPathGuard: null field, null map, a non-map on the way) and the unit path-guard cases. Kept rather than made strict because PostgreSQL's #>> cannot tell a missing path from a JSON null, and replace_reference removes the map, never stores a null. (3) AttributePath equals and hashes only as a path with the same segments, so one expected mapping holds a dotted top-level guard and the nested one as two guards (unit test and a conformance case on both stores). (4)(5) the Google Calendar adapter's module and create docstrings and the in-memory fake's say a deleted key is a permanent NOT_FOUND. Gates: ruff; targeted records and incident core tests 2144 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Dark layer M4b.1: records AttributePath nested guards (contract, DynamoDB and in-memory stores), IncidentStore.replace_reference compare-and-set on a reference's vendor_id (store and fake), the meeting scheduler's deleted-key booking coded NOT_FOUND, reliability.md and incident-management.md amended, doc-17 updated. No production caller until M4b.2. Gates: ruff, the make checks, mypy 28/8 baseline, full pytest 9767 passed.
<!-- SECTION:FINAL_SUMMARY:END -->
