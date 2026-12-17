---
id: TASK-83.2
title: Add an atomic conditional write across several items to the records contract
status: Done
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T15:39:00Z'
labels:
  - identity
  - records
dependencies:
  - TASK-27
  - TASK-108
references:
  - decisions/reliability.md
  - decisions/cloud-portability.md
  - app/infrastructure/records/protocol.py
  - https://github.com/cds-snc/sre-bot/issues/1626
parent_task_id: TASK-83
priority: medium
ordinal: 169000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/people-and-accounts.md requires each identity and each account to be claimed by exactly one person, with the claim and the link written atomically. decisions/reliability.md relies on the same shape for the outbox: an outbox record and the state change in one transactional write.

RecordStore (app/contracts/records/store.py) offers put, put_if_not_exists, get, query, delete, update and read_all. No package can write several items atomically today.

This is a records primitive with no identity vocabulary. Every RecordStore method takes a RecordTable declared once per repository, so each item in the atomic write names its own RecordTable (items may span tables of one store), and the not-exists condition guards the full table key the way put_if_not_exists does.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The records contract exposes one operation that writes several items atomically, each with an optional condition: the item must not exist, or an attribute must equal an expected value
- [x] #2 When any condition fails, nothing is written, and the result reports a conflict status distinct from errors that identifies the failing item
- [x] #3 The DynamoDB implementation and the in-memory fake pass the same conformance tests, including a partial-conflict case
- [x] #4 The operation's contract names no DynamoDB syntax
- [x] #5 ruff, the targeted tests, the make checks and the full mypy (no new errors in touched files) pass; the full pytest runs in CI
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v1 approved 2026-12-17 (human, D1-D7 as recommended; size exception granted for each TASK-83 subtask). Program-scope assessment: ADRs (cloud-portability.md rule 4 has no transaction rule: gap; people-and-accounts.md :84; reliability.md Outbox), doc-11 People unit, doc-15 row 4, consumers TASK-83.4/83.6/83.14/83.16, TASK-34, TASK-60; backend docs (DynamoDB TransactWriteItems 100 actions across tables; Cosmos DB transactional batch and Azure Table entity group transactions one partition; Firestore and PostgreSQL across collections; Dapr transactional stores).

D1 one atomic write covers several items across tables of one store, at most 100 (MAX_ATOMIC_WRITES). cloud-portability.md rule 4 records that Cosmos DB and Azure Table batches are single-partition, so a move there keeps tables written together on PostgreSQL or re-keys them.
D2 two write kinds: PutRecord(table, item, condition MustNotExist | Expected | None) and UpdateRecord(table, key, changes, expected) with update's rules (the item must exist). Delete and a check-only write wait for a consumer (TASK-83.7 or 83.14).
D3 write_atomically returns success with AtomicWriteResult(conflict: WriteConflict | None); WriteConflict(index, reason EXISTS | MISSING | GUARD) names the first failing item; nothing written. A write cancelled by a concurrent transaction or throttling is TRANSIENT_ERROR. No new OperationStatus member; HTTP callers map a conflict to WRITE_CONFLICT.
D4 replays: botocore fills TransactWriteItems' ClientRequestToken once per call, so an SDK retry is applied once; a caller's retry is a new write (contract sentence).
D5 ValueError: empty, over 100, one table and key twice, reserved attribute, update rules.
D6 ADR text: cloud-portability.md rule 4 and reliability.md Outbox; people-and-accounts.md Current state lines change in TASK-83.4 (Lane A's #2034 open on that file).
D7 task text: stale protocol.py path fixed, AC #5 reworded to the gates in force.

Steps (TDD): 1. contract value types, validate_atomic_writes and the Protocol method with unit tests. 2. conformance suite over both stores (two tables; all committed; put not-exists and guard conflicts; update missing and guard; partial conflict writes nothing; first failing index; AttributePath guard). 3. in-memory fake (check all against the current items, then apply). 4. DynamoDB: one transact_write_items, ALL_OLD on each item, CancellationReasons mapped; TransactionConflict and throttling transient. 5. ADR lines. Dark, no caller: one revert.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25: decisions/workplace-systems.md, people-and-accounts.md and platform-entrypoints.md are Accepted. Earlier mentions of their Draft status in this task are historical. The atomic claim now covers IdP identities as well as platform accounts: each identity and each account is claimed by exactly one person, with the claim and its link in one conditional write.

2026-12-17 (Lane B, branch task-83.2-records-atomic-write from origin/main 7038aef8): implemented test-first.
- AC #1: contracts/records/store.py: PutRecord (MustNotExist | Expected | None), UpdateRecord, RecordWrite, RecordStore.write_atomically, MAX_ATOMIC_WRITES = 100, validate_atomic_writes (empty, over the cap, one item twice, missing or reserved or guarded key attribute, update rules); the guard check is shared with validate_record_update (_check_guard).
- AC #2: success with AtomicWriteResult(conflict=WriteConflict(index, ConflictReason EXISTS | MISSING | GUARD)) and nothing written; a cancellation by a concurrent write or throttling (TransactionConflict, ThrottlingError, ProvisionedThroughputExceeded, RequestLimitExceeded) and TransactionInProgressException are TRANSIENT_ERROR; any other cancellation (ValidationError) is PERMANENT_ERROR with the reason code; a failed condition wins over a concurrent reason in the same cancellation.
- AC #3: tests/integration/infrastructure/records/test_records_store_atomic_write_conformance.py runs 12 cases on both stores over two tables (second moto table in conftest), including the partial-conflict case; tests/unit/infrastructure/records/test_records_dynamodb_store_atomic_write.py pins the TransactWriteItems request (Stubber), the cancellation mapping, and one SDK request token per call (read from the serialized request on moto; Stubber checks parameters before botocore adds it).
- AC #4: the contract names no DynamoDB syntax; test_records_contracts_imports keeps the stdlib-and-contracts import scan and lists the new names.
- AC #5: ruff clean; targeted tests 329 passed (contracts/records, infrastructure/records unit and integration); make check-import-contracts (20 kept), check-settings-key-ownership, check-package-shape, check-test-seams, check-fake-coverage, check-task-references, check-sdk-typing OK; full mypy 28 errors in 8 files (main's baseline, none in a touched file; the first run found TransactItems' type, fixed with the SDK TypedDict cast). Full pytest runs in CI.
- ADR: cloud-portability.md rule 4 (atomic write scope, Cosmos DB and Azure Table move note) and reliability.md Outbox, each with a 2026-12-17 Changes line. people-and-accounts.md Current state (:22, :106) changes in TASK-83.4.
- Size: ~370 production lines in 4 files (docstrings included); size exception granted for TASK-83 subtasks (human, 2026-12-17). Dark: no caller, one revert. No change notice.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-09-24 20:08
---
2026-09-24: the storage Protocol moves to app/contracts/ (TASK-108, decisions/plugin-architecture.md). This ticket adds the atomic multi-item write to it there, after the move, so the Protocol is not changed in two homes.
---

created: 2026-10-13 19:59
---
2026-10-13 records/incidents layout decision: note only: the multi-item conditional write can reuse the change-set types and the equality guard shape added to protocol.py by TASK-27.2 for its per-item conditions, so the two conditional vocabularies stay one.
---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
RecordStore.write_atomically: up to 100 conditional puts (MustNotExist or Expected) and guarded updates across tables of one store, all or nothing; a failed condition returns success with the first failing item's index and reason and writes nothing; concurrent-write and throttling cancellations are TRANSIENT_ERROR. DynamoDB TransactWriteItems and the in-memory fake pass one conformance suite over two tables. cloud-portability.md rule 4 and reliability.md Outbox record it. Dark: no caller yet (TASK-83.4, TASK-34).
<!-- SECTION:FINAL_SUMMARY:END -->
