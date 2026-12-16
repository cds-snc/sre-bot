---
id: TASK-83.18
title: >-
  A person's working time zone: an IANA attribute on the person record, its
  source decided; rotation member zones move onto it
status: To Do
assignee: []
created_date: '2026-12-16T15:15:00Z'
labels:
  - people
  - capabilities
dependencies: []
parent_task_id: TASK-83
priority: low
ordinal: 624000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. A person's working hours are read in their own time zone (the CanadaLogin website ATC covers 09:00-17:00 in each member's zone, TASK-221.3.2), but no ADR or task gives a person a time zone. decisions/people-and-accounts.md (2026-12-16) records that a person may carry one, an IANA name, as OIDC's zoneinfo claim and SCIM's timezone attribute do, and leaves its source open: Google's Directory users resource has no time-zone field, Microsoft Graph holds one in mailboxSettings behind a scope service-accounts.md does not grant, and Slack's profile tz follows the device. Until then a self-managed rotation file names a member's zone where it differs from the rotation's (tolerated). This task decides the source (managed attribute set by the person or SRE, an IdP claim, or another), adds the attribute to the person record, and moves the rotation member zones onto it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The source of a person's working time zone is decided with its privacy and permission impact, citing current identity-provider documentation
- [ ] #2 The person record carries an optional IANA working time zone, validated, never a fixed offset
- [ ] #3 Self-managed rotations read a member's zone from the person record; the per-member zone in rotation files is removed and the tolerated entry in people-and-accounts.md deleted
<!-- AC:END -->
