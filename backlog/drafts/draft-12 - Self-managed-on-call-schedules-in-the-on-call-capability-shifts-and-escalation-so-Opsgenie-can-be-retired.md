---
id: DRAFT-12
title: >-
  Self-managed on-call schedules in the on-call capability: shifts and
  escalation, so Opsgenie can be retired
status: Draft
assignee: []
created_date: 2026-10-09 16:44
updated_date: '2026-12-15T21:52:00Z'
labels:
  - oncall
  - capabilities
dependencies: []
priority: low
type: enhancement
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Optional enhancement, not scheduled. Opsgenie serves a small subset of teams, ends on 2027-04-05 and has no chosen replacement. The on-call capability (TASK-146) ships with two schedule sources, Opsgenie and self-managed weekly rotations. This draft grows the self-managed source into an on-call schedule: shifts with start and end (several layers, follow-the-sun), a handover notice, an escalation chain (who is next when the first person does not acknowledge), and Slack commands to view and change them. Paging itself (notifying the person) goes through the notifications capability and is a separate draft. Decide first whether the organisation adopts a replacement product; this is the fallback when none is adopted.

Moved out 2026-12-15: schedule purpose (on_call or point_of_contact), overrides (replace, never shift), declared time off and the confirmed-substitute conflict check are built under TASK-221 (decisions/oncall.md amendment, TASK-221.1), since they serve any replacement. This draft reuses them and does not redefine them.
<!-- SECTION:DESCRIPTION:END -->
