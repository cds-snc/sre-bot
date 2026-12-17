---
id: TASK-221.4
title: >-
  Rotation overrides and declared time off as managed records, with Slack
  commands to swap a week and record time off
status: To Do
assignee: []
created_date: '2026-12-15T21:49:00Z'
updated_date: '2026-12-17T14:33:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.1
  - TASK-221.3
  - TASK-221.4.1
  - TASK-221.4.2
references:
  - decisions/managed-content.md
  - decisions/organisation-content.md
  - decisions/reliability.md
parent_task_id: TASK-221
priority: medium
ordinal: 618000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. The self-managed source is pure arithmetic over a member list: no swaps, no time off, no stored state. The website keeps swaps in rotation-overrides.yml (written by a workflow_dispatch or a repository_dispatch "rotation-swap" event whose sender is not yet identified) and time off in rotation.yml by PR. Both must move into SRE Bot before the website workflow can be retired (TASK-221.6). decisions/organisation-content.md makes them managed kinds (TASK-221.1): one write service, an admin surface, a permission, versioning and audit (managed-content.md).

SEMANTICS (decided in TASK-221.1). An override replaces one member for a period on one rotation and never moves anyone else's later turns (GoAlert's Replace). A past week never changes. The named member must be on the roster; removing a member flags their future overrides rather than dropping them silently. Declared time off is an inclusive date range for one member, deleted after its week ends. Records name people by the Slack actor key (user, slack:<team>, Uxxx) until person ids exist (people-and-accounts.md Migration) and are added to the TASK-83.11 inventory.

DOMAIN-MODEL GATE. The plan records the scenario matrix: a whole-week swap; a partial week split between two people (allowed for on_call, refused for a point_of_contact rotation whose policy is whole weeks); one person on two rotations; weeks_per_shift > 1; an override spanning a daylight-saving change; a member leaving with future overrides; concurrent swaps for the same week (compare-and-set, reliability.md). Open in the plan: who may swap or record time off (the member, the substitute, rotation admins), and the storage table. Decompose into a store slice and a commands slice if the plan exceeds the single-PR size gate.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The rotations source answers who is on duty from the computed rotation with overrides applied; an override changes only its own period
- [ ] #2 A swap naming someone not on the roster, or a past week, is refused with a clear message; two concurrent swaps for one week end with exactly one written and the other told
- [ ] #3 Declared time off is recorded and listed through Slack, stored as an inclusive date range, and deleted after its week ends
- [ ] #4 Every override and time-off write goes through one write service, is permission-checked and audit-logged, and logs carry account ids and dates only
- [ ] #5 /sre rotations view marks swapped weeks without showing a reason
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16: plan v1 approved (human, all recommendations D1-D7; tmp/task-221.4/plan.md in Lane A). Coordinator from now on: slices TASK-178.1 (table), TASK-178.2 (managed-content write path), TASK-221.4.1 (kinds, dark, after TASK-221.3.2), TASK-221.4.2 (API and Slack, production). D2: the rotation kinds' kill switch is the typed [oncall] managed_overrides setting until OpenFeature (managed-content.md Migration).

2026-12-17 (TASK-221.4.1, decisions v2 approved): D7 narrowed: no caller-chosen partial period; a future shift is swapped whole and a swap of the shift in progress applies from the time it is made (the website allows current-week swaps); F3's time-off id <user>-<n> replaced by a generated id in one scope 'members', since Slack ids are opaque and unique only with the team id. Domain gate row 'Partial week, on_call' now reads: not offered; paging schedules move to the TASK-146 scheduler.
<!-- SECTION:NOTES:END -->
