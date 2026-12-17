---
id: TASK-221.4.1
title: >-
  Rotation overrides and declared time off as managed kinds; the rotations
  source applies overrides behind the managed_overrides setting (dark)
status: Done
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-17T14:33:00Z'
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
- [x] #1 The rotations source answers who is on duty from the computed rotation with overrides applied, only when managed_overrides is on; an override changes only its own shift, across a DST change and with weeks_per_shift 2
- [x] #2 A swap naming someone not on the roster or a day that starts no shift, and any change to a past shift, is refused with a reason; on the shift in progress a swap applies from the time it is made and is swapped back rather than removed; two concurrent swaps for one shift end with one written and the other told
- [x] #3 Time off is stored as an inclusive date range with expires_at at the end of the shift holding its last day, in the member's zone
- [x] #4 Every write goes through ManagedWriter, is permission- or object-checked and audited; logs carry account ids and dates only; an invalid stored item is skipped and a read failure keeps the computed assignee
- [x] #5 Gates: ruff, targeted tests, make checks, mypy (no new errors in touched files); the full pytest runs in CI (human ruling 2026-12-16)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-178.1 review, human): declared time off and rotation overrides both have a time-based expiry, so their versions live in sre_bot_managed_content_expiring (7-day recovery, no backups).

2026-12-16 (TASK-178.2 decisions F3, F5, human): keys follow the managed-content layout (partition <owner>/<kind>#<scope>, version key <item id>#v#000001): overrides scope = rotation handle, item id = shift start date (YYYY-MM-DD); time off scope = team, item id = <user>-<n>; ids are lowercase file names, unique per kind. Each swap and time-off edit passes based_on (the live version shown, 0 when absent), so two concurrent swaps end with one written and the other PRECONDITION_FAILED. Build writers with build_managed_writer(kind, services) from capabilities.managed_content.api; the kind's object check is the D5 self-service rule.

2026-12-17 implemented (decisions J1-J10 v2 approved by the human; tmp/task-221.4.1/decisions.md in Lane A). Layout: domain.py (Override, Shift.swapped_from and needs_attention, shift_at, shift_on, assignee, apply_overrides, MANAGE_PERMISSION; on_duty and coverage_resumes take overrides), schemas.py (PersonKey, RotationOverride, TimeOff), store.py (override_kind per rotation, since a set check sees only one scope; time_off_kind; RotationAdmin, the one write path and the OverrideReader), interfaces.py (OverrideReader), settings.py ([oncall] managed_overrides false, override_retention_days 90), providers.py (build_rotation_admin and build_oncall_lookup per service scope; get_oncall_service never reads stored overrides), plugin.py (oncall.rotation.manage, role, write, not privileged). Bodies carry the shift date (the expiry sees only the body). Deviation: the oncall_sync job and /sre rotations view still use the singleton lookup; TASK-221.4.2 switches them to build_oncall_lookup in their scopes when it turns managed_overrides on (dependency-injection.md: resolve at the entry point). Records: oncall.md (self-managed rotations stay basic; Changes), organisation-content.md:59, people-and-accounts.md Migration (person named in a managed rotation record), product-scope.md (the 2026-12-16 platform comparison). Verified: ruff; tests/unit/capabilities/oncall and tests/integration/capabilities/oncall 239 passed; every test file naming oncall 635 passed; make checks (fake coverage, settings ownership, package shape, test seams, task references, content schemas) OK; lint-imports 20 kept; full mypy 28 errors in 8 files (main's baseline).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Rotation overrides and declared time off are managed kinds of the on-call capability (oncall/rotation-overrides per rotation, oncall/time-off), written only through RotationAdmin over ManagedWriter with oncall.rotation.manage plus self-service, audited and versioned in the expiring table; the rotations source applies stored swaps only when [oncall] managed_overrides is on (default off), so nothing changes in production. TASK-221.4.2 adds the API and Slack surfaces, wires the scoped lookup into oncall_sync and the view, and turns it on.
<!-- SECTION:FINAL_SUMMARY:END -->
