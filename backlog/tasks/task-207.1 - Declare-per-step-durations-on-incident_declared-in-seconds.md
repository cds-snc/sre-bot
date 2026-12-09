---
id: TASK-207.1
title: Declare per-step durations on incident_declared, in seconds
status: Done
assignee: []
created_date: '2026-12-09T14:25:00Z'
updated_date: '2026-12-09T15:13:00Z'
labels:
  - incident
  - features
  - observability
dependencies: []
references:
  - decisions/observability.md
  - app/features/incident/response/service/declare.py
parent_task_id: TASK-207
priority: high
ordinal: 578000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 1 of TASK-207 (row 18.L13). Behaviour unchanged: the declare logs how long each step took, so the before and after of the declare-speed work can be compared from production logs (TASK-207 Q2 (a), human 2026-12-09).

response/service/declare.py: _run times each step with time.perf_counter and logs, on incident_declared, record_duration_s, conversation_duration_s, on_call_duration_s, report_duration_s, video_call_duration_s, messages_duration_s, invites_duration_s and list_row_duration_s (seconds, float, millisecond precision), and announced_after_s (from the run's start to the announcement post's return; absent when no announcement was posted). incident_declare_record_failed carries record_duration_s.

decisions/observability.md gains the duration rule (gap found at TASK-207 planning): a duration on a log event is in seconds, a float, named <what>_duration_s, since a log field carries no unit metadata; OpenTelemetry's metric conventions use seconds for durations. Per-dependency metrics stay TASK-127's.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 incident_declared carries record_duration_s, conversation_duration_s, on_call_duration_s, report_duration_s, video_call_duration_s, messages_duration_s, invites_duration_s and list_row_duration_s (seconds, float, millisecond precision), and announced_after_s when the announcement was posted; incident_declare_record_failed carries record_duration_s
- [x] #2 decisions/observability.md states that a duration on a log event is in seconds, a float, named <what>_duration_s, with a dated Changes line citing OpenTelemetry's metric conventions; per-dependency metrics stay TASK-127's
- [x] #3 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass, with output recorded in the notes
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (human, TASK-207 plan with Q1-Q4 as recommended; tmp/task-207/plan.md). Behaviour unchanged; one PR from main (branch task-207.1-declare-timings), carrying TASK-207's file cherry-picked from #1952 unchanged (Q3 (c)) and the four subtasks.

1. Test first (tests/unit/features/incident/response/test_incident_response_declare_run.py): incident_declared carries the eight <step>_duration_s fields as non-negative floats; announced_after_s present when an announcement channel is configured and posted, absent without one; incident_declare_record_failed carries record_duration_s. structlog capture over the in-memory fakes. (AC #1)
2. response/service/declare.py: a small clock in _run (time.perf_counter at the start; each step's elapsed seconds rounded to 3 decimals); _Steps records when the announcement post returned (perf_counter offset) so _run logs announced_after_s. No change to Declared or any port. (AC #1)
3. decisions/observability.md: a "Durations" sentence and a dated Changes line (OpenTelemetry metrics conventions: "When instruments are measuring durations, seconds (i.e. s) SHOULD be used"; per-dependency metrics stay TASK-127's). (AC #2)
4. Gates: ruff, make checks (run with uv run --no-sync in the clone), mypy and pytest under the shared lock. (AC #3)

Size: ~35 production LOC in one file plus the ADR sentence. Revert: one git revert. No settings, terraform or secret. No user announcement; change notice for operators (new log fields).
The TASK-207 edits (AC #1 in seconds, AC #6 reworded, the plan as coordinator) wait for the first slice after #1952 merges, so its file stays identical to #1952's.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
What changed: response/service/declare.py: a run clock (_Clock) times each step; incident_declared carries record_, conversation_, on_call_, report_, video_call_, messages_, invites_ and list_row_duration_s (seconds, float, millisecond precision; a step that did not run logs 0.0; the invite is timed inside the conversation step and left out of messages_duration_s) and announced_after_s (run start to the announcement post, only when this run posted it); incident_declare_record_failed carries record_duration_s. No port, model or order change. decisions/observability.md: "Durations are seconds" (<what>_duration_s, <what>_after_s; OpenTelemetry metrics conventions), a Checks line and a 2026-12-09 Changes line; metrics stay TASK-127's.
Why: the before figure for TASK-207 (Q2 (a): from production incident_declared events after this deploys).
Tests (written first, seen failing with KeyError): tests/unit/features/incident/response/test_incident_response_declare_run.py: every step's duration a non-negative float and announced_after_s present; absent without an announcement channel; a refused record write logs record_duration_s.
Gates, in the throwaway clone on 6f3a1436 + TASK-207's cherry-picked file, shared venv with uv run --no-sync:
- ruff check .: All checks passed!; ruff format --check .: 1529 files already formatted
- check_sdk_typing, check_vendor_package_contract, check_runtime_imports, check_aws_platform_seam, check_fake_coverage, check_settings_key_ownership, check_package_shape, check_test_seams, check_task_references, check_content_schemas: OK; lint-imports: Contracts: 17 kept, 0 broken
- mypy . (flock): Found 30 errors in 9 files (checked 566 source files), the main baseline, none in a touched file
- pytest tests --ignore=tests/smoke (flock, 14:30-14:36 UTC): 9661 passed, 160 warnings in 319.93s
Left for the human: none for this task. The production before figure (tmp/task-207/declare-timings-read.zsh after the first declare that follows the deploy) is recorded on TASK-207 (its AC #1), not here.

Rebuilt 2026-12-09 on 0522bbf4 (#1950 and #1938 merged during the session; range-diff: both commits unchanged), own venv (M3b changed pyproject.toml), make targets:
- ruff check .: All checks passed!; ruff format --check .: 1524 files already formatted; the eleven make checks OK; lint-imports: 17 kept, 0 broken
- mypy (flock): Found 28 errors in 8 files (checked 564 source files), the main baseline with M3b, none in a touched file
- pytest tests --ignore=tests/smoke (flock, 14:44-14:50 UTC): 9625 passed, 11 warnings in 339.02s
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
incident_declared logs each declare step's duration in seconds and when the announcement was posted; observability.md gains the seconds rule for durations in logs. Behaviour unchanged; gates green on 0522bbf4 (pytest 9625 passed, mypy 28 errors in 8 files, the main baseline).
<!-- SECTION:FINAL_SUMMARY:END -->
