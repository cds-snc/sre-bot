---
id: TASK-165.2.1
title: >-
  Coordination decision record, incident visibility policy and the incident read
  API (dark)
status: Done
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-14T21:03:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-131.2.1
parent_task_id: TASK-165.2
ordinal: 600000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
First slice of TASK-165.2. Records the coordination decisions, adds the one function that says who may see an incident, and serves GET /api/v1/incidents and GET /api/v1/incidents/{incident_id}. Nobody can use the routes until a role grants incident.read (TASK-165.2.3).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 decisions/incident-coordination.md records D35 to D38, the visibility states, membership and which values may grow, with riders in incident-management.md, errors-and-http.md, authorization.md, people-and-accounts.md and feature-packages.md.
- [x] #2 One pure function in the incident core decides whether a viewer may see an incident; every combination of viewer and security flag is tested and the default is a refusal.
- [x] #3 GET /api/v1/incidents lists the open incidents the caller may see, most recently opened first, paged on the open index; neither page lengths nor tokens reveal a hidden incident.
- [x] #4 GET /api/v1/incidents/{incident_id} answers a hidden, an unreadable and an unknown incident with the same 404 to a caller without incident.read_restricted.
- [x] #5 Both routes answer 401 without a valid token and 403 without incident.read, which no role grants; the edge, fuzz and permission tests pick them up with no terraform change.
- [x] #6 Status and severity are stable codes; the schema tells clients to show an unknown code as unknown; stored records read unchanged.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
### Slice 1 in detail (TASK-165.2.1)

Steps, tests first:

1. **`features/incident/core/visibility.py`** (new, pure, no I/O).
   - `IncidentViewer`: what the caller may do, already decided: `may_read`, `may_read_restricted`.
   - `is_restricted(incident)`: true when the security flag is true.
   - `can_view(incident, viewer) -> bool`. Anything not explicitly allowed is refused.
   - Exported from `core/api.py`.
2. **`features/incident/core/store.py` and `core/adapters/in_memory.py`**: `list_open_before(position, limit)` on the existing `open` index, newest first. The store contract has no cursor, so a position is the opening time and id of a row: one query reads the rows with that same opening time and a later id, a second reads the older ones (`LT`, descending, limit). Two incidents opened at the same instant are then neither skipped nor repeated. The store contract does not change. `list_open` stays for the stale nudge. An unreadable record is skipped and logged, and never fails the page.
3. **`features/incident/response/service/read.py`** (new): `get_visible(incident_id, viewer)` and `list_visible(page, viewer)`.
   - `get_visible` answers the same `NOT_FOUND` for an unknown incident, for a restricted one the caller may not see, and for a record that cannot be read when the caller lacks the restricted permission.
   - `list_visible` reads on until the page is full or no open incident is left. The token is opaque and versioned, like the webhooks one, and names the last row returned, never a hidden one. No total is returned.
4. **`features/incident/response/entrypoints/http.py`** (new): the router `/api/v1/incidents`, one tag, the actor dependency, response models, `ETag` on the single read. Same shape as `capabilities/webhooks/entrypoints/http_admin.py`.
   - Severity and status are returned as stable codes, not labels. The schema says clients must show an unknown code as unknown.
   - Resource links (report, call, conversation) are returned as typed references.
5. **`features/incident/response/plugin.py`**: `register_permissions` (`incident.read`, `incident.read_restricted`) and `register_routes`.
6. **`features/incident/response/settings.py` and `app/config/base.toml`**: default and maximum page size.
7. **`decisions/`**: the record above and its riders. AC #6's wording is corrected.

Permissions: both at level `role`, action `read`. `incident.read_restricted` is also `privileged`, so membership is re-checked with the IdP on every use and an outage refuses it. The restricted check runs only when a restricted incident is actually on the page or asked for, so ordinary reads make no extra IdP call. A failed restricted check hides the incident, and never fails the whole list.

| Test file (`app/tests/`) | Covers | AC |
| --- | --- | --- |
| `unit/features/incident/test_incident_visibility_decide.py` | every combination of viewer and flag; default refusal | 4, 8 |
| `unit/features/incident/test_incident_store_open_page_list.py` | order, page bounds, equal opening times across a page boundary, unreadable record skipped; the fake and the real adapter give the same answers | 2 |
| `unit/features/incident/test_incident_read_visible.py` | restricted and missing give the identical result; a page with hidden rows is still full, and its token names no hidden row; restricted check unavailable hides the incident | 4, 5 |
| `integration/features/incident/test_incident_api_read.py` | 200, 401, 403, 404, 400 bad token; the 404 bodies of a hidden and a missing incident are equal apart from the request id | 2, 5 |
| `integration/features/incident/test_incident_api_unknown_values.py` | records stored before this change read unchanged; unknown codes are never shown as a known state | 9 |
| existing edge, fuzz and permission inventory tests | the new routes are picked up with no terraform change | 6 |

The fuzz test gives its user `webhooks.admin` only. The slice grants it `incident.read` too, so the handlers are exercised and not just the 403.

The approved plan for all seven slices, with the scenario matrix and the sources, is on TASK-165.2.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14, differences from the plan: no ETag on the single read (an incident has no change counter and nothing writes one over HTTP, so the tag would promise a condition no write can check); the policy lives in core/domain.py, not its own module, since the package shape allows no new name in core/; a listing page is always full unless it is the last, and its token names the last incident returned; a stored record the bot cannot read is a generic 500 to a caller who may see it; the answer names no person until TASK-165.2.7, because the record holds bare Slack user ids.

2026-12-14 (#2002 review): a page of the open listing ends only at a time the store would write itself; a last time that is unreadable or stored in another form is read past, so one bad record no longer fails the listing. A recorded severity this version cannot read answers unknown over the API (Incident.severity_unknown, never stored), not null, which now means not rated only.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Adds decisions/incident-coordination.md, can_view in the incident core as the one rule on who may see an incident, IncidentStore.list_open_page, and GET /api/v1/incidents and /api/v1/incidents/{incident_id}. Every caller gets 403 until a role grants incident.read (TASK-165.2.3). ruff, the repository checks and mypy (main's baseline of 28) are clean; the full test suite passes.
<!-- SECTION:FINAL_SUMMARY:END -->
