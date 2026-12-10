---
id: doc-17
title: Stack M handoff
type: guide
created_date: '2026-11-20T21:03:00Z'
updated_date: '2026-12-07T17:26:00Z'
---
## Stack

- Name: Stack M, incident/postmortem: the postmortem meeting rebuilt on an incident-owned scheduling port with an industry availability model and a meeting lifecycle (TASK-145.10, coordinator over 145.10.1-145.10.6), then the report draft moved into postmortem and scribe deleted (TASK-145.11).
- doc-2 line: "Legacy rebuild by surface": Stack M (TASK-145.10 -> TASK-145.11; TASK-138 superseded by the TASK-169 ruling). doc-11 row 18b, unit "Stack M", Lane A.
- Program plan: TASK-145.10's plan (rules, layer table with waits/blast radius/revert, decisions, NC1-NC10, ADR edits per layer). Rulings: TASK-145.10 comment of 2026-11-20 (human approval). 145.10 D6 "English first line" is superseded by decisions/languages.md (TASK-193): shared text (channel posts, the calendar event) in LanguagePolicy.shared_languages in the instance order; views and private replies in reply_languages. Label rule (languages.md, 2026-11-25): a label a platform caps (Slack modal title, button) shows the first language, an uncapped label (calendar event title) carries every language joined by " / ".
- Trunk `main`. Branches: stacked layers `stack-m/<task-id>-<slug>`; side PRs `task-<id>-<slug>` from an up-to-date `main`.
- Planning: the agent plans each layer in full at pickup (implementation-planning and backlog-task-workflow skills), writes it with `backlog task edit <id> --plan`, and stops for approval.
- Merges: squash, bottom-up, re-approval per layer after rebase; at least two stacked PRs open before any closes (stacked-pr-session skill); never merge the top layer while more layers are planned. M3 and M4b change production; each merges alone in a quiet window, one git revert. M4b merges soon after M3 (hand edits on the shared calendar are risky).
- Task status: the agent sets a layer Done once its PR is merged, every AC is checked and no human post-deploy step is open (rule of 2026-11-20).
- Never stage: `backlog/docs/doc-11*`, `doc-15*`, `backlog/docs/stacks/doc-16*`, `backlog/archive/docs/doc-6*`, `doc-8*`, `doc-9*`, `CDS Incident Management Handbook.md`, `Incident Response Runbook.md`, `large-scale-incident-analysis.md`, `access-vs-team-analysis.md`, `coordinated-incidents-executive-briefing.md`, `task-168-webhooks-*.md`, `.github/skills/` (untracked, not ours). Also left out of Stack M commits: `.claude/skills/delivery-session/SKILL.md` (modified) and `.claude/skills/delivery-session/change-notice.md` (untracked), present before the M2b session and not part of any layer.
- gh stack: `gh stack sync` aborts a rebase on conflict; use `gh stack rebase`, resolve, `gh stack rebase --continue`. Stash untracked files first (`git stash push --include-untracked -m ...`), pop after. Before any push or PR command, `gh pr list --head <branch> --state all`.

## Layers

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| M1 | TASK-145.10.1 verbatim move dissolving features/incident/scheduling/ | `stack-m/task-145.10.1-dissolve-scheduling` | #1884 | merged | merged 2026-11-25 17:26Z as 8696f5c7; TASK-145.10.1 Done (task-file edit rides with M2b's commit) |
| M2a | TASK-145.10.2 core MeetingScheduler + CalendarAvailability ports, Google Calendar adapters, fakes; integrations/canada_holidays, HolidayCalendar port, adapter, fake | `stack-m/task-145.10.2-meeting-scheduler-port` | #1885 | merged | TASK-145.10.2 stays In Progress on its two human checks (below) |
| M2b | TASK-145.10.3 postmortem availability model, settings, schedule service, views, EN/FR catalogue, Sentinel sink; core members/account_emails and MeetingRequest label | `stack-m/task-145.10.3-availability-model` | #1888 | merged | merged alone 2026-12-01 20:25Z as a989ff77 (squash of the PR's four commits) under the dark-layer exception, which closed the first Stack M; TASK-145.10.3 Done on main |
| M3a | TASK-145.10.4.1 dark: EnabledPlugins host value, the schedule handlers (unregistered), dispatch_action previews, the show meeting link | `stack-m/task-145.10.4.1-schedule-handlers` | #1936 | merged | merged 2026-12-07 18:39Z as a1052946, deployed; TASK-145.10.4.1 Done on main |
| M3b | TASK-145.10.4.2 cutover: plugin.py, entry point incident.postmortem, the nudge reads EnabledPlugins, legacy retro flow, archive_channel_action, legacy calendar/holiday/slot-search code, extract_google_doc_id, pytz and (after #1935) is_incident_channel with modules/incident/incident_conversation.py deleted, NC1-NC14 | `stack-m/task-145.10.4.2-cutover` | #1938 | merged | merged as 0522bbf4 (#1938), deployed 2026-12-09; TASK-145.10.4.2 Done on main |
| M4a | TASK-145.10.5 core incident-role check (IC, ops lead, postmortem owner; fallback declared_by); incident-management.md rule | `stack-m/task-145.10.5-meeting-role-check` | #1951 | merged | merged 2026-12-09 21:56Z as e4e6b4a6, deployed; TASK-145.10.5 Done on main |
| M4b | TASK-145.10.6 coordinator of M4b.1-M4b.3 (plan v2 approved 2026-12-09) | - | - | In Progress | Done when the three are merged |
| M4b.1 | TASK-145.10.6.1 dark: records `AttributePath` guards (contract, DynamoDB and in-memory stores), `IncidentStore.replace_reference` compare-and-set, the calendar adapter's deleted-key result coded NOT_FOUND; reliability.md and incident-management.md:44 | `stack-m/task-145.10.6.1-reference-guard` | #1962 | in review (62d0e89b, base main) | dark; may merge alone once reviewed, after #1960 (Stack D ruling) |
| M4b.2 | TASK-145.10.6.2 coordinator of M4b.2a and M4b.2b (plan approved 2026-12-09 with the program-scope assessment, OQ-A..OQ-G) | - | - | In Progress | Done when both are merged |
| M4b.2a | TASK-145.10.6.2.1 dark: `service/meeting.py` `meeting_state` and `reschedule` (role-checked with `[incident_postmortem] meeting_change_roles`; every current role holder must attend, calendar-only invitees invited, time-only patch unless replaced), `Attendee.account_id` optional, `incident_retro_rescheduled`, EN/FR keys, `TODO(TASK-191)`; implementation-planning split rule | `stack-m/task-145.10.6.2.1-reschedule-service` | #1964 | in review (67609f56, on #1962) | dark; Done ships with it; merges alone after #1962 is deployed |
| M4b.2b | TASK-145.10.6.2.2 the scheduled view and reschedule in Slack, booking by compare-and-set (a lost guard deletes its own new event), incident-management.md :34/:83, reliability.md compensation, people-and-accounts.md display | `stack-m/task-145.10.6.2.2-reschedule-view` | - | implemented 2026-12-10 above #1964 | production; Done ships with it; alone in a quiet window after #1964; H35 (dev-workspace check: root view refresh, stale If-Match refused) before merge |
| M4b.3 | TASK-145.10.6.3 cancel (confirm object, delete, remove by compare-and-set, incident_retro_cancelled), follow-up, booking key chain with max_meetings; ADR expansions line; DRAFT-8 archived | `stack-m/task-145.10.6.3-meeting-cancel-follow-up` | - | planned (outline approved) | production; alone in a quiet window; H17's live check (deleted id refused on insert) before merge |
| M5 | TASK-145.11 report draft into postmortem, scribe deleted | - | - | planned (outline) | waits on 145.9 (Stack L rows 18.L10b-L10d), 134 merged; re-plan at pickup |

## Position

- 2026-12-08, main 7fcf3013: M3a merged (a1052946); M3b #1938 is the only open layer, rebased by bundle (tmp/task-145.10.4.2/m3b-rebase-2026-12-08.bundle, 095ffdfb) onto main. The modules/incident/incident_conversation.py deletion rides with it (its last caller left with #1935).
- 2026-12-08, main 17e36a57: #1941 merged; M3b rebased again by bundle (tmp/task-145.10.4.2/m3b-rebase-2026-12-08b.bundle) with its review commit on top.
- 2026-12-08, later, main 984fda85: Lane B's #1944 merged; M3b rebased by bundle onto it (tmp/task-145.10.4.2/m3b-rebase-2026-12-08c.bundle; both outbound-clients.md Changes lines kept). It still conflicts with #1940 (incident-management.md and outbound-clients.md Changes lines) and #1205 (uv.lock): the second to merge rebases.
- 2026-12-09, main 6f3a1436: #1940 merged (Stack L2 closed); M3b rebased by bundle onto it (tmp/task-145.10.4.2/m3b-rebase-2026-12-09d.bundle, pushed by tmp/task-145.10.4.2/rebase-d.zsh): clean with main and every open PR but #1205 (uv.lock). Own venv: ruff, eleven make checks, mypy 28/8 (no touched file); the full pytest at 00:06 UTC failed the retro pin's delay bound (it counted days from the UTC date, the target from the [incident_core] date: NC7), fixed in a fourth commit; full pytest then green.
- 2026-12-09: M4a (TASK-145.10.5) built above M3b's 1b7a5575 and submitted; its submission opens M3b's quiet merge window (after the two pre-merge checks).
- Background agents: none.
- A legacy record (not upgraded) keeps no meeting reference after a booking (M2b D7): the booking stands, the next schedule replays the key and writes the reference again without a second notice or event; the show link and NC11 work on end-state records only until row 18.L12's upgrade runs.

- 2026-12-09, main 2e6eace5: M3b merged and deployed; M4a #1951 open (68d821df). M4b plan v2 approved (program-scope assessment: v1's lease and timeline kinds dropped) and split into M4b.1-M4b.3; M4b.1 implemented above #1951 in a clone, its PR opened from there.
- 2026-12-10, main e2846281: M4b.2b (TASK-145.10.6.2.2) implemented above #1964 in a clone: booking by compare-and-set (a new booking that lost to another meeting is deleted, a replay left; a conflict with the reference unchanged, a legacy record, keeps today's warn-and-stand), `prepare_reschedule` and `current_meeting`, the scheduled, reschedule and outcome views (`CHANGED` says the meeting changed meanwhile and the view beneath is refreshed with it as it now is), the handlers; incident-management.md, reliability.md (compensation), people-and-accounts.md (display).
- 2026-12-09: M4b.1 open as #1962 (3f5276ea). M4b.2 plan approved with a program-scope assessment (OQ-A..OQ-G) and split by the size gate into M4b.2a (dark, TASK-145.10.6.2.1) and M4b.2b (production, TASK-145.10.6.2.2); M4b.2a implemented above #1962 in a clone; #1962 may merge once M4b.2a is submitted.

## Next actions

1. **human**: review #1962 (M4b.1), #1964 (M4b.2a) and M4b.2b's PR; merge each alone, bottom first, after #1960.
2. **human**: record on TASK-145.10.2 the TASK-86 past-retro-event check and the live create/get/patch/delete on the dev calendar (A1, A2, A4), including whether an insert with a deleted event's id is refused (409): M4b.3's key chain relies on it. The agent then closes TASK-145.10.2.
3. **agent**: M4b.3 (TASK-145.10.6.3) above M4b.2b.
4. **human**: before M4b.2b merges, on the dev workspace (H35): open the scheduled view, Reschedule, submit, and confirm the view underneath shows the new time; in two windows, the second submission says the meeting changed meanwhile and the event moved once.

## Open decisions

M3 (TASK-145.10.4) plan, 2026-12-07, **approved** (human, as recommended: the split and OQ1 (a)): the split by production impact (2026-11-16 ruling) into M3a TASK-145.10.4.1 (dark: EnabledPlugins host value, the schedule handlers unregistered, dispatch_action, the show link) and M3b TASK-145.10.4.2 (the cutover: plugin.py, entry point, nudge wiring, deletions), 145.10.4 the coordinator; OQ1 the host value EnabledPlugins (recommended) over a common/ contribution point, which waits on the plugins.md :47 vs incident-management.md :56 conflict (proposed owner TASK-147.7). archive_channel_action is deleted in M3b (dead-code rule; TASK-145.13 keeps only the scoped aliases). Ruling 2026-12-01 (human): the task-id guard split out as #1926 (merged); #1888 merged alone (dark-layer exception), so M3 opens a new stack from main; M3 is taken right after 18.L11. Rulings: TASK-145.10 comment of 2026-11-20; M2a OQ1-OQ6 approved as revised 2026-11-25 (TASK-145.10.2); M2b plan approved as written 2026-11-25 (TASK-145.10.3 comment), with the human's rulings: every policy, tuning and bound value a typed [incident_postmortem] setting (holiday_lookup_failure proceed|refuse, default proceed); an existing meeting is shown and booking refused (modify = M4b); a meeting deleted outside the bot is recreated by the next schedule (key <incident_id>:postmortem:after:<deleted id>).
Pending human checks:
- Still open after #1885 merged: TASK-86 past-retro-event check; one live create/get/patch/delete on the dev calendar (A1, A2, A4).
- TASK-183 checklist: the delegated Workspace user owns "SRE - IFS Group Calendar"; people's sharing reduced to "See all event details".
- Before M3 merges: INCIDENT_POSTMORTEM__CALENDAR_ID non-empty in production (boot requires it); no Sentinel query reads the schedule-button event (incident_retro_scheduled now fires per booking, NC5 extended).

M4b (TASK-145.10.6) plan v2, 2026-12-09, **approved** (human, as recommended, after a program-scope assessment against the ADRs, the open backlog docs, the prior rulings and cited sources; full text on TASK-145.10.6's comment and the subtasks): OQ1 optimistic concurrency on the reference (records `AttributePath` guard, `replace_reference`), no lease; OQ2 cancel removes the reference, booking walks the key chain (M2a OQ3 generation, derived; `max_meetings`); OQ3 `meeting_change_roles` (IC, OL, PO) for reschedule, cancel and follow-up, any member books when no upcoming meeting exists; OQ4 reschedule keeps invitees unless replaced; OQ5 settled (TASK-34); OQ6 no timeline kinds, `incident_retro_rescheduled`/`_cancelled` log events, TASK-191 maps them; OQ7 split M4b.1-M4b.3; OQ8 the ADR's DRAFT-8 expansions line fixed and DRAFT-8 archived in M4b.3.

M4b.1 review fixes (#1962 Copilot threads, 2026-12-09): the records contract states that a guard expecting `None` holds on an absent attribute and on a stored null, at the top level and at an `AttributePath` (both stores already behaved so; DynamoDB's guard is `attribute_not_exists OR = null`, PostgreSQL's `#>>` reads both as NULL); `replace_reference` writes remove the map, never store a null, so M4b.2 and M4b.3 see no difference. An `AttributePath` equals and hashes only as a path, so one `expected` mapping holds a dotted top-level name and the nested guard as two guards. The calendar adapters' docstrings say a deleted key is a permanent NOT_FOUND.

M4b.2a review fix (#1964 Copilot thread, 2026-12-09): two reschedules at once end with one move. `ScheduledMeeting.version` (Calendar's etag) and `MeetingScheduler.patch(..., if_version=)`: the adapter sends `If-Match`, a 412 is `WRITE_CONFLICT`, and `reschedule` answers `RescheduleState.CHANGED` with nothing posted or sent. This closes the M4b.2 OQ-G deferral in the dark layer; M4b.2b renders `CHANGED`, and H35 adds a live check that Calendar refuses a stale `If-Match` on events.patch (Google documents it for update and delete, not patch by name).

## Planning queue

- 145.10.6.2 (M4b.2) and 145.10.6.3 (M4b.3): outlines approved 2026-12-09; steps refined at pickup.
- 145.11 (M5): outline; re-plan at pickup after 145.9.4 merges.
