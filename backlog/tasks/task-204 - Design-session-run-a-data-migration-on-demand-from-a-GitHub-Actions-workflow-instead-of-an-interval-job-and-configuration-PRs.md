---
id: TASK-204
title: >-
  Design session: run a data migration on demand from a GitHub Actions workflow
  instead of an interval job and configuration PRs
status: To Do
assignee: []
created_date: '2026-12-01T19:29:00Z'
updated_date: '2026-12-15T18:20:00Z'
labels:
  - migration
  - infrastructure
dependencies: []
references:
  - decisions/incident-management.md
  - decisions/reliability.md
  - decisions/deployment.md
priority: medium
ordinal: 566000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
A design session, no code (human, 2026-12-01, during TASK-37.4.1.1). Today each migration run needs a configuration PR and a deploy per mode (dry_run, apply, off), then waits up to one interval (30 minutes), and every other merge that deploys restarts the wait. Several sessions merge each day, so a run is slow to read.

To decide: a workflow_dispatch workflow with a mode input (dry_run or apply) that starts the same image as a one-off ECS task, runs the existing runner and shows its report in the run. The in-app job's plan, guards and report stay; the interval job would remain or be retired.

Assess: incident-management.md rule 3 (in-app job only; TASK-145.5.7's reason was no ECS Exec and no RunTask in production) and production changes only through workflows; the permission to start a task and how to limit it to one fixed command; workflow approval; which role the task runs as; the lease against a running in-app job; the scheduler's first-run timing (reliability.md allows an override only when a job needs one; TASK-64 left it out); cloud-neutral shape; the deployment repository split (TASK-170).

Known upcoming runs: TASK-37.4.2.2, TASK-37.6.1, TASK-37.6.2, doc-11 row 18.L12, the reference migrations of TASK-83.11.

Practice found so far (search summaries, not read in full): one-off ECS tasks from the same image with an exit-code check, for example Gruntwork and grants.gov; no source compared them with an in-app job.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 An ADR amendment states how a data migration is started, by whom and with which permission, or records why the interval job stays (review)
- [ ] #2 The design compares the workflow, an earlier first run and the current interval job, with sources (review)
- [ ] #3 Follow-up implementation tasks exist for the chosen option, each with its rollback, and the upcoming runs say which way they start (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 (TASK-220): register_interval now has run_at_start (one run when the scheduler starts, next run one interval after it ends), Tier-1 only: a leased job asking for it is rejected at registration, because a start run makes a fleet-wide job run once per deploy. If this design chooses an earlier first run for a leased migration job, it lifts that rule in reliability.md Background jobs with its own reasons.
<!-- SECTION:NOTES:END -->
