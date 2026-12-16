---
id: TASK-221.3
title: >-
  Schedules carry a purpose, on_call or point_of_contact, with weekday coverage
  hours in each member's time zone; incident declare invites only on_call
  schedules
status: To Do
assignee: []
created_date: '2026-12-15T21:49:00Z'
updated_date: '2026-12-16T00:14:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.1
references:
  - app/capabilities/oncall/api.py
  - app/capabilities/oncall/domain.py
  - decisions/oncall.md
parent_task_id: TASK-221
priority: medium
ordinal: 617000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. The on-call capability models every schedule as on-call: Schedule, Rotation and Shift carry no purpose, and a shift covers the whole week. The CanadaLogin website ATC is a point-of-contact duty: weekdays only, 09:00-17:00 in the member's own IANA zone (one member is in Mountain time), no evenings or weekends, no paging. If a product's schedule reference ever pointed at it, incident declare would invite the ATC as on-call. The usergroup sync should still project it, and the schedule view and announcement need the coverage hours, including the team-zone equivalent the website post prints ("In Eastern that's 11 a.m. to 7 p.m. EDT").

CLASSIFICATION. canadalogin-website-atc is point_of_contact. Its members are the subset of the CanadaLogin team specialised in the static website, and @canadalogin-website-atc is how website questions reach them. A CanadaLogin product incident is routed as today: declare reads the product's schedule (the placement folder's genie_schedule, an Opsgenie reference, until the TASK-165.1 catalogue) and invites that on-call team. The purpose guard keeps that true once the catalogue can hold self-managed references.

DOMAIN-MODEL GATE. Purpose and coverage are independent axes: an on_call rotation may be business-hours only, and a point_of_contact rotation may in future be daily. The plan records the scenario matrix (24/7 on-call, business-hours on-call, the ATC, weeks_per_shift > 1, one person on several rotations) and how Opsgenie schedules map (always on_call). Purpose is a closed enum: an unknown or missing value is never treated as on_call by incident declare (fail closed); existing rotation files without a purpose keep their current behaviour for the usergroup sync.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A rotation declares its purpose and coverage hours; Opsgenie schedules are on_call; each member may name an IANA time zone, defaulting to the rotation's
- [ ] #2 Incident declare invites only members of on_call schedules; a point_of_contact or unknown purpose invites nobody and says so, never failing the declare
- [ ] #3 oncall_sync projects both purposes into their usergroups unchanged
- [ ] #4 /sre rotations view shows each week's coverage hours in the member's zone and, when it differs, in the configured team zone, correct across daylight saving
- [ ] #5 The plan records the scenario matrix and fail-closed rule before implementation
- [ ] #6 cl-atc-website.json declares purpose point_of_contact; a declare for a CanadaLogin product incident invites the members of the product's Opsgenie schedule and nobody from cl-atc-website, even when a product's schedule reference names the ATC rotation
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human, TASK-221.2 plan v2): (1) OQ1 (c): TASK-165.1 invites a product's point_of_contact contacts within coverage hours, so the coverage check built here is a capability function on capabilities.oncall.api (who is on duty now, and when coverage resumes), not private to the /sre rotations view. Declare's on-call invite stays on_call only (ACs #2, #6). (2) OQ2: rotation files now require time_zone and a local rotation_start (TASK-221.2). No vendor documents per-member coverage hours (PagerDuty, Opsgenie and incident.io use member zones for display and notifications only); at planning, weigh reading a member's zone from the Slack profile (users.info tz) against writing it in the file.

2026-12-16 (human): the ATC group handle is cl-atc-website (was canadalogin-website-atc), following the cl-oncall-<role> handles of the Opsgenie mappings; renamed in TASK-221.2's PR (rotation file cl-atc-website.json). Read the old handle in this task's description as the new one.
<!-- SECTION:NOTES:END -->
