---
id: TASK-218
title: Security incidents can get a private conversation
status: Done
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-15T15:29:00Z'
labels:
  - incident
milestone: m-7
dependencies: []
ordinal: 599000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
A security incident's Slack channel is created public and its announcement names the incident to everyone. TASK-145.7.5 built the private option and declare never used it. Add an organisation setting, then switch production by a configuration PR. Comes before TASK-165.2.3 opens the read API. Split in two: TASK-218.1 the code, off by default; TASK-218.2 production.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 [incident_response] security_incident_conversation takes public or private, default public, which keeps today's behaviour.
- [x] #2 When private, an incident declared as a security incident gets a private channel with the declarer and the configured groups invited, and its announcement says only that a security incident is open and who to contact.
- [x] #3 Turning the security flag on later does not convert the channel: it posts a reminder that a person must make it private.
- [x] #4 The bot's later steps (posts, invites, archive, capture) work in a private channel, shown by tests.
- [x] #5 A user announcement is drafted for the production switch.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, 2026-12-14. The human ruled on v1's three questions the same day: the incident list stays as it is; the announcement names the person who declared, and the security team, the administrators and the people on call are added; production does not wait for the security officer.

What stays private is the exchanges in the channel and their history. The incident list, which everyone at CDS can open, keeps showing security incidents.

Design
1. Setting `[incident_response] security_incident_conversation`: `public` or `private`, default `public`.
2. An incident declared as a security incident gets a private channel when the setting is `private`. If Slack refuses it, there is no channel and the declarer is told; a public one is never created instead.
3. A private request never takes over a public channel of the same name: `find_own` takes `private`, and the next name is tried.
4. Invited: the declarer, `security_group_id`, the new `admin_group_id`, the policy and Notify groups when they apply, and the people on call.
5. Announcement of a private one: who opened a security incident, and to contact them. No title, product or channel.
6. The flag turned on later, setting `private`, channel public: the bot posts a reminder that a Slack workspace owner or admin must make it private. Needs `is_private` on the conversation port. A failed check posts nothing and is logged.

Not covered: an announcement posted before the flag is turned on; the report's file name; the retro's calendar title; nobody is invited when the flag is turned on later.

Pull requests
- TASK-218.1: the code, off by default.
- TASK-218.2: `production.toml` sets `private` and the administrators' group, with the user announcement. After TASK-218.1 is deployed and the Slack app has `groups:history`.
Each is undone by one `git revert`; reverting TASK-218.2 does not make existing private channels public.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14 (human): production uses a private conversation for security incidents for now; the code default stays public. Found by TASK-165.2.2: the incident list sheet also shows every security incident's title and channel link to whoever can open the sheet.

2026-12-14 (human): the incident list sheet stays as it is; everyone at CDS can open it. The bot has groups:write and groups:read; groups:history is to be added before TASK-218.2.

AC #4: every channel step is tested in a private channel. Capture reads by channel id and needs groups:history, so it is confirmed with TASK-218.2.

2026-12-15: AC #4 confirmed: every channel step is tested in a private channel (TASK-218.1) and capture's groups:history scope is on the app (H103). Both subtasks Done.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Security incidents can get a private conversation: TASK-218.1 (#2006) built it off by default, TASK-218.2 (#2008) turned it on in production with the administrators' group; the Slack app holds the private-channel scopes.
<!-- SECTION:FINAL_SUMMARY:END -->
