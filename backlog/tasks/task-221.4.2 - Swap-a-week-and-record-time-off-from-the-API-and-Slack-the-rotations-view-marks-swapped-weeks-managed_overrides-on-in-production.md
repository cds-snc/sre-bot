---
id: TASK-221.4.2
title: >-
  Swap a week and record time off from the API and Slack; the rotations view
  marks swapped weeks; managed_overrides on in production
status: To Do
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-17T14:32:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.4.1
references:
  - decisions/oncall.md
  - decisions/managed-content.md
parent_task_id: TASK-221.4
priority: medium
ordinal: 626000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice D of the TASK-221.4 plan v1 (approved 2026-12-16, human). API first (D6): /api/v1/oncall/rotations/{handle}/overrides and /time-off (GET, POST, DELETE), one tag, problem details (403 permission, 404 rotation, 409 conflict, 422 refused with a reason code). Slack: /sre rotations swap <handle> <week> <@substitute>, timeoff add <first> <last>, timeoff list, timeoff remove <id>; ephemeral replies, a DM to the other party; the view marks swapped weeks and flagged ones without a reason; EN/FR catalogue keys (TASK-221.3.2's catalogue). production.toml turns managed_overrides on; the role map grants oncall.rotation.manage to the SRE group. User-visible: user announcement in #cl-website (EN/FR) and a developer change notice (new API, permission, the table in the inventory; until TASK-221.6 a swap is made in both places). If over the size gate, split API first then Slack.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The API answers success and every mapped error for overrides and time off, through the one write service
- [ ] #2 Slack swap and timeoff add, list and remove work for a member and for an admin, and refuse others with a clear message
- [ ] #3 /sre rotations view marks swapped weeks without showing a reason, and flags an override whose member left the roster
- [ ] #4 Gates: ruff, targeted tests, make checks, mypy (no new errors in touched files), full pytest
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-221.3.2 E3, human H144): the view gives each shift its own section block (Slack's section text holds at most 3000 characters); AC #3's swapped-week mark and departed-member flag go in that shift's block.

2026-12-16 (TASK-178.2 decision F5, human): the routes follow errors-and-http.md Conditional requests: a strong ETag from the item's version, If-Match passed as based_on (412 PRECONDITION_FAILED when false or lost), a write without one recomputes then 409 WRITE_CONFLICT; Slack passes the version it showed.

2026-12-17 (TASK-221.4.1 built): call capabilities.oncall.api.build_rotation_admin(services) from each surface (swap, cancel_swap, add_time_off, remove_time_off, list_*); refusals are INVALID_STATE with a reason sentence (422), PERMISSION_DENIED (403), NOT_FOUND (404), PRECONDITION_FAILED (409). Time-off ids are generated, so timeoff remove picks from the member's list. Before turning [oncall] managed_overrides on, switch the oncall_sync job and the /sre rotations view to build_oncall_lookup(services) inside their service scopes (registry.service_scopes, registrar.service_scopes); get_oncall_lookup() never reads stored swaps. The view marks Shift.swapped_from and needs_attention.
<!-- SECTION:NOTES:END -->
