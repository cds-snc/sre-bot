---
id: TASK-145.10.4.2
title: >-
  M3b Cut over the schedule flow to incident.postmortem and delete the legacy
  retro scheduling
status: Done
assignee: []
created_date: '2026-12-07T16:35:00Z'
updated_date: '2026-12-08T19:54:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.4.1
parent_task_id: TASK-145.10.4
priority: medium
ordinal: 569000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M3b, above M3a: the production cutover. plugin.py with the entry point incident.postmortem registers M3a's handlers; the nudge reads EnabledPlugins; the legacy retro flow, its listeners (archive_channel_action included) and the legacy calendar, holiday and slot-search code are deleted with their last caller. Named changes NC1-NC14 in the PR body. Human before merge: INCIDENT_POSTMORTEM__CALENDAR_ID non-empty in production; no Sentinel query relies on incident_retro_scheduled at the button press. Merges alone in a quiet window once M4a is submitted above it. Plan: TASK-145.10.4 section 2 (M3b), approved 2026-12-07 (human).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 incident.postmortem registers the schedule command, view, previews and nudge button through plugin.py; the legacy schedule_retro.py, its registrations, the incident_helper schedule branch and archive_channel_action with its archive_channel registration are deleted
- [x] #2 Pins pass with assertions unchanged except the named changes cited in the PR body (NC1-NC14 with kind and revert target)
- [x] #3 calendar_id required at registration; ci and base enablement keys set; boot test keeps entry points equal to contract (m)
- [x] #4 incident-management.md Postmortem availability paragraph written; INVENTORY.md rows updated
- [x] #5 ruff, mypy, the make checks and pytest tests --ignore=tests/smoke pass
- [x] #6 Legacy calendar and holiday code is deleted with its last caller: insert_event, get_freebusy, generate_unique_id (core/adapters/google_calendar.py), get_federal_holidays and postmortem/adapters/public_holidays.py, the legacy find_first_available_slot/identify_unavailable_users path, and their tests; the retro pin's holiday stub is rewired to InMemoryHolidayCalendar; the Calendar insert entry leaves outbound-clients.md's per-call num_retries=0 list; the postmortem plugin requires the [canada_holidays] tenant at boot
- [x] #7 The bridge registration of incident.postmortem.schedule in modules/incident/incident_helper.py is deleted and the plugin claims the id natively
- [x] #8 The stale notice shows the schedule button only while incident.postmortem is enabled (read from EnabledPlugins); decisions/incident-management.md (common/ action ids) states that a subdomain renders another plugin's control only while its owner is enabled
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-07 (human: split and OQ1 (a) as recommended). Layer section of TASK-145.10.4's plan; grounding (section 1), named changes NC1-NC14 (section 3), tests (section 4, [M3b]), assumptions (section 6), verification (section 7), blast radius and rollback (section 8) are there. F1: archive_channel_action is deleted here (dead-code rule).

M3b, TASK-145.10.4.2 (production cutover, above M3a, branch stack-m/task-145.10.4.2-cutover):
1. Commit 1, pins only (migration.md step 4): rename the retro pins :247 (refused calendar insert, NC1) and :215 (confirm_click, NC14) to test_legacy_only_*, assertions unchanged.
2. postmortem/plugin.py: register_requirements (slack.tenant, google_workspace.tenant, incident_postmortem.calendar_id, canada_holidays.tenant), register_slack_commands -> entrypoints/slack.register, register_i18n_resources -> texts.register_catalogue (drops the TODO at texts.py:29).
3. pyproject.toml entry point and contract (m); base.toml "incident.postmortem" = true, ci.toml false.
4. response's run_stale_nudge reads EnabledPlugins and passes schedule=is_enabled("incident.postmortem") (AC #8).
5. Deletions (section 1): the bridge and the three legacy registrations in incident_helper.py, archive_channel and archive_channel_action (finding F1, section 10), get_incident_document_id, schedule_retro.py, the legacy calendar, holiday and slot-search code and their tests, three strict seam entries, the lazy-import probe's schedule_retro; postmortem added to SLACK_COMMAND_HOOKIMPLS; the holiday stub rewired to InMemoryHolidayCalendar.
6. Pins edited with their NCs (retro surface :136-137, :146, :159, :175, :187, :235; archive surface :381, :399); the two test_legacy_only_* pins deleted.
7. Docs: incident-management.md Postmortem availability paragraph (AC #4), the common/ sentence (AC #8), :54 corrected, Changes line; outbound-clients.md:74 (six left); INVENTORY rows 56-59 and Totals; features/incident/README.md :21, response/README.md :151/:154, postmortem/entrypoints/__init__.py docstring.
Size: about 100 added and about 750 deleted production lines in about 16 files, of which about 7 are whole-file deletions; the file count is deletion-driven (a deletion-only PR is not bound by the gate); no exception asked for the added lines.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-07 on stack-m/task-145.10.4.2-cutover above M3a cf49e1dc (main ed9d1256), TDD: pins renamed first (tmp/task-145.10.4.2/pins.patch, its own commit), then the plugin, registration and requirements tests and the nudge test red, then code.
- plugin.py: register_requirements (slack.tenant, google_workspace.tenant, incident_postmortem.calendar_id, canada_holidays.tenant), register_slack_commands -> entrypoints/slack.register(registrar, registrar.service_scopes), register_i18n_resources -> texts.register_catalogue (its TODO dropped). Entry point incident.postmortem, contract (m), base.toml on, ci.toml off. A1 verified: both keys resolve through the slices host_configuration builds (unit test over the real slices; production/local config test now builds them too; production without INCIDENT_POSTMORTEM__CALENDAR_ID fails naming it).
- Nudge: run_stale_nudge reads EnabledPlugins.is_enabled(POSTMORTEM_PLUGIN) (common/vocabulary.py); tests/factories incident_scopes registers EnabledPlugins (default incident.response and incident.postmortem).
- Deleted: schedule_retro.py; the four legacy registrations, the bridge, the dispatcher's schedule branch; archive_channel_action and get_incident_document_id (is_incident_channel stays for modules/dev/incident.py until #1935); insert_event, get_freebusy, generate_unique_id; extract_google_doc_id (its only caller was get_incident_document_id; dead-code rule) and its two boundary tests; public_holidays.py and the legacy slot search; pytz (no importer left; uv remove, uv.lock drops only pytz) and its mypy override; their tests; two strict seam entries.
- Pins: retro surface rewired to the target's fakes (in-memory record store, conversation, attendee directory over it, InMemoryHolidayCalendar, the real Google Calendar adapters on a test calendar through the faked client factory, Sentinel at send_event), each edited assertion cites its NC; the two test_legacy_only_* pins deleted; archive surface schedule pins (:373, :399) edited (NC5, NC9). Finding: a legacy record not yet upgraded keeps no meeting reference (M2b D7): the booking stands and the next schedule retries; the pin states it. The attachment assertion checks the report's document id (identifying fact) instead of an exact URL.
- Docs: incident-management.md (Postmortem availability paragraph, common/ rule, postmortem row, Changes), outbound-clients.md (six num_retries=0 writes), people-and-accounts.md (attendee emails), INVENTORY (four rows out, one provider row, totals 12/7/19), both READMEs.
Evidence (from app/): ruff check . -> All checks passed!; make check-import-contracts -> 16 kept, 0 broken; check-settings-key-ownership OK; check-package-shape OK (2 baselined); check-test-seams OK (38 strict, 4 legacy); check-task-references OK (89 baselined); mypy -> Found 28 errors in 8 files (main: 30 in 9; the two gone were insert_event's), none in a touched file; pytest tests --ignore=tests/smoke -> 9263 passed, exit=0. Size: about 60 added and 780 deleted production lines.

Gates rerun after the M3a fix commit (Copilot thread on #1936, its own commit on M3a's branch in the block): mypy -> Found 28 errors in 8 files (unchanged); pytest tests --ignore=tests/smoke -> 9264 passed, exit=0.

2026-12-08 rebase onto main 7fcf3013 (#1935 and #1942 merged): both sides kept in the lazy probe test and incident-management.md (core/ paragraph from main with this PR's EnabledPlugins sentence; both Changes entries). modules/incident/incident_conversation.py (is_incident_channel only) and tests/modules/incident/test_incident_conversation.py are deleted: its last caller, modules/dev/incident.py, left with #1935 (rg over app/: no importer); the two import probes drop it.

2026-12-08 rebase onto main 17e36a57 (#1941 merged): people-and-accounts.md keeps both Changes lines.

Review (Copilot, two threads): (1) on a legacy record the reference write conflicts until the upgrade runs, so every later schedule replayed the booking key and posted a second notice and a second incident_retro_scheduled. MeetingScheduler.create now answers MeetingBooking(meeting, replayed); both adapters set replayed on the key's replay (Google: the 409 read back). schedule() writes the reference on a replay, logs postmortem_meeting_replayed and returns ALREADY_SCHEDULED with the meeting: one notice and one event per booked meeting. Tests: the service replay test now expects ALREADY_SCHEDULED, the reference written and one notice and event; a second schedule on a ConflictingStore posts and sends nothing more; parity and create tests assert replayed; the retro surface pins a second submission (the fake calendar now answers 409 on a used id and reads an event back, as Google does), which fails without the service change. (2) the pin module docstring now states behaviour and stubs only; NC citations stay at the assertions. ADR Postmortem availability paragraph and a Changes line.

Gates after the review commit (from app/): ruff check . -> All checks passed!; check-import-contracts 16 kept, 0 broken; settings-key-ownership, package-shape (2 baselined), test-seams (4 baselined), task-references (89 baselined) OK; mypy -> Found 28 errors in 8 files (none in a touched file); pytest tests --ignore=tests/smoke -> 9456 passed.

2026-12-08 rebase onto main 984fda85 (Lane B's #1944): outbound-clients.md keeps both Changes lines; range-diff otherwise identical. Gates: ruff All checks passed!; check-import-contracts 17 kept, 0 broken (#1944 added contract q); settings-key-ownership, package-shape, test-seams, task-references OK; mypy Found 28 errors in 8 files (none in a touched file); pytest tests --ignore=tests/smoke 9534 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
incident.postmortem registered (plugin.py, entry point, requirements incl. calendar_id and canada_holidays.tenant); the stale notice shows the schedule button only while the plugin is enabled (EnabledPlugins); the legacy retro flow, archive_channel_action, the legacy calendar, holiday and slot-search code, extract_google_doc_id and pytz deleted; pins edited with NC1-NC14; ADR and INVENTORY updated.
<!-- SECTION:FINAL_SUMMARY:END -->
