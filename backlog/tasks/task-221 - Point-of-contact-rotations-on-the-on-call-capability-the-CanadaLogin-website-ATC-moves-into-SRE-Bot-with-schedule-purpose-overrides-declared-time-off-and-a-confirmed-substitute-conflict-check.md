---
id: TASK-221
title: >-
  Point-of-contact rotations on the on-call capability: the CanadaLogin website
  ATC moves into SRE Bot with schedule purpose, overrides, declared time off and
  a confirmed-substitute conflict check
status: To Do
assignee: []
created_date: '2026-12-15T21:48:00Z'
updated_date: '2026-12-16T00:14:00Z'
labels:
  - oncall
  - capabilities
dependencies: []
references:
  - >-
    https://github.com/cds-snc/canadalogin-static-website/blob/ff221e0951d3c7bc2dffdb4e5f4dceb97c7fcaca/.github/ATC-ROTATION.md
  - decisions/oncall.md
  - decisions/organisation-content.md
priority: medium
ordinal: 614000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
COORDINATOR: contains no implementation.

WHY. The CanadaLogin website team runs a weekly ATC ("air traffic controller") rotation in cds-snc/canadalogin-static-website (.github/ATC-ROTATION.md, rotation.yml, rotation-overrides.yml, workflows/atc-rotation.yml, workflows/scripts/rotation.py). The ATC is the first point of contact in #cl-website on weekdays, 09:00-17:00 in the ATC's own IANA time zone: answers questions, triages, handles production deploys and hands off at the end of the week. It is explicitly not on-call: no pager, no evenings or weekends, out-of-hours emergencies follow the incident process, and the CanadaLogin product's incident on-call stays with its Opsgenie schedule. The ATC group is a subset of the CanadaLogin team specialised in the static website, so website questions reach the right people without paging the product on-call.

STARTING POINT (2026-12-15). The website workflow derives the week from anchor_week (2026-09-07) and the member order, skips a member whose declared time off overlaps any day of the week (the next member covers; nobody else's turn moves), applies one-off swaps from rotation-overrides.yml (a current-week swap re-announces), lists federal holidays by hand (a Monday holiday posts a holiday notice instead), and fails loudly when everyone is away. Its cron runs at 13:00 UTC, so the post drifts an hour with daylight saving. It writes no Slack group (user_group_id is empty). SRE Bot holds a second, divergent copy, app/capabilities/oncall/adapters/rotation_files/canadalogin-website-atc.json (2 members, the 1970-01-05 default start, no time off), which writes @canadalogin-website-atc every five minutes. The two can name different people today.

GOAL. SRE Bot is the single source for the roster, swaps, time off, the user group, the upcoming schedule and the Monday announcement; the website workflow is retired with no period of competing writers.

DECISIONS IN FORCE (2026-12-15, human):
- A point-of-contact rotation is a schedule with its own purpose on the on-call capability. Incident declare never invites a point-of-contact schedule as on-call; the usergroup sync projects both purposes.
- A substitute for someone who is away is proposed and confirmed by a person, never silently assigned.
- Availability comes from declared time off and holidays. A calendar is at most an advisory free/busy hint (decisions/service-accounts.md stays free/busy only) and is out of scope here until TASK-83.10 gives people calendar homes.
- The Opsgenie replacement (GoAlert in doc-15) stays undecided; nothing here depends on it.
ADR: the 2026-12-15 amendments to decisions/oncall.md and decisions/organisation-content.md (child .1).

RESEARCH (read 2026-12-15). GoAlert overrides are replace/remove/add and do not move later turns (goalert.me/docs/goalert-features/schedules). incident.io subscribes schedules to public holidays by time zone, imports time off from HRIS or iCal, detects vacation conflicts and tells the person before they go, and never edits past shifts (docs.incident.io/on-call). Google free/busy cannot tell out-of-office from a meeting; reading out-of-office events needs an events scope delegated as each member, and delegation cannot be limited to particular users.

ORDER. .1 (ADR) and .2 (DST fix and roster alignment) in parallel; then .3 (schedule purpose and coverage hours); .4 (overrides and declared time off; decompose at planning if over the size gate); .5 (conflict check, confirmed substitutes, announcements); .6 (website cutover). DRAFT-12 keeps shifts and escalation only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every child task is Done
- [ ] #2 SRE Bot is the only writer of @cl-atc-website and the website's ATC workflow no longer runs on a schedule
- [ ] #3 Incident declare never invites a point-of-contact schedule's members as on-call
- [ ] #4 The CanadaLogin website ATC is a point_of_contact schedule: website questions reach @cl-atc-website, and a CanadaLogin product incident still invites the product's Opsgenie on-call and nobody from the ATC rotation
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human): the ATC group handle is cl-atc-website (was canadalogin-website-atc), following the cl-oncall-<role> handles of the Opsgenie mappings; renamed in TASK-221.2's PR (rotation file cl-atc-website.json). Read the old handle in this task's description as the new one.
<!-- SECTION:NOTES:END -->
