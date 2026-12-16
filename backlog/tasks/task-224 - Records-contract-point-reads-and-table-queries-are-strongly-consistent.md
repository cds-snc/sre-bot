---
id: TASK-224
title: 'Records contract: point reads and table queries are strongly consistent'
status: Done
assignee: []
created_date: '2026-12-16T17:10:00Z'
updated_date: '2026-12-16T17:56:00Z'
labels:
  - platform
  - records
  - reliability
dependencies: []
priority: high
ordinal: 624000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The records contract (app/contracts/records/store.py, decisions/cloud-portability.md contract 4) states read_all strongly consistent and index reads possibly eventually consistent, but says nothing for a point get or a table query, and the DynamoDB adapter reads both eventually consistent (get_item and Query without ConsistentRead). A caller that re-reads after a write can see the state before it: the incident store's recompute after a lost guard (core/store.py) can lose the guard again on a stale read, and TASK-208.3's card refresh, which re-reads the record to converge on the newest one, would render a stale record over a newer card. Firestore and a Postgres primary read strongly by default; Cosmos DB's Session default acts eventual for a client that did not write, with a per-request override; DynamoDB costs 1 read unit instead of 0.5 per 4 KB (all tables are on-demand). Decided 2026-12-16 (human, TASK-208.3 decision 1): the contract promises strong point reads and table queries, index queries stay possibly eventual (DynamoDB has no strong GSI read), no per-call flag. Taken in Lane B ahead of TASK-208.3. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 RecordStore's docstring states that get and a table query are strongly consistent as of their start and that an index query may be eventually consistent
- [x] #2 The DynamoDB adapter sends ConsistentRead=True on get_item and on a Query without an index, and never on an index Query (test)
- [x] #3 decisions/cloud-portability.md contract 4 states the read consistency rule with its sources and a dated Changes line
- [x] #4 ruff, the make checks and the targeted tests pass; mypy adds no error to the baseline (28 errors in 8 files, all in infrastructure/i18n and legacy modules/, which CI does not type-check); output in the notes
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Test first (tests/unit/infrastructure/records/test_records_dynamodb_store_operations.py): get sends ConsistentRead=True; a table query sends it; an index query does not. 2. infrastructure/records/service.py: get_item(..., ConsistentRead=True); query_args ConsistentRead=True when spec.index is None. 3. contracts/records/store.py RecordStore docstring: read consistency paragraph. 4. In-memory store already reads its latest state: docstring line only if it states consistency. 5. decisions/cloud-portability.md contract 4: one paragraph (sources: AWS read consistency, DynamoDB pricing, Firestore, Cosmos consistency levels, Postgres) and a Changes line; Lane A line in doc-11 open decisions first. Blast radius: every table get and query of every feature on merge reads the latest committed write at twice the read units; nothing else changes; one revert undoes it. No change notice (callers see nothing new to act on).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
AC #1: RecordStore docstring (contracts/records/store.py) gains the read consistency paragraph. AC #2: infrastructure/records/service.py get_item(ConsistentRead=True); a Query without an index sets ConsistentRead=True, an index Query never does (a GSI refuses it). Tests: test_get_reads_strongly_consistent, test_table_query_reads_strongly_consistent, test_index_query_does_not_ask_for_a_consistent_read (failed first, then pass). The in-memory store already reads its latest state, unchanged. AC #3: cloud-portability.md contract 4 'Read consistency' paragraph with sources read 2026-12-16 and the 2026-12-16 Changes line; Lane A line in doc-11's open decisions first (Lane B, row 18.L14 TASK-208.3, 2026-12-16). AC #4 evidence (2026-12-16, from app/, uv run --no-sync): ruff check . -> All checks passed!; pytest tests/unit/infrastructure/records tests/unit/features/incident/core -> 2109 passed; lint-imports -> Contracts: 20 kept, 0 broken; check_settings_key_ownership OK; check_package_shape OK (2 baselined); check_test_seams OK (35 + 3 baselined); check_task_references OK (88 baselined); mypy . (under flock) -> Found 28 errors in 8 files, all pre-existing and unrelated (infrastructure/i18n/resolvers.py 4, infrastructure/i18n/service.py 11, modules/role/role.py 1, modules/webhooks/* 12), none in a file this task changes. Full pytest runs in CI. Blast radius on merge: every table get and table query of every feature reads the latest committed write at twice the read units (all tables PAY_PER_REQUEST); one revert undoes it. Webhooks: the change reaches the webhooks' record reads too, so it should merge before the webhooks holiday pause (2026-12-18), or wait until 2027-01-12. No change notice: callers gain a stronger guarantee and nothing to act on.

mypy baseline (Copilot review on #2026): AC #4 now names the verification done. The 28 errors in 8 files are on main as they are here: the venv matches the lock (uv sync --locked --dry-run: Would make no changes), CI runs no mypy, and 13 Done tasks (TASK-207.1, 207.3, 145.10.4.2, 131.2.1, 37.6.1.2.1 among them) record the same 'Found 28 errors in 8 files'. They are pre-existing and unrelated, left for their own task (CLAUDE.md: called out, not fixed opportunistically).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Records contract and DynamoDB adapter: get and table queries strongly consistent (ConsistentRead), index queries possibly eventual; cloud-portability.md contract 4 records the rule.
<!-- SECTION:FINAL_SUMMARY:END -->
