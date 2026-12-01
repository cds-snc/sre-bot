---
id: TASK-145.9.4.3
title: Organisation switch for AI on security incidents
status: To Do
assignee: []
created_date: '2026-12-01T15:17:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.9.4.2
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.4
priority: medium
type: feature
ordinal: 564000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-12-01 (human, TASK-145.9.4 program-scope assessment Q4). [incident_core] security_incident_ai = confirm | off, default confirm (the current rule). With off the core guard refuses and no subdomain offers a confirmation. Small PR after 18.L10d.2 and before TASK-145.11, so draft gets it too. If the security officer answers that the configured model is not approved for security incidents, build it straight after 18.L10d.2 and set it to off in production. Plan in full at pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 [incident_core] security_incident_ai accepts confirm and off, defaults to confirm, and any other value fails boot naming the key
- [ ] #2 With off, a security incident or an unreadable flag is refused with no model call and no confirmation offered, in comms and summarize
- [ ] #3 decisions/incident-management.md records the organisation-level rule with its sources
- [ ] #4 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->
