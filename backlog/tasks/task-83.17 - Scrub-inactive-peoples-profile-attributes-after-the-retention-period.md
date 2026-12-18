---
id: TASK-83.17
title: Scrub inactive people's profile attributes after the retention period
status: To Do
assignee: []
created_date: '2026-12-09T21:11:00Z'
updated_date: '2026-12-18T15:25:00Z'
labels:
  - identity
dependencies:
  - TASK-83.5
references:
  - decisions/people-and-accounts.md
  - https://laws-lois.justice.gc.ca/eng/regulations/SOR-83-508/page-1.html
parent_task_id: TASK-83
priority: low
ordinal: 583000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-12-09 from the people-and-accounts.md review (Retention rule). An inactive person keeps its id, identity and account keys, links and any tombstone, so stored references still resolve; its profile attributes (email, display name, manager) are scrubbed once the retention period has passed since the later of the day it became inactive and its last administrative use (recorded on the person; a later use restarts the count), and it then displays as a former member.

The period is a people capability setting agreed with the privacy office, never below the Privacy Regulations' two years after last administrative use (SOR/83-508 s. 4). Human step before planning: the privacy office sets the period and names the personal information bank the people records fall under; until then the ADR tolerates attributes kept (Migration).

The scrub is a Tier-2 job of the people capability, behind a setting that defaults to off. Urgency is low: no person can pass two years inactive before the import has run that long.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Human: the privacy office's agreed retention period (no less than two years after last administrative use), which uses of a person's attributes count as administrative use, and the applicable personal information bank are recorded in the task notes before planning
- [ ] #2 The period runs from the later of the person's inactive_since and its recorded last administrative use: an inactive person past it keeps its id, keys, links and tombstone and holds no profile attributes; one inactive for less, or used administratively less than the period ago though inactive longer, is unchanged; an active person is never scrubbed; re-running changes nothing (tests)
- [ ] #3 Records that refer to a scrubbed person display it as a former member (test)
- [ ] #4 The job registers through register_background_jobs as a Tier-2 job with a lease, defaults off, and logs counts only (tests)
- [ ] #5 Full test suite, ruff, mypy and lint-imports pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.3 plan D3, D4, human): sre_bot_people keeps 35 days of point-in-time recovery and 30-day backups, so a scrub's attributes survive in recovery copies up to 35 days; the privacy office's retention answer covers that tail, or this task shortens the window. Finding inactive people: a query of each tenant's identity-claim partition, or a sparse index landed in terraform before the job.

2026-12-17 (TASK-83.4 plan v1, human-approved): Person carries status, profile (display_name, email) and created_at from 83.4; this task adds inactive_since (if 83.5 has not) and the last administrative use, each an optional attribute read tolerantly.

2026-12-17 (TASK-83.5): Person.inactive_since exists (set when the last active identity goes inactive, cleared on reactivation); the import never counts as administrative use; a reactivated person's profile is refreshed by the next import run.

2026-12-17 (TASK-83.6 plan v2, human-approved): the scrub also covers account claims' display_name and email for inactive people and for inactive unlinked accounts (platform_inactive_since), identity claims' email_key, and the evidence pairs on links. An unsalted email hash is personal data (EDPB Guidelines 01/2025, FTC 2024-07-24, OPC PIPEDA-2026-001).

2026-12-18 (TASK-83.16 I4, human): scope gains Backstage account claims: retention by seen_at (NIST SP 800-63C-4 4.6.7: notice before a time-based termination, then remove the personal information); the entity ref in the claim's sort key is personal data.
<!-- SECTION:NOTES:END -->
