---
id: TASK-221.4.1
title: >-
  Rotation overrides and declared time off as managed kinds; the rotations
  source applies overrides behind the managed_overrides setting (dark)
status: To Do
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-16T19:19:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-178.2
references:
  - decisions/oncall.md
  - decisions/managed-content.md
parent_task_id: TASK-221.4
priority: medium
ordinal: 625000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice C of the TASK-221.4 plan v1 (approved 2026-12-16, human; plan tmp/task-221.4/plan.md in Lane A). Starts after TASK-221.3.2 (coverage hours, member zones, coverage_resumes, and the domain on_duty behind the covered-now on_call_now) merges as well as TASK-178.2. Override(rotation, shift_start, period, substitute) replaces only within its period; one item per shift (key rotation_override#<handle>#<shift start>); a point_of_contact rotation takes whole shifts only; the substitute must be on the roster; a started or past shift is refused; the actor is the scheduled member, the substitute, or holds oncall.rotation.manage (D5). TimeOff(member, first_day, last_day) inclusive, keyed per person (time_off#<team>#<user>#<id>), expires_at at the end of the shift week holding its last day in the member's zone (D4). Both over ManagedWriter. RotationsSource reads overrides on each on_call_now and get_schedule only when the typed [oncall] managed_overrides is on (default off; interim kill switch, D2); an invalid stored item is skipped with WARNING; a read failure answers the computed rotation with WARNING; an override naming a member who left the roster is kept, not applied and flagged (D7). Records name people by the Slack actor key; TASK-83.11 inventory note. decisions/oncall.md Changes line.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The rotations source answers who is on duty from the computed rotation with overrides applied, only when managed_overrides is on; an override changes only its own period, across a DST change and with weeks_per_shift 2
- [ ] #2 A swap naming someone not on the roster, a started or past shift, or a partial shift on a point_of_contact rotation is refused with a reason; two concurrent swaps for one shift end with one written and the other told
- [ ] #3 Time off is stored as an inclusive date range with expires_at at its week's end in the member's zone
- [ ] #4 Every write goes through ManagedWriter, is permission- or object-checked and audited; logs carry account ids and dates only; an invalid stored item is skipped and a read failure keeps the computed assignee
- [ ] #5 Gates: ruff, targeted tests, make checks, mypy (no new errors in touched files), full pytest
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-178.1 review, human): declared time off and rotation overrides both have a time-based expiry, so their versions live in sre_bot_managed_content_expiring (7-day recovery, no backups).

2026-12-16 (TASK-178.2 decisions F3, F5, human): keys follow the managed-content layout (partition <owner>/<kind>#<scope>, version key <item id>#v#000001): overrides scope = rotation handle, item id = shift start date (YYYY-MM-DD); time off scope = team, item id = <user>-<n>; ids are lowercase file names, unique per kind. Each swap and time-off edit passes based_on (the live version shown, 0 when absent), so two concurrent swaps end with one written and the other PRECONDITION_FAILED. Build writers with build_managed_writer(kind, services) from capabilities.managed_content.api; the kind's object check is the D5 self-service rule.
<!-- SECTION:NOTES:END -->
