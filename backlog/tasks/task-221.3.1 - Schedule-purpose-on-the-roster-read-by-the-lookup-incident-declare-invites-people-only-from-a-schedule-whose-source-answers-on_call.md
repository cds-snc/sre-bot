---
id: TASK-221.3.1
title: >-
  Schedule purpose on the roster, read by the lookup; incident declare invites
  people only from a schedule whose source answers on_call
status: Done
assignee: []
created_date: '2026-12-16T15:14:00Z'
updated_date: '2026-12-16T15:35:00Z'
labels:
  - oncall
  - capabilities
dependencies: []
parent_task_id: TASK-221.3
priority: medium
ordinal: 622000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. A schedule reference carries no purpose and declare invites whoever on_call_now returns, so a product reference pointing at a point-of-contact rotation (the CanadaLogin website ATC) would invite it as on-call. This slice puts purpose on the roster model (required in every rotation file), adds schedule_purpose to the lookup (Opsgenie answers on_call without a call) and makes declare read it before on_call_now, inviting nobody otherwise. No production change: the interim placement lookup builds Opsgenie references only. Slice 1 of TASK-221.3 (plan v2, section 4); the ADR gaps G1 (oncall.md) and G3 (people-and-accounts.md) and the plan's task edits ride in its PR.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 SchedulePurpose (on_call, point_of_contact) is a closed enum on Schedule; every rotation file states a purpose, and a missing or unknown value fails the load naming the file
- [x] #2 OnCallLookup.schedule_purpose answers each rotation's purpose and on_call for Opsgenie without a call; an unknown system is ADAPTER_NOT_FOUND and a missing rotation NOT_FOUND, in the service and the in-memory fake alike
- [x] #3 Incident declare asks on_call_now only after the source answered on_call; a point_of_contact or unreadable purpose invites nobody from the schedule, posts the existing notice and completes the declare
- [x] #4 cl-atc-website.json declares point_of_contact; oncall_sync projects on_call and point_of_contact rotations alike
- [x] #5 decisions/oncall.md records purpose and coverage per source, covered-now and the public surface (G1); people-and-accounts.md records a person's working time zone and the tolerated per-member zone (G3)
- [x] #6 Gates: ruff, targeted tests, make checks, mypy (no new errors in touched files), full pytest
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-16 (human, H137, TASK-221.3 plan v2). Branch task-221.3.1-schedule-purpose from main after #2020 merged (built on 52dad65b). Full plan, scenario matrix and fail-closed rule: TASK-221.3 plan (sections 3, 4 and 7).

### TASK-221.3.1: schedule purpose and the declare guard (ACs #2, #3, #6; AC #1 purpose part)

Branch `task-221.3.1-schedule-purpose` from main after #2020. About 110 production lines in 9 files, plus the ADR and task edits of section 7. Nothing in production changes: declare builds only Opsgenie references, which answer `on_call`.

1. **domain.py.** `SchedulePurpose(StrEnum)`: `ON_CALL = "on_call"`, `POINT_OF_CONTACT = "point_of_contact"`. `Schedule.purpose: SchedulePurpose`, required, with no default.
2. **adapters/rotations.py.** `RotationFile.purpose: SchedulePurpose`, required. An unknown value fails load naming the file, as `time_zone` does. It is carried into `to_schedule`. `RotationsSource.schedule_purpose(reference)` returns the purpose, or NOT_FOUND.
3. **interfaces.py, api.py, service.py.** `ScheduleSource` and `OnCallLookup` gain `async def schedule_purpose(reference) -> OperationResult[SchedulePurpose]`, routed by system (an unknown system is `ADAPTER_NOT_FOUND`). api.py exports `SchedulePurpose`.
4. **adapters/opsgenie.py.** `schedule_purpose` answers `ON_CALL` without a call.
5. **adapters/in_memory.py.** `purposes: Mapping[ScheduleReference, SchedulePurpose] | None`. Opsgenie answers `ON_CALL`; rotations answer their seeded schedule's purpose, otherwise NOT_FOUND. The conformance suite runs both.
6. **declare.py `on_call()`.** After the reference it reads `schedule_purpose`:
   - a failure returns `stage_result(...)`;
   - anything but `ON_CALL` returns `StageResult(SKIPPED, reason="not_on_call_purpose")` and logs `incident_declare_on_call_skipped` (`schedule_system`, `schedule_id`, `purpose`);
   - only then does it call `on_call_now`.

   The notice is reused (OQ-B).
7. **cl-atc-website.json.** `"purpose": "point_of_contact"`.
8. **capability README.md.** `purpose` in the example; declare never invites a point_of_contact rotation.
9. **decisions/oncall.md.** G1's text and a Changes line.

Tests (failing first):
- File load: a file without purpose, or with `"pager"`, fails and names the file.
- Conformance: `schedule_purpose` on both systems; an unknown system is `ADAPTER_NOT_FOUND`; a missing rotation is NOT_FOUND.
- Declare run, with the fake placement lookup returning `ScheduleReference(ROTATIONS, "cl-atc-website")`:
  - (AC #6) nobody from it is invited, the notice is posted, and the declare completes;
  - (AC #2) the same for a reference whose purpose read fails;
  - an Opsgenie reference still invites its people;
  - `on_call_now` is not called for a point_of_contact reference.
- Sync (AC #3): a point_of_contact rotation is projected with its week's person.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Built on main 52dad65b (after #2020 and #2021) in clone /home/vscode/clones/oc22131impl-150909. Deviation from plan step 5: the in-memory fake takes a rotation's purpose from its seeded schedule instead of a separate purposes mapping (Opsgenie answers on_call), so the fake cannot disagree with the schedules it serves. A purpose read that fails logs incident_declare_on_call_failed (the existing event, with schedule_system and schedule_id); a point_of_contact answer logs incident_declare_on_call_skipped (schedule_system, schedule_id, purpose, reason not_on_call_purpose); the notice declare.post.on_call_unavailable is reused (OQ-B). get_schedule now copies the loaded schedule with dataclasses.replace so purpose carries through. Gates: ruff check and format; lint-imports 20 kept; settings ownership, package shape, test seams, task references, fake coverage, content schemas OK; mypy 28 errors in 8 files (baseline, none in touched files); full pytest 11109 passed, 8 skipped (log /workspace/tmp/task-221.3.1/pytest-full.log). Change notice in the PR body (no action needed).

2026-12-16 program-scope review after #2022 opened (human): (1) Logging, against the plan's fail-closed rule: a point_of_contact answer logs incident_declare_on_call_skipped at INFO (reason not_on_call_purpose, purpose); a purpose read that fails logs incident_declare_on_call_failed at WARNING with its error code, the event TASK-146.3 already logs for a failed on_call_now. observability.md: INFO is a state change, WARNING degraded-but-handled, and alerts match on $.event, so source failures stay one event and expected skips never raise a warning. The plan's 'each logs incident_declare_on_call_skipped' is superseded by this. (2) oncall.md Migration names TASK-221 and tolerates on_call_now without coverage until TASK-221.3.2 (governance.md: an applies: target record lists what the code does not do yet). (3) people-and-accounts.md names the epic TASK-83, records Google Calendar's per-user timezone as excluded (readable only as that person; service-accounts.md delegates only as the bot's user); TASK-83.18 AC #3 now covers managed roster records. (4) Copilot: a test that Opsgenie's schedule_purpose answers on_call with no request, configured or not.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Schedules carry a closed purpose (on_call, point_of_contact) held by the roster: required in every rotation file, answered through OnCallLookup.schedule_purpose (Opsgenie on_call without a call). Incident declare reads it before on_call_now and invites nobody from a point_of_contact or unreadable schedule, posting the existing notice. cl-atc-website is point_of_contact. ADR gaps G1 (oncall.md) and G3 (people-and-accounts.md) recorded; TASK-221.3.2 and TASK-83.18 created; TASK-221.3 plan v2 and ACs #3/#4 reworded; notes on 221.5, 165.1, 146. No production change.
<!-- SECTION:FINAL_SUMMARY:END -->
