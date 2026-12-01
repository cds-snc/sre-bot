---
id: TASK-145.9.4.2
title: 'Summarize: command check, security confirmation and reply languages'
status: To Do
assignee: []
created_date: '2026-12-01T15:17:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.9.4.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.4
priority: medium
type: feature
ordinal: 563000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L2 row 18.L10d.2, a production cutover on its own quiet day. /sre incident summarize resolves its incident through the command check, reads the record's conversation, and is refused for a security incident (or an unreadable flag) until the responder presses Summarize anyway on the private refusal (OQ1 a, human 2026-12-01); replies follow LanguagePolicy.reply_languages. The core guard logs each confirmation. The plan is TASK-145.9.4's, sections 4 and 5, with the 2026-12-01 rulings in its notes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 /sre incident summarize on a security incident, or one whose flag cannot be read, reads and writes nothing until the responder presses the button on the private refusal
- [ ] #2 A channel that is not an incident gets the not-an-incident reply and no history is read; otherwise the record's conversation is read
- [ ] #3 Replies follow LanguagePolicy.reply_languages
- [ ] #4 The core guard logs incident_security_confirmed once per confirmed call, in every subdomain that uses it (comms included), with the incident, the user and the action and never message text
- [ ] #5 decisions/incident-management.md states how consent is given (after the refusal, per request, never up front, never remembered: a checkbox in an open form, a button on the private refusal, a request field on the API); observability.md names the confirmation event
- [ ] #6 The user announcement and screenshot list ship with the PR; the two summarize pins pass unedited
- [ ] #7 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-settings-key-ownership, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->
