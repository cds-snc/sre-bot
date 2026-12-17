---
id: TASK-145.12.2
title: >-
  Incident list becomes write-only: list reads the open index; sheet import and
  dev incident commands deleted
status: Done
assignee:
  - '@me'
created_date: '2026-11-09T19:06:00Z'
updated_date: '2026-12-01T21:34:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.7.10
  - TASK-145.9.2
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.12
priority: medium
type: feature
ordinal: 520000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L L11 (outline in TASK-145.12's plan). /sre incident list active and stale read IncidentStore.list_open; the duplicate-row check is removed; get_incidents_from_sheet and the remaining dev incident commands (list) are deleted with their callers, registrations and tests (the last legacy readers of the sheet). After deploy the human reruns the job (dry run, then apply) and records it (row 18.L12).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 No code reads the incident list sheet as input to a decision; no code writes a legacy-shape item; /sre incident list and stale are retired (migration.md step 4 kinds (c) and (d), 30-day usage 0) and answer a bilingual pointer that logs the use; nothing is read, posted or written
- [x] #2 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN 2026-12-01, revision 2 after the program-scope assessment (grounded at 8038fcb2: #1924 on main 9d8d9f32). Proposed, AWAITING HUMAN APPROVAL. Branch stack-l2/task-145.12.2-list-write-only, above #1924. Revision 1 (rebuild list and stale with an activity check in a modal) is withdrawn: it conflicted with three ADR rules (section 2).

## 1. Re-grounded state
- Nothing reads the list sheet as input: the import and the duplicate-row check left with 18.L9b.1; google_sheets.py:48 only locates a row by its key (workplace-systems.md rule 5 allows it).
- modules/incident/incident_helper.py: :208 handle_list (`active` is a stub, :226; `stale`, :228; bare and `--stale` answer the help, :231), :320 handle_legacy_stale (announced end 2025-11-01), :328 stale_incidents over integrations/slack/channels.py:50 get_stale_channels (channel names, no bound). Its only users are that path; fetch_user_details stays (schedule_retro.py:87). parse_incident_datetime_string (:385) and convert_timestamp (:395) have no caller but tests.
- No pin and no INVENTORY row covers list or stale. incident-management.md's response/ row (:52) lists no listing surface.
- db_operations.list_incidents has one caller, modules/dev/incident.py:20 (`/sre dev incident`, local only).
- list_open's production reader is the stale nudge (service/nudge.py:94), which posts in each quiet open incident's channel daily.

## 2. Program-scope assessment
| Question | Covered by | Result |
| --- | --- | --- |
| OQ1 retire or rebuild | migration.md step 4 (c), (d) and Consequences (parity trap); precedents TASK-145.8.4 OQ4, TASK-145.8.6; TASK-189 AC #3 uses the same test | Covered. CONFLICT with parent AC #3 and the description (list reads list_open): human call. GAP: the window. The ADR says "a check of its use in production logs"; observability.md:20 and terraform/ecs.tf:92 keep logs 30 days, so a 90-day count cannot be made from this log group |
| OQ2 what active means | vocabulary is_open (every status but Closed), list_open (TASK-145.5.4 AC #2); TASK-189 may change what Closed means | Covered: open = list_open |
| OQ3 bare list | migration.md step 4: an addition needs an explicit ruling | Covered; moot when list is retired |
| OQ4 split, AC moves | migration.md step 5 (deletion layer), delete-dead-code; reports already go to TASK-145.13 (doc-11 18.L12, human 2026-11-26) | Covered; AC #2 contradicts that row |
| OQ5 18.L12's wait | incident-management.md Migration rule 6 (rerun after the last legacy writer); deployment.md Capacity and Tolerated | Covered. Rule 6's condition is met: the dev writers and the import left with TASK-145.7.10.1 (#1901) and no module writes an incident item; README "Rerun rule" and rule 6 still name this task: stale text |
Conflicts in revision 1: joining a channel from a read (incident-management.md "joining is a step of a write that needs membership"; Slack's bot tokens read only conversations they are members of, https://docs.slack.dev/reference/methods/conversations.history/); minutes of work in a handler (transport-slack.md "anything slower than a few seconds goes through the queue", QueueService is TASK-34, To Do); a cut list (cloud-portability.md contract 4: a user-facing listing pages on an index query; AIP-158 "must provide pagination at the outset", https://google.aip.dev/158; RecordQuery has a limit and no cursor).
Visibility GAP: a listing is a new incident read path. authorization.md:91 asks every new command to declare its permissions (TASK-131, not built) and TASK-165.2 AC #4 makes every incident read path enforce the visibility policy. OWASP: deny by default, check every request (https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
Practice read: https://docs.rootly.com/integrations/slack/commands (`/rootly list`, up to 10 active, from a summary of the page; inactivity is a reminder, not a list), https://docs.firehydrant.com/docs/slack-commands (`/fh list`), https://docs.incident.io/incidents/private-incidents ("Everyone else can't see the incident at all"; dashboards hide private ones by default), https://docs.pagerduty.com/integrations/slack-integration-guide/slack-user-guide (no listing command in the part read). None states how a list command treats private incidents. Feature parity: instrumentation "could allow you to avoid unnecessary work based on data"; the page adds that asking users re-introduces the change being avoided (https://martinfowler.com/articles/patterns-legacy-displacement/feature-parity.html).

## 3. Decision (recommended): retire list and stale, with a pointer
Branch D. `/sre incident list` (every form) and `/sre incident stale` are retired, kind (d) and (c), once the usage query (section 4) shows no `list stale` and no `stale`. Both answer a bilingual pointer (as `/sre incident updates` does, TODO(TASK-145.13)): the daily notice in each quiet incident's channel, the incident list sheet for the rest. The pointer also logs the retired command, so a rare user shows up after the 30-day window. Listing comes back once, with a policy: the HTTP list of TASK-165.2 AC #2 and a Slack listing over it.
Branch R (only if someone used it): `list` alone, every open record from the open index, newest first, no activity read, no join, channel mentions and no titles, ephemeral message; `stale` points to the daily notice. Needs your explicit addition ruling, a visibility rule until 165.2 (proposed: the mention only, since Slack shows a viewer without access an unclickable `private channel` label, https://docs.slack.dev/messaging/formatting-message-text/), and a cursor on RecordQuery or an explicit contract-4 exception for a bounded view that states how many are not shown. Re-planned in full before any code.

## 4. Usage check (human; a control query first)
1. Control: `filter @message like /sre_incident_command_received/ | stats count(*) as n, min(@timestamp) as first, max(@timestamp) as last`. Zero rows here means the check is invalid, not that the command is unused: widen the time range to the whole retention and look at `filter @message like /incident/` for the current event name.
2. Count: `filter @message like /sre_incident_command_received/ | parse @message '"args": [*]' as a | stats count(*) as n by a | sort n desc`. Read `list ...` and `stale` rows.
3. Cross-check (logged by the Slack bridge before the helper): `filter @message like /"event": "command_received"/ and @message like /"command": "incident"/ | parse @message '"text": "*"' as t | stats count(*) as n by t | sort n desc`.
Log shape verified by rendering the production pipeline: {"args": ["list", "--stale"], "event": "sre_incident_command_received", ...}. Each deploy before 18.L10b.4 still logged it; commands now owned by plugins (status, roles, close, show, summarize) do not reach it, so rows for those are absent by design. The filter of revision 1 (event = ..., args.0 = ...) returned nothing on 2026-12-01 (human); it is inconclusive until query 1 returns a row.
The window is at most 30 days, against 90 in TASK-145.8.4 and TASK-145.8.6 (their counts could not cover more than the retention in force then, not re-checked). A rare command can be missed: the pointer and its log line are the mitigation.

## 5. Steps (Branch D; TDD)
Commit 1 pins the legacy surface (test_incident_list_surface.py, test_legacy_only_*; INVENTORY rows for list and stale). Commit 2:
1. incident_helper.py: `list` and `stale` answer the pointer and log incident_list_retired_command (user, channel); delete handle_list, handle_legacy_stale, stale_incidents, channel_item, INCIDENT_CHANNELS_PATTERN, the help lines, parse_incident_datetime_string, convert_timestamp, unused imports.
2. integrations/slack/channels.py: delete get_channels, get_stale_channels, get_messages_in_time_period and their tests.
3. Pins become test_incident_list_retired_surface.py (pointer, nothing read, posted or written); the forwarding pin in test_slack_command_registration_surface.py uses `incident products`.
4. ADRs: migration.md step 4 (the usage check: window = log retention, control query, recorded query and dates; a retired surface in a short window answers a logged pointer until the contract task); incident-management.md (tolerated :138 closed, rule 6 and README Rerun rule name TASK-145.7.10.1 and #1901 as the last writers, Changes line). 
18.L11.1 = TASK-145.12.4 (new subtask, deletion only, above it): modules/dev/incident.py and its registration, locales keys, db_operations.py, tests, aws_platform_seam_consumers.txt:16, configuration.md :121 and incident-management.md :140, the two pins that name them.
AC changes proposed (need your yes): #1 "list reads list_open" becomes "list and stale answer a logged pointer" and its db_operations part goes to TASK-145.12.4; #2 (rerun reports) goes to TASK-145.13; parent AC #3 reworded likewise. Kept: no code reads the sheet.

## 6. Tests, blast radius, gates
Tests: the pins above; unit tests for the pointer (both languages, log line) in test_incident_helper.py. Blast radius: two retired commands; one revert restores them; no stored data, terraform or environment name. Gates as CLAUDE.md, once, at the end, under the shared lock; make checks include check-task-references and check-aws-platform-seam. User announcement: yes (list and stale are gone, what replaces them). Change notice: 18.L11.1, one line for contributors. Domain-model evolution: not applicable (no entity change).
Size: about 60 added, 250 deleted production lines in 18.L11; deletion-only in 18.L11.1.

## 7. Assumptions
A1 no other code posts to the retired forms (rg before deleting). A2 legacy_sre_web_client_seam may be removable (Lane B hand-off 2026-11-30 (a)): not in this task. A3 the log retention in the live group equals terraform/ecs.tf (not checked live).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-01 on stack-l2/task-145.12.2-list-write-only above #1924, two commits (pins on legacy, then the retirement). /sre incident list (every option) and /sre incident stale answer a bilingual pointer and log incident_list_retired_command; the help drops both; get_channels, get_stale_channels, get_messages_in_time_period, two dead date helpers and their tests are deleted; migration.md usage-check rule; incident-management.md tolerance closed and rule 6 updated. Evidence: ruff clean; make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references, check-aws-platform-seam ok; mypy 30 errors in 9 files (recorded baseline 32/10); full pytest: 9160 passed, 154 warnings in 295.95s (0:04:55). No DoD item open for the human.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-16T15:51:00Z

---

2026-11-16 (human, TASK-145.8.4 OQ4): decisions/migration.md step 4 amended (rides with L6b): a cutover changes behaviour only as a named change of kind (a) legacy bug no pin asserts, (b) behaviour an accepted end-state ADR replaces, (c) expired deprecated form after a usage check, (d) retired surface; additions only by an explicit plan ruling. At planning, classify each behaviour change of this task by kind, pin it (test_legacy_only_* or edited pin citing the ruling) and list it in the PR body.

---

created: 2026-11-17T20:56:00Z

---

2026-11-17 (TASK-145.8.3 OQ8): the legacy sheet-status writer (incident_folder.update_spreadsheet_incident_status, return_channel_name, channel_slug) is deleted by TASK-145.8.3 with its last caller; the status cell moves through the list projection (change_status). Nothing of it is left for this task.

---

created: 2026-11-26T19:33:00Z

---

2026-11-26 (human, TASK-145.7.10 OQ1): dev add-incident and load-incidents, create_missing_incidents and add_new_incident_to_list move to TASK-145.7.10.1 (deleted with app/models/incidents.py, kind (d)); this task keeps the sheet read, the list cutover and the remaining dev incident commands. Re-ground at pickup with rg.

---

created: 2026-11-27T19:09:00Z

---

2026-11-27 (TASK-145.7.10.1, 18.L9b.1): the sheet import is deleted there with the dev commands: incident_folder get_incidents_from_sheet, complete_incidents_details, get_incident_details, create_missing_incidents, channel_id_from_link, add_new_incident_to_list and list_incident_folders, and db_operations get_incident_by_channel_id and lookup_incident (no caller left). This task's remaining scope: dev list (modules/dev/incident.py list_incidents, the last db_operations reader for incident data) and the list as a write-only projection; AC #1 is checked against what remains.

---

created: 2026-12-01T20:37:00Z

---

2026-12-01 usage check (human, Logs Insights on /ecs/sre-bot-app, sre_incident_command_received): control 43 rows, first 2026-11-12 12:47, last 2026-11-24 17:40; split by args: list 0, stale 0; help 12, show 9 (a plugin command since #1867, 2026-11-25), schedule retro 4, bare 3, update 2, create 2, create new 1, Summarize 2, summary 1, update-status 1, severity update sev5 1, status update Sev 5 1, status Sev 5 1, update Severity: Sev 5 1, roles manage 1, role manage 1 (sum 43). The control proves the query matches. Rows cover about 12 days, not 30; the selected time range was not stated. Open: one per-day query to confirm the range and the gap after 2026-11-24.

---

created: 2026-12-01T20:49:00Z

---

2026-12-01 per-day usage (human): the window is about 30 days (2026-11-02 on); helper calls 56 in all (1+6+2+2+2 before 2026-11-12 = 13, then 43), each with one bridge line, so both log lines agree every day and the helper line did not stop on its own. No rows after 2026-11-24. HEAD still logs both events for list, stale, help and list --stale (run through the pin harness). Open: the args split over the full window (total must read 56), and whether production logged other events after 2026-11-24.

---

created: 2026-12-01T21:05:00Z

---

2026-12-01 usage result, final (human, Logs Insights, range 1 month, /ecs/sre-bot-app): args split totals 56, equal to the control, with 0 list and 0 stale (list --stale included: args are logged before flag parsing). Production logged events every day from 2026-11-01 to 2026-12-01 (9,878 on the partial first day, about 39,500 to 67,300 on the others), so the silence after 2026-11-24 is absence of use of the legacy dispatcher, not a log gap (status, roles, close, show and summarize reach plugins, as they were cut over). OQ1 answered by the rule in the plan: retire, kind (d)/(c), with the logged pointer. Window: about 30 days, the log retention. Also seen: help 15, show 11, schedule retro 8 (and retro schedule 1), bare 4, Summarize 2 (capital, not matched), four severity attempts at level 5. Plan revision 2 still awaits approval.

---

created: 2026-12-01T21:14:00Z

---

2026-12-01 (human): plan revision 2 APPROVED with the AC changes: #1 reworded (retire with a logged pointer), its db_operations part to TASK-145.12.4, old #2 (rerun reports) to TASK-145.13; parent AC #3 reworded; TASK-145.12.4 and the on-demand billing task created; 18.L12 waits on the billing task instead of this one.

---

created: 2026-12-01T21:30:00Z

---

2026-12-01: rebased with #1924 onto main 07703965 (#1888 merged meanwhile); gates on the rebased tree: ruff and the six make checks ok, mypy 30/9, pytest 9289 passed.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
/sre incident list and stale retired with a bilingual, logged pointer (migration.md step 4 kinds d and c; 30-day usage 0 of 56). Channel-name listing code deleted; ADR usage-check rule added.
<!-- SECTION:FINAL_SUMMARY:END -->
