---
id: TASK-208.5
title: 'Incident card: turn card_enabled on in production'
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T19:36:00Z'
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
Slice 5 of TASK-208 (plan v3). As soon as TASK-208.4 merges (human 2026-12-16: the holiday pause covers webhooks only; incident work lands as early as possible so large incidents are supported before the holidays). Before the merge: pins:write on the dev and production Slack apps with a reinstall (human), and a dev workspace check of a TEST incident. One configuration PR: production.toml [incident_response] card_enabled = true. Blast radius: every incident declared after the deploy gets the card instead of the six posts; incidents already open keep their posts. Rollback: one revert plus the deploy; existing cards keep refreshing. Ships the user announcement and screenshot list. TASK-208.6 is prepared in the same session.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 pins:write is on both Slack apps (human, confirmed by a pin in a TEST incident) and a dev workspace check passed before the merge
- [ ] #2 production.toml sets card_enabled = true; make check-deploy-configuration passes
- [ ] #3 After the deploy, a production declare shows the pinned card (human-confirmed or from the declare's events)
- [ ] #4 The user announcement and screenshot list are in the PR body and posted
- [ ] #5 The dev workspace check also deletes a card and confirms chat.update's error code and the repost (pinned, reference replaced)
- [ ] #6 The dev workspace check clicks Roles, Status, Severity and Details / Détails as a French-language user (each modal opens in French) and confirms a closed card shows only its link and Details buttons
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T00:22:00Z

---

Dev workspace check before the merge includes Slack message metadata with the bot token: a tagged post (post with tag) is accepted, and find_own_message reads it back by event_type and incident_id. Raised on #2021 (Copilot asked whether chat.postMessage rejects metadata from a bot token; Slack's guide posts metadata with an xoxb- token, so 208.1 keeps it).

---
<!-- COMMENTS:END -->
