---
id: TASK-208.3
title: >-
  Incident card: refresh on every change and change notices in the card's thread
  (dark)
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T15:20:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.2
parent_task_id: TASK-208
priority: medium
ordinal: 618000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 3 of TASK-208 (plan v3, D5, D9). Status, severity and fields, roles and archive/close call CardProjector.refresh and post their notice as a reply in the primary binding's card thread; with no card they stay top-level as today. A gone card (message_not_found) is reposted and its reference replaced; a conversation that is not writable is skipped and logged. The closed rendering is written before the archive. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each status, severity, role and close change rebuilds the whole card from the current record by chat.update and posts its notice in the card's thread
- [ ] #2 Two concurrent changes converge on the newest record (test)
- [ ] #3 A card deleted by a person is reposted and its reference replaced; an archived or frozen conversation is skipped and logged; a binding archived mid-render is not updated
- [ ] #4 The close path renders the card closed before archiving the conversation
- [ ] #5 Without a card, notices stay top-level as today
- [ ] #6 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T15:20:00Z

---

2026-12-16 (from TASK-208.2's implementation): CardProjector.refresh and [incident_response] card_refresh_attempts (default 3) land here with their first callers, not in 208.2: refresh renders every active chat binding that has a card (list_bindings), chat.update, re-reads the record and repeats while it changed, bounded by card_refresh_attempts; message_not_found reposts through ensure with the old message id as expected_message_id (ensure today stores with expected None). 208.2 delivered IncidentCard, CardRenderer, SlackCardRenderer, capped_label and CardProjector.ensure in service/card.py.

---
<!-- COMMENTS:END -->
