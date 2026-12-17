---
id: TASK-221.6
title: >-
  CanadaLogin website team turns off atc-rotation.yml's triggers and points
  ATC-ROTATION.md at SRE Bot
status: To Do
assignee: []
created_date: '2026-12-15T21:50:00Z'
updated_date: '2026-12-17T16:20:00Z'
labels:
  - oncall
dependencies:
  - TASK-221.4.2
references:
  - >-
    https://github.com/cds-snc/canadalogin-static-website/blob/main/.github/workflows/atc-rotation.yml
parent_task_id: TASK-221
priority: medium
ordinal: 620000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. Two writers must never compete for who is ATC. The website's .github/workflows/atc-rotation.yml was meant to post the Monday announcement and record swaps, but it never ran (H160, 2026-12-17). Once TASK-221.4.2 is live, SRE Bot sets @cl-atc-website, posts each handover in the rotation's channel and records swaps and time off. STEP (the website team's, in their repository): disable the workflow's schedule, workflow_dispatch and repository_dispatch triggers, and update ATC-ROTATION.md to point at /sre rotations (view, swap, timeoff). No shadow comparison and no import: the workflow holds no live data (human, 2026-12-17). Rollback: re-enable the triggers and set the rotation file's announcement enabled to false.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 atc-rotation.yml has no schedule or dispatch trigger, merged by the website team
- [ ] #2 ATC-ROTATION.md tells the team to use /sre rotations view, swap and timeoff
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human): the ATC group handle is cl-atc-website (was canadalogin-website-atc), following the cl-oncall-<role> handles of the Opsgenie mappings; renamed in TASK-221.2's PR (rotation file cl-atc-website.json). Read the old handle in this task's description as the new one.

2026-12-17 (TASK-221.4.1 built): import the website's open vacations and future overrides through RotationAdmin (add_time_off, swap) as the scheduled member or a holder of oncall.rotation.manage; the website's requested_by goes in the write's reason.

2026-12-17 (TASK-221.4.2 K14, human): reduced to the website team's step; shadow comparison and import dropped (the workflow never ran, H160); now waits on TASK-221.4.2, not TASK-221.5 (deferred).
<!-- SECTION:NOTES:END -->
