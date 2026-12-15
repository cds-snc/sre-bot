---
id: TASK-145.10.6.2
title: 'M4b.2 Postmortem meeting: scheduled view and reschedule, role-checked'
status: To Do
assignee: []
created_date: '2026-12-09T19:03:00Z'
updated_date: '2026-12-15T16:57:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.6.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.10.6
priority: medium
ordinal: 583000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Coordinator of TASK-145.10.6.2.1 (M4b.2a, dark reschedule service) and TASK-145.10.6.2.2 (M4b.2b, production: scheduled view and reschedule in Slack, booking by compare-and-set), Stack M above TASK-145.10.6.1 (#1962). Split 2026-12-09 (human, OQ-B: ~590 production lines over the size gate; the 2026-11-16 rule: dark slices together, the production slice alone). Each subtask carries its plan, ACs, tests and ADR edits; this task writes no code and is Done when both are merged. #1962 may merge once M4b.2a is submitted; M4b.2a once M4b.2b is submitted (or alone under the dark-layer exception); M4b.2b alone in a quiet window, one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 TASK-145.10.6.2.1 (M4b.2a) is Done
- [ ] #2 TASK-145.10.6.2.2 (M4b.2b) is Done
- [ ] #3 TASK-145.10.6.2.3 (M4b.2c) is Done
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Coordinator (2026-12-09, human approved the M4b.2 plan with the program-scope assessment: OQ-A role check and meeting_change_roles in M4b.2; OQ-B split; OQ-C every current role holder must attend, time-only patch, role holders not invited named; OQ-D Attendee.account_id None for calendar-only invitees, addresses only in private modals; OQ-E Replace the invitees checkbox, calendar-only invitees warned, root-view refresh checked on dev; OQ-F a lost booking guard deletes its own new event, idempotent and logged; OQ-G two reschedules at once stay with TASK-87.1 If-Match). Plans on TASK-145.10.6.2.1 and TASK-145.10.6.2.2.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15: TASK-145.10.6.2.3 (M4b.2c) added: H35's two-window check failed on the dev workspace (both reschedules landed); reschedule and cancel will act on the version the person was shown. TASK-145.10.6.2 closes when .1, .2 and .3 are Done.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-09T20:57:00Z

---

2026-12-09: plan approved (human) and split into TASK-145.10.6.2.1 (dark) and TASK-145.10.6.2.2 (production); the original five ACs are carried by the subtasks (AC #4 reworded per OQ-F: a lost guard on a new booking deletes that event, re-reads and shows).

---
<!-- COMMENTS:END -->
