---
id: TASK-218
title: Security incidents can get a private conversation
status: To Do
assignee: []
created_date: '2026-12-14T20:23:00Z'
labels:
  - incident
milestone: m-7
dependencies: []
ordinal: 599000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
A security incident's Slack channel is created public and its announcement names the incident to everyone. TASK-145.7.5 built the private option and declare never used it. Add an organisation setting; production changes by a configuration PR once the security officer agrees. Comes before TASK-165.2.3 opens the read API.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 [incident_response] security_incident_conversation takes public or private, default public, which keeps today's behaviour.
- [ ] #2 When private, an incident declared as a security incident gets a private channel with the declarer and the configured groups invited, and its announcement says only that a security incident is open and who to contact.
- [ ] #3 Turning the security flag on later does not convert the channel: it posts a reminder that a person must make it private.
- [ ] #4 The bot's later steps (posts, invites, archive, capture) work in a private channel, shown by tests.
- [ ] #5 A user announcement is drafted for the production switch.
<!-- AC:END -->
