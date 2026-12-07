---
id: TASK-145.10.4.2
title: >-
  M3b Cut over the schedule flow to incident.postmortem and delete the legacy
  retro scheduling
status: To Do
assignee: []
created_date: '2026-12-07T16:35:00Z'
updated_date: '2026-12-07T16:35:00Z'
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
- [ ] #1 incident.postmortem registers the schedule command, view, previews and nudge button through plugin.py; the legacy schedule_retro.py, its registrations, the incident_helper schedule branch and archive_channel_action with its archive_channel registration are deleted
- [ ] #2 Pins pass with assertions unchanged except the named changes cited in the PR body (NC1-NC14 with kind and revert target)
- [ ] #3 calendar_id required at registration; ci and base enablement keys set; boot test keeps entry points equal to contract (m)
- [ ] #4 incident-management.md Postmortem availability paragraph written; INVENTORY.md rows updated
- [ ] #5 ruff, mypy, the make checks and pytest tests --ignore=tests/smoke pass
- [ ] #6 Legacy calendar and holiday code is deleted with its last caller: insert_event, get_freebusy, generate_unique_id (core/adapters/google_calendar.py), get_federal_holidays and postmortem/adapters/public_holidays.py, the legacy find_first_available_slot/identify_unavailable_users path, and their tests; the retro pin's holiday stub is rewired to InMemoryHolidayCalendar; the Calendar insert entry leaves outbound-clients.md's per-call num_retries=0 list; the postmortem plugin requires the [canada_holidays] tenant at boot
- [ ] #7 The bridge registration of incident.postmortem.schedule in modules/incident/incident_helper.py is deleted and the plugin claims the id natively
- [ ] #8 The stale notice shows the schedule button only while incident.postmortem is enabled (read from EnabledPlugins); decisions/incident-management.md (common/ action ids) states that a subdomain renders another plugin's control only while its owner is enabled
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
