---
id: TASK-145.9.2.3
title: Cut over floppy-disk timeline capture to incident.response
status: Done
assignee: []
created_date: '2026-11-30T14:58:00Z'
updated_date: '2026-11-30T16:38:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.2.2
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 558000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.3, production. Steps in TASK-145.9.2's plan, section 3, L10b.3 (approved 2026-11-30, OQ2, OQ3 and OQ9 settled); named changes N1-N3, N10 and N11.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The capture pins pass; only the assertions of named change N1 are edited, citing the ruling
- [x] #2 Capture and removal write the record and the report through core; the legacy capture handlers, incident_document.py and their tests are deleted
- [x] #3 The report's document read is classified (404 NOT_FOUND, 403 UNAUTHORIZED, timeout TIMEOUT) and incident-management.md's report-errors line drops the exception
- [x] #4 ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Production: floppy-disk capture and removal are incident.response's (service/capture.py, entrypoints/slack_capture.py). Record first, a failed record write stops, the report follows; claim on the event id (incident.response:timeline_capture:<event_id>) completed on success, freed on failure or a raised error; an in-progress or completed claim is silent; a missing report is REPORT_SKIPPED with its own text; a lookup failure answers the neutral text (an ambiguous or unreadable incident, where the conversation is known to be one, answers the failed text). A raised error (connection, timeout) sends the unconfirmed notice and goes on to Bolt. fetch_document_snapshot returns OperationResult (404 NOT_FOUND, 403 UNAUTHORIZED, timeout TIMEOUT, unusable answer DOCUMENT_UNREADABLE); after a write was sent the write's own result stands.
Named changes: N1 (b), N2 (b), N3 (a) as planned. N10 (a): a bot post without a user is saved under its bot name, an author without a real name under the user id, a file without a link adds nothing (an unhandled error before; no pin asserted it; three surface pins added). N11 (b, not in the approved plan; confirmed by the human 2026-11-30): a message that renders to no text is saved with its link as the text, because TimelineEntry requires text (legacy wrote an entry with an empty text). Also: a reaction on a non-message item, or with a malformed ts, is ignored with an info log (legacy raised or notified).
N10 assessment (2026-11-30, the human asked for a program-scope answer): no ADR said who authors a captured message nobody posted; migration.md step 4 (a) covers the crashes; precedent TASK-145.8.8's transcript reader names a bot post by username, bot profile, then bot id; TASK-200, TASK-147.1 and DRAFT-6 did not cover author or content fidelity; Slack documents username, bot_id and bot_profile for a post without a user (docs.slack.dev/reference/events/message/bot_message) and a file_access check_file_info stub without urls (docs.slack.dev/reference/objects/file-object); Rootly and incident.io do not document it. Human: fix the bugs if possible, expect the behaviour to be adjusted by the design session. So: fixed, the rule recorded in incident-management.md (Captured message), and an AC added to TASK-200.
Deleted: the two matched and two ack-only legacy listeners, the capture handlers and text helpers, incident_document.py, its tests, test_incident_timeline_update.py (behaviours covered in core; multi-line, punctuated-name and split-run cases ported), integrations/slack/users.py replace_user_id_with_handle (no caller left), locales/incident.*.yml (held only the timeline keys). Kept: is_incident_channel and get_incident_document_id (schedule_retro, dev), the archive_channel ignore branch (TASK-145.9.2.4).
Pins: all existing capture pins pass; one edited (N1: no Slack call in a channel without a record); the harness gives each event its own event id, since a claim now keys on it. Legacy registration pin: no event listener.

Evidence: ruff clean; import contracts 16 kept; fake coverage, settings-key ownership, package shape, test seams (47 strict, 7 legacy) OK; mypy 32 errors in 10 files (baseline, none in touched code); pytest tests --ignore=tests/smoke: 8332 passed. No terraform, IAM, SSM or env-name change. No post-deploy check: the pins drive the real adapters through Bolt dispatch. No open human check.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Floppy-disk capture and removal run in incident.response: record first, report after, claimed per event; the report read is classified and the legacy capture is deleted.
<!-- SECTION:FINAL_SUMMARY:END -->
