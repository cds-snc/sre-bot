---
id: TASK-83.18
title: >-
  A person's working time zone: an IANA attribute on the person record, its
  source decided; rotation member zones move onto it
status: To Do
assignee: []
created_date: '2026-12-16T15:15:00Z'
updated_date: '2026-12-17T16:43:00Z'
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
WHY. A person's working hours are read in their own time zone (the CanadaLogin website ATC covers 09:00-17:00 in each member's zone, TASK-221.3.2), but no ADR or task gives a person a time zone. decisions/people-and-accounts.md (2026-12-16) records that a person may carry one, an IANA name, as OIDC's zoneinfo claim (Core section 5.1, released with the profile scope) and SCIM's timezone attribute (RFC 7643 section 4.1.1) do, and leaves its source open. Sources checked 2026-12-16: Google's Directory users resource has no time-zone field; Google Calendar's per-user timezone setting (settings.get, IANA) is readable only as that user, so the bot would have to act as each person, which service-accounts.md rules out (delegation only as the bot's own Workspace user, people's calendars for free/busy only); Microsoft Graph holds one in mailboxSettings (MailboxSettings.Read, Windows format by default), a scope service-accounts.md does not grant; Slack's users.info tz (users:read) is documented without saying how it is set. Until then a roster names a member's zone where it differs from the rotation's (tolerated). This task decides the source (an attribute set by the person or SRE as managed content, an IdP claim, or another), adds the attribute to the person record, and moves roster member zones onto it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The source of a person's working time zone is decided with its privacy and permission impact, citing current identity-provider documentation
- [ ] #2 The person record carries an optional IANA working time zone, validated, never a fixed offset
- [ ] #3 Self-managed rosters (rotation files, or managed roster records once TASK-146 makes them managed content) read a member's zone from the person record; the per-member zone is removed from the roster model and the tolerated entry in people-and-accounts.md deleted
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.4 plan v1, human-approved): Person has no time_zone field yet; this task adds it as an optional validated IANA attribute (additive, read tolerantly).
<!-- SECTION:NOTES:END -->
