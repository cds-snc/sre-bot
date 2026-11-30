---
id: TASK-145.9.2.2
title: >-
  Incident core: async TimelineStore append and remove, captured entry id,
  message read and activity read, dark
status: Done
assignee:
  - '@me'
created_date: '2026-11-30T14:58:00Z'
updated_date: '2026-11-30T16:05:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.2.1
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 557000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.2. Steps in TASK-145.9.2's plan, section 3, L10b.2. No consumer yet.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 TimelineStore is async with append and remove, its record and in-memory implementations held to one parity suite; existing severity entries unchanged
- [x] #2 captured_entry_id is a uuid5 over system, tenant, conversation and message id; a re-capture derives the same key
- [x] #3 A port reads one message by id as the legacy capture renders it, and one says whether a person posted since a time, reading every page
- [x] #4 ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
What changed (dark, no consumer until TASK-145.9.2.3 and TASK-145.9.2.4):
- core/store.py: TimelineStore is async with append and remove(incident_id, posted_at=, entry_id=); RecordTimelineStore offloads each call; the sync body is _RecordTimelineStoreCalls, which RecordIncidentStore builds from the timeline table and calls inside its own thread, so severity entries are unchanged (their tests pass unedited). core/api.py exports build_timeline_store; the in-memory store follows. One parity suite.
- adapters/timeline_items.py: captured_entry_id. domain.py: CapturedMessage (read result, never stored).
- IncidentTranscriptReader gains read_message, read_permalink and people_posted_since, implemented on the Slack read client. slack_message_posted_at(message_id) is exported (not named in the plan): a removal derives the key's time without a read, with the parser read_message uses.
- README, incident-management.md Changes line.
Choices where the legacy capture raised an unhandled KeyError or IndexError, so there was no rendering to keep: a post without a user is named from its bot fields (as the transcript does), a profile without a real name falls back to the user id, a file without a link adds nothing. Text otherwise rendered as the legacy helpers do; a mention or author lookup that fails fails the read (as legacy).
For TASK-145.9.2.3: (1) these three become visible at its cutover and need listing as named changes; (2) TimelineEntry refuses an empty text, so a message that renders to nothing must be handled; (3) a connection error or timeout on the Slack client raises (only SlackApiError is classified, as in the other Slack reads), so the entry point's notice must cover it.
Evidence: ruff clean; import contracts 16 kept; fake coverage, settings-key ownership, package shape, test seams OK; mypy 32 errors in 10 files (baseline, none in touched code after fixing three of this change's own); pytest tests --ignore=tests/smoke: 8350 passed. About 235 net production lines, 6 files.
Human checks: none. Nothing to verify after the deploy.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Dark: async TimelineStore append and remove, captured_entry_id, read_message, read_permalink and people_posted_since in incident core.
<!-- SECTION:FINAL_SUMMARY:END -->
