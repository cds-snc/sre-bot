---
id: TASK-37.4.1.2
title: >-
  Webhooks slice 4.1.2: confirm every instance has an instance_ref before the
  webhooks API is lit
status: Done
assignee: []
created_date: '2026-12-09T21:08:00Z'
updated_date: '2026-12-09T21:28:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-37.4.1
priority: high
ordinal: 586000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Before TASK-131.2.2 lights /api/v1/webhooks, every webhook record must hold an instance_ref, since the API lists and reads by it. The approved plan (TASK-131.2 plan v2, Q1) was a rerun of the instance upgrade job in production: dry_run, apply and off as three configuration PRs, as TASK-37.4.1.1 did. The pre-merge counts (human, read-only, 2026-12-09) found no record left to upgrade and none the job would refuse, so the rerun was replaced by a read-only count gate on TASK-131.2.2's merge (human-approved, 2026-12-09). If that count is not 0, the three configuration PRs run as planned before the merge.

Production: none (read-only counts). Change notice: none.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The pre-merge counts are recorded as totals in the notes: records the job would refuse, and records without the version marker (human run)
- [x] #2 TASK-131.2.2 carries the count as a gate before its merge, with the three configuration PRs as its fallback (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (human), replacing TASK-131.2 plan v2 Q1's three configuration PRs once the pre-merge counts read 0 and 0: record the counts; move the gate into TASK-131.2.2 (a read-only recount just before its merge; the dry_run, apply and off PRs as the fallback); TASK-37.6.2 notes the records the legacy create writes after the API is lit. The task file rides on TASK-131.2.1's branch (#1963).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 21:01 UTC pre-merge counts (human, read-only scans of the webhooks table, totals only): records the job would refuse 0; records without record_version (to upgrade) 0. Every record already holds its instance_ref and the version marker; none was created by the legacy create since the 2026-12-01 apply. The rerun's three configuration PRs were not needed (human-approved). Gate moved into TASK-131.2.2; TASK-37.6.2 notes the records written after the API is lit.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Pre-merge read-only counts (2026-12-09 21:01 UTC): 0 records the instance upgrade job would refuse and 0 without the version marker, so every webhook record holds an instance_ref. The rerun's three configuration PRs were dropped (human-approved); TASK-131.2.2 reruns the count just before its merge, with dry_run, apply and off as the fallback.
<!-- SECTION:FINAL_SUMMARY:END -->
