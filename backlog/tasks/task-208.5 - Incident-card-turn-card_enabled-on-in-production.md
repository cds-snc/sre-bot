---
id: TASK-208.5
title: 'Incident card: turn card_enabled on in production'
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.4
parent_task_id: TASK-208
priority: medium
ordinal: 620000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 5 of TASK-208 (plan v3). Not before 2027-01-12 (holiday pause). Before the merge: pins:write on the dev and production Slack apps with a reinstall (human), and a dev workspace check of a TEST incident. One configuration PR: production.toml [incident_response] card_enabled = true. Blast radius: every incident declared after the deploy gets the card instead of the six posts; incidents already open keep their posts. Rollback: one revert plus the deploy; existing cards keep refreshing. Ships the user announcement and screenshot list. TASK-208.6 is prepared in the same session.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 pins:write is on both Slack apps (human, confirmed by a pin in a TEST incident) and a dev workspace check passed before the merge
- [ ] #2 production.toml sets card_enabled = true; make check-deploy-configuration passes
- [ ] #3 After the deploy, a production declare shows the pinned card (human-confirmed or from the declare's events)
- [ ] #4 The user announcement and screenshot list are in the PR body and posted
<!-- AC:END -->
