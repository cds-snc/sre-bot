---
id: TASK-208.4
title: 'Incident card: Roles, Update and Details / Détails buttons (dark)'
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T17:39:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.3
parent_task_id: TASK-208
priority: medium
ordinal: 619000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 4 of TASK-208 (plan v3, D8). Action handlers registered at startup with ids incident.response.card.*: Roles opens the roles modal, Update opens the existing update modal (status, severity), Details / Détails opens the show modal; each in the clicker's language and through the incident's existing checks. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Details / Détails opens the central incident modal (show) in the clicker's language
- [ ] #2 Roles and Update open the existing modals in the clicker's language, with the same checks as their commands
- [ ] #3 Each action id is registered once at startup (a duplicate aborts boot)
- [ ] #4 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
- [ ] #5 A closed incident's card shows no Roles or Update buttons (its link and Details buttons stay)
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T15:43:00Z

---

2026-12-16 (TASK-208.2 program-scope review, human-approved): this slice also writes the link-button rule into decisions/transport-slack.md (shared ADR: a doc-11 line for Lane A first): every button with a url carries an action id under the plugin's prefix and an ack-only listener, since Slack sends an interaction payload for URL buttons too and shows a warning when it is not acknowledged (Slack Block Kit reference, button element: 'you'll still receive an interaction payload and will need to send an acknowledgement response'). TASK-208.2 already registers incident.response.card.meet and .report that way (entrypoints/slack_card.py register_card); this slice's Roles, Update and Details buttons join the same incident.response.card.* prefix.

---
<!-- COMMENTS:END -->
