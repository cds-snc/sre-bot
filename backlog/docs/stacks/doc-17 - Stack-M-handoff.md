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
| M3b | TASK-145.10.4.2 cutover: plugin.py, entry point incident.postmortem, the nudge reads EnabledPlugins, legacy retro flow, archive_channel_action, legacy calendar/holiday/slot-search code, extract_google_doc_id, pytz and (after #1935) is_incident_channel with modules/incident/incident_conversation.py deleted, NC1-NC14 | `stack-m/task-145.10.4.2-cutover` | #1938 | in review | the only open layer, base main; 2026-12-08 rebased by bundle onto main 17e36a57 (#1941 merged; both Changes lines kept in people-and-accounts.md), then a review commit for Copilot's two threads (a booking replay posts no second notice and sends no second event; the pin's docstring states behaviour and stubs only), both threads answered and resolved; Done ships with it; 2026-12-09 rebased by bundle onto main 6f3a1436 (#1940 merged: incident-management.md keeps the list rebuild and the EnabledPlugins sentence, outbound-clients.md counts nine `num_retries=0` writes, both Changes lines kept); production-changing: merges alone in a quiet window once M4a is submitted above it, after the two pre-merge checks; conflicts with #1205 (uv.lock): the second to merge rebases |
| M4a | TASK-145.10.5 core incident-role check (IC, ops lead, postmortem owner; fallback declared_by); incident-management.md rule | `stack-m/task-145.10.5-meeting-role-check` | opened by tmp/task-145.10.5/pr.zsh | in review: plan and OQ1 (a) approved 2026-12-09 (the declarer is commander for now; an on-call-named commander waits on TASK-146.3); implemented: core check_incident_role, INCIDENT_ROLE_REQUIRED, incident-management.md Who may change what; Done ships with it | dark until M4b; merges only once M4b is submitted above it |
| M4b | TASK-145.10.6 meeting lifecycle: claim before booking, scheduled view (Reschedule, Cancel, Close; Recreate when missing), reschedule (events.patch), cancel, follow-up after the end, timeline kinds, audit | `stack-m/task-145.10.6-...` | - | planned (outline) | "missing" wording changed 2026-11-25 (recreated by the next schedule, M2b rule); confirm a clear-reference store operation at pickup; A1 result decides a "same time" option |
| M5 | TASK-145.11 report draft into postmortem, scribe deleted | - | - | planned (outline) | waits on 145.9 (Stack L rows 18.L10b-L10d), 134 merged; re-plan at pickup |

## Position

- 2026-12-08, main 7fcf3013: M3a merged (a1052946); M3b #1938 is the only open layer, rebased by bundle (tmp/task-145.10.4.2/m3b-rebase-2026-12-08.bundle, 095ffdfb) onto main. The modules/incident/incident_conversation.py deletion rides with it (its last caller left with #1935).
- 2026-12-08, main 17e36a57: #1941 merged; M3b rebased again by bundle (tmp/task-145.10.4.2/m3b-rebase-2026-12-08b.bundle) with its review commit on top.
- 2026-12-08, later, main 984fda85: Lane B's #1944 merged; M3b rebased by bundle onto it (tmp/task-145.10.4.2/m3b-rebase-2026-12-08c.bundle; both outbound-clients.md Changes lines kept). It still conflicts with #1940 (incident-management.md and outbound-clients.md Changes lines) and #1205 (uv.lock): the second to merge rebases.
- 2026-12-09, main 6f3a1436: #1940 merged (Stack L2 closed); M3b rebased by bundle onto it (tmp/task-145.10.4.2/m3b-rebase-2026-12-09d.bundle, pushed by tmp/task-145.10.4.2/rebase-d.zsh): clean with main and every open PR but #1205 (uv.lock). Own venv: ruff, eleven make checks, mypy 28/8 (no touched file); the full pytest at 00:06 UTC failed the retro pin's delay bound (it counted days from the UTC date, the target from the [incident_core] date: NC7), fixed in a fourth commit; full pytest then green.
- 2026-12-09: M4a (TASK-145.10.5) built above M3b's 1b7a5575 and submitted; its submission opens M3b's quiet merge window (after the two pre-merge checks).
- Background agents: none.
- A legacy record (not upgraded) keeps no meeting reference after a booking (M2b D7): the booking stands, the next schedule replays the key and writes the reference again without a second notice or event; the show link and NC11 work on end-state records only until row 18.L12's upgrade runs.

## Next actions

1. **human**: push M3b's rebase (tmp/task-145.10.4.2/rebase-d.zsh) and M4a (tmp/task-145.10.5/pr.zsh); request human reviews of #1938 and M4a.
2. **human**: record on TASK-145.10.2 the TASK-86 past-retro-event check and the live create/get/patch/delete on the dev calendar (A1, A2, A4). The agent then closes TASK-145.10.2.
3. **human**: before M3b merges: INCIDENT_POSTMORTEM__CALENDAR_ID non-empty in production and no Sentinel query on the press event.
4. **agent**: plan M4b (TASK-145.10.6) above M4a when Lane A reaches it; M3b merges alone in a quiet window once M4a is submitted, after the two pre-merge checks below.

## Open decisions

M3 (TASK-145.10.4) plan, 2026-12-07, **approved** (human, as recommended: the split and OQ1 (a)): the split by production impact (2026-11-16 ruling) into M3a TASK-145.10.4.1 (dark: EnabledPlugins host value, the schedule handlers unregistered, dispatch_action, the show link) and M3b TASK-145.10.4.2 (the cutover: plugin.py, entry point, nudge wiring, deletions), 145.10.4 the coordinator; OQ1 the host value EnabledPlugins (recommended) over a common/ contribution point, which waits on the plugins.md :47 vs incident-management.md :56 conflict (proposed owner TASK-147.7). archive_channel_action is deleted in M3b (dead-code rule; TASK-145.13 keeps only the scoped aliases). Ruling 2026-12-01 (human): the task-id guard split out as #1926 (merged); #1888 merged alone (dark-layer exception), so M3 opens a new stack from main; M3 is taken right after 18.L11. Rulings: TASK-145.10 comment of 2026-11-20; M2a OQ1-OQ6 approved as revised 2026-11-25 (TASK-145.10.2); M2b plan approved as written 2026-11-25 (TASK-145.10.3 comment), with the human's rulings: every policy, tuning and bound value a typed [incident_postmortem] setting (holiday_lookup_failure proceed|refuse, default proceed); an existing meeting is shown and booking refused (modify = M4b); a meeting deleted outside the bot is recreated by the next schedule (key <incident_id>:postmortem:after:<deleted id>).
Pending human checks:
- Still open after #1885 merged: TASK-86 past-retro-event check; one live create/get/patch/delete on the dev calendar (A1, A2, A4).
- TASK-183 checklist: the delegated Workspace user owns "SRE - IFS Group Calendar"; people's sharing reduced to "See all event details".
- Before M3 merges: INCIDENT_POSTMORTEM__CALENDAR_ID non-empty in production (boot requires it); no Sentinel query reads the schedule-button event (incident_retro_scheduled now fires per booking, NC5 extended).

## Planning queue

- 145.10.6 (M4b): outline; plan in full at pickup (it calls check_incident_role before each meeting change; the roles setting and the refusal keys ride with it).
- 145.11 (M5): outline; re-plan at pickup after 145.9.4 merges.
