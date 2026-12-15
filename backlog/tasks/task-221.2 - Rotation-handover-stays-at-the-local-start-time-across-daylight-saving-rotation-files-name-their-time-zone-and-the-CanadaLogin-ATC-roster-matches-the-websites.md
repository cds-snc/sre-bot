---
id: TASK-221.2
title: >-
  Rotation handover stays at the local start time across daylight saving,
  rotation files name their time zone, and the CanadaLogin ATC roster matches
  the website's
status: To Do
assignee: []
created_date: '2026-12-15T21:49:00Z'
labels:
  - oncall
  - bug
dependencies: []
references:
  - app/capabilities/oncall/domain.py
  - app/capabilities/oncall/adapters/rotations.py
  - app/capabilities/oncall/adapters/rotation_files/canadalogin-website-atc.json
parent_task_id: TASK-221
priority: high
ordinal: 616000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. Reproduced 2026-12-15: with a real UTC clock, whos_on in app/capabilities/oncall/domain.py hands over at 10:00 EDT in summer because it divides elapsed absolute time by a week, while shift_windows (which feeds /sre rotations view) adds weeks on the local clock and shows 09:00. The usergroup and the view disagree for an hour every summer Monday. A rotation_start written with a fixed UTC offset would also drift an hour at each change. The rotation file format has no time zone: DEFAULT_ROTATION_START in adapters/rotations.py hard-codes America/Toronto.

The CanadaLogin ATC file (rotation_files/canadalogin-website-atc.json) has 2 members and no rotation_start, while the website's rotation.yml has 4 members and anchor_week 2026-09-07, so @canadalogin-website-atc and the Monday post can name different people. Aligning roster and start removes that divergence except for weeks with declared time off or swaps, which only the website applies until TASK-221.4. Independent of the ADR amendment: no new behaviour, a bug fix and a content correction.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 With a UTC clock, whos_on and shift_windows name the same person at 08:59, 09:00 and 09:01 local on a summer Monday and a winter Monday, including the weeks containing the spring-forward and fall-back dates
- [ ] #2 A rotation file may name an IANA time_zone, validated at load (an unknown zone fails the load with a clear error); without it the current America/Toronto behaviour is unchanged
- [ ] #3 canadalogin-website-atc.json has the website roster's members in rotation.yml order and starts on the week of 2026-09-07, so for every week with no time off or swap the bot and rotation.py who name the same member
<!-- AC:END -->
