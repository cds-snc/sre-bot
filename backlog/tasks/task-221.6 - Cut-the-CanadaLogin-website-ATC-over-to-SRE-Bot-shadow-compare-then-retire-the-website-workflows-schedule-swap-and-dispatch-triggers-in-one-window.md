---
id: TASK-221.6
title: >-
  Cut the CanadaLogin website ATC over to SRE Bot: shadow-compare, then retire
  the website workflow's schedule, swap and dispatch triggers in one window
status: To Do
assignee: []
created_date: '2026-12-15T21:50:00Z'
updated_date: '2026-12-17T14:32:00Z'
labels:
  - oncall
dependencies:
  - TASK-221.5
references:
  - >-
    https://github.com/cds-snc/canadalogin-static-website/blob/main/.github/workflows/atc-rotation.yml
parent_task_id: TASK-221
priority: medium
ordinal: 620000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. Two writers must never compete for who is on ATC. Today cds-snc/canadalogin-static-website .github/workflows/atc-rotation.yml posts the Monday announcement by webhook (cron 13:00 UTC, which drifts an hour with daylight saving) and records swaps from workflow_dispatch and a repository_dispatch "rotation-swap" event; SRE Bot separately sets @canadalogin-website-atc. Once TASK-221.2 to .5 are live, SRE Bot is the only source of assignment, usergroup and announcement.

STEPS. Shadow: compare SRE Bot's schedule with `rotation.py schedule --weeks 12` weekly for at least two weeks, including a week with time off. Import the website's open vacations and future overrides as managed records. Identify who sends the repository_dispatch swap and redirect them to the Slack command. In one change window disable the workflow's schedule and both dispatch triggers (a PR in the website repo, owned by its team), and update ATC-ROTATION.md to point to SRE Bot. Rollback: re-enable the workflow and turn off the bot's announcement for the rotation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Shadow comparison over at least two consecutive weeks shows the same assignee each week, or every difference is explained and accepted by the website team
- [ ] #2 The website's open vacations and future overrides exist as SRE Bot records before the cutover, and the repository_dispatch sender is identified and redirected
- [ ] #3 After the cutover window the website workflow has no schedule or dispatch trigger, SRE Bot alone posts the announcement and sets the usergroup, and ATC-ROTATION.md says so
- [ ] #4 The rollback steps are written in the task notes and were checked against the workflow before the window
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human): the ATC group handle is cl-atc-website (was canadalogin-website-atc), following the cl-oncall-<role> handles of the Opsgenie mappings; renamed in TASK-221.2's PR (rotation file cl-atc-website.json). Read the old handle in this task's description as the new one.

2026-12-17 (TASK-221.4.1 built): import the website's open vacations and future overrides through RotationAdmin (add_time_off, swap) as the scheduled member or a holder of oncall.rotation.manage; the website's requested_by goes in the write's reason.
<!-- SECTION:NOTES:END -->
