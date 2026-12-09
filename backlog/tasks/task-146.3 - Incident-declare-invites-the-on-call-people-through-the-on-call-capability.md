---
id: TASK-146.3
title: Incident declare invites the on-call people through the on-call capability
status: To Do
assignee: []
created_date: 2026-10-09 16:44
updated_date: '2026-12-09T00:34:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-146.1
references:
  - https://github.com/cds-snc/sre-bot/issues/1704
parent_task_id: TASK-146
priority: medium
type: feature
ordinal: 367000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Layer 3 of TASK-146, in incident/response after TASK-145.7.

THIS SLICE
- The product catalog's on-call entry becomes a ScheduleReference (system and id) instead of an Opsgenie-specific value; response's declare flow asks capabilities.oncall.api who is on call for it and invites them; no Opsgenie vocabulary remains in the incident umbrella.
- A product with no schedule reference or an unavailable source invites nobody and says so in the announcement; declare never fails on it.
- Tests use the capability's in-memory fake.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 No module under the incident umbrella imports integrations.opsgenie or names Opsgenie, except the OPSGENIE constant (from capabilities.oncall.api) in the interim schedule adapter, tolerated until TASK-165.1 (oncall.md Checks, 2026-11-18)
- [x] #2 Declare invites the people the on-call fake returns and continues when the lookup fails
- [x] #3 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-09 (human, Stack L OQ1): delivered inside TASK-145.7's declare-service subtask (L9a): response depends on capabilities.oncall.api only; a ScheduleSource port in core resolves the chosen placement to a ScheduleReference; its interim adapter reads the placement folder's genie_schedule through the Drive gateway, read only, tolerated with owner TASK-165.1. This task's ACs are checked by that subtask.

2026-11-18 (human, TASK-145.7.9 OQ6): AC #1 reworded: the interim adapter builds ScheduleReference(OPSGENIE, genie_schedule), the one tolerated Opsgenie name, removed by TASK-165.1.

2026-11-18: ACs #1-#3 checked by TASK-145.7.9 (L9a): import contract (n) kept (no umbrella import of integrations.opsgenie; the OPSGENIE constant only in core/adapters/legacy_schedule.py, tolerated until TASK-165.1); declare invites the people InMemoryOnCallLookup returns and continues when the lookup fails (test_incident_response_declare_run.py); gates green (pytest 7735 passed). Status stays the human's.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-03T19:00:00Z

---

Re-cut for E2: incident coordination assigns a product lead via the on-call capability when a source is configured and supports manual assignment otherwise. Urgent paging is separate and follows the Pager port after the coordination MVP; avoid coupling this task to coordination internals.

---

created: 2026-11-09T18:37:00Z

---

Stack L OQ assessment 2026-11-09 (OQ1), proposed re-scope: delivered inside TASK-145.7's L9a (inert declare service). Without the catalogue (165.1), the ScheduleReference comes from an incident-owned schedule-source port whose interim adapter reads the chosen placement folder's genie_schedule through the Drive gateway, read only, tolerated with owner TASK-165.1. AC #1 (no Opsgenie in the umbrella) and AC #2 hold.

---

created: 2026-12-09T00:34:00Z

---

2026-12-09 (human, TASK-145.10.5 OQ1): the person who declares an incident is its commander by default for now; on-call people are invited only. A later enhancement: when the incident's product has an on-call that names who leads its incidents (a minority of product teams today), declare could assign that person as commander. Decide it with this task's on-call invitations and the product catalogue (TASK-165.1); incident-management.md (Who may change what) records the current rule.

---
<!-- COMMENTS:END -->
