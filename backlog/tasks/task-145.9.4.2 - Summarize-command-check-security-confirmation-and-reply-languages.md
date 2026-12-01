---
id: TASK-145.9.4.2
title: 'Summarize: command check, security confirmation and reply languages'
status: Done
assignee: []
created_date: '2026-12-01T15:17:00Z'
updated_date: '2026-12-01T16:41:00Z'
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
- [x] #1 /sre incident summarize on a security incident, or one whose flag cannot be read, reads and writes nothing until the responder presses the button on the private refusal
- [x] #2 A channel that is not an incident gets the not-an-incident reply and no history is read; otherwise the record's conversation is read
- [x] #3 Replies follow LanguagePolicy.reply_languages
- [x] #4 The core guard logs incident_security_confirmed once per confirmed call, in every subdomain that uses it (comms included), with the incident, the user and the action and never message text
- [x] #5 decisions/incident-management.md states how consent is given (after the refusal, per request, never up front, never remembered: a checkbox in an open form, a button on the private refusal, a request field on the API); observability.md names the confirmation event
- [x] #6 The user announcement and screenshot list ship with the PR; the two summarize pins pass unedited
- [x] #7 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-settings-key-ownership, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-01: implemented on stack-l2/task-145.9.4.2-summarize-check above 6bcd3420 (#1921). A1, A2 and A5 verified: no test pins the response block-action ids, the provider passes blocks unchanged, the archive and nudge presses already take respond. About 310 added production lines (planned 260), under the gate. SummaryStop (an error result's data) lets the reply name a failed lookup or an unreadable flag, since the error code is the store's. A --since longer than the calendar, which raised an unhandled error, is now the whole incident; the button's value is bounded whatever is typed. For comms the guard still runs after the conversation read, which decides whether anything is new; the ADR says so only for summarize. AC #6: the announcement and screenshot list are in the PR body; no pin edited. Gates: ruff, mypy 32/10 (baseline, none in touched files), import contracts 16 kept, package shape, settings ownership, test seams 41/4, full pytest.

2026-12-01 (human, OQ3 a on TASK-145.9.4.3): SummaryStop, data on an error result, conflicted with operation-result.md (data only on success, fidelity in error_code). Replaced in this layer by two codes: SECURITY_FLAG_UNREADABLE (same button, confirm.unreadable) and INCIDENT_LOOKUP_FAILED (the store's code is logged as read_error_code by incident_summary_lookup_failed). No reply changed; a failed lookup is logged by that event instead of incident_summary_refused.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
/sre incident summarize resolves its incident with the command check, reads the record's conversation, waits for a Summarize anyway press on a security incident or an unreadable flag, and replies in the reply languages; the core guard logs each confirmation, comms included. 9025 tests passed.
<!-- SECTION:FINAL_SUMMARY:END -->
