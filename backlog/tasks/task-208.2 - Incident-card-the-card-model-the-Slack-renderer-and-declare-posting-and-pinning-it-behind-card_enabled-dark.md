---
id: TASK-208.2
title: >-
  Incident card: the card model, the Slack renderer and declare posting and
  pinning it behind card_enabled (dark)
status: To Do
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T00:06:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.1
parent_task_id: TASK-208
priority: medium
ordinal: 617000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 2 of TASK-208 (plan v3, D5, D6, D8-D10). IncidentCard and CardRenderer in response/service/card.py, Slack renderer in response/entrypoints/slack_card.py with the shared capped-label helper (the stale notice's buttons move to it: ' | ' to ' / '), CardProjector.ensure (claim, recovery, post, pin, set_binding_card) and refresh (convergence loop bounded by card_refresh_attempts), [incident_response] card_enabled (default false, local true) and card_refresh_attempts (default 3). With the flag on, declare posts and pins one card instead of the report, Meet, severity, source-alert, on-call-unavailable and next-steps posts; on-call unavailable is the card's first thread reply; bookmarks and the canvas stay. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 With card_enabled on, declare posts one card in the new conversation in place of the six posts, pins it, and stores its reference; a re-run with the same idempotency key posts no second card; an uncertain post is recovered by finding the bot's own card
- [ ] #2 A failed pin (missing pins:write included) is logged and does not fail declare
- [ ] #3 The card shows the title, severity (as the warning section), status, the set roles, the source alert section, link buttons for the Meet and the report, and a context line pointing to /sre incident help; next steps and Quick actions are absent
- [ ] #4 Bot-written labels carry every configured language in instance order (capped labels joined by ' / ' when they fit, else the first language), people-written text appears once, and a worst-case test stays within 50 blocks and 3000 characters per text
- [ ] #5 With card_enabled off, declare's posts are unchanged (existing tests untouched); the stale notice's buttons use the ' / ' helper
- [ ] #6 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T00:06:00Z

---

2026-12-16 (from TASK-208.1's implementation): the card reference is a plain MessageReference on the binding (no rendered_version); recovery calls IncidentConversation.find_own_message(conversation, MessageTag('incident_card', incident_id), max_messages=...), so this slice adds the bound as a setting with its consumer ([incident_response] card_lookup_messages, default to be chosen at implementation, e.g. 50). list_bindings is now classified as an incident read in test_incident_core_visibility_read_paths.py: its caller here adds an _ALLOWED entry with its reason. The stale notice's ' | ' buttons move to the ' / ' helper here (languages.md 2026-12-16).

---
<!-- COMMENTS:END -->
