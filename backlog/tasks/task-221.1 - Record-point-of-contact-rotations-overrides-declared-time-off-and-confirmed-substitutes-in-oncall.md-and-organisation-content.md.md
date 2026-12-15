---
id: TASK-221.1
title: >-
  Record point-of-contact rotations, overrides, declared time off and confirmed
  substitutes in oncall.md and organisation-content.md
status: To Do
assignee: []
created_date: '2026-12-15T21:48:00Z'
updated_date: '2026-12-15T21:54:00Z'
labels:
  - oncall
  - decisions
dependencies: []
references:
  - decisions/oncall.md
  - decisions/organisation-content.md
  - decisions/governance.md
parent_task_id: TASK-221
priority: medium
ordinal: 615000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. decisions/oncall.md defers overrides for self-managed rotations to DRAFT-12, "not built before the organisation decides on a replacement" for Opsgenie, and models every schedule as on-call. The CanadaLogin website ATC (TASK-221) is a weekday point-of-contact rotation, not on-call, and needs swaps, declared time off and a conflict check now, whatever replaces Opsgenie. decisions/organisation-content.md already makes self-managed rosters managed content but names no kind for overrides or time off. The amendment text was drafted in place on 2026-12-15 for human review; this task carries it to approval.

GAP ANALYSIS (2026-12-15). Covered elsewhere, reused not restated: unknown availability is never free and federal holidays come from the Canada Holidays API (incident-management.md, postmortem availability); a feature's IANA zone is checked at boot (configuration.md); guarded updates by compare-and-set (reliability.md); people's calendars are read for free/busy only (service-accounts.md, unchanged); interim Slack actor keys until person ids exist (people-and-accounts.md Migration); paging is the notifications capability's (oncall.md). Gaps closed here: schedule purpose, override semantics, declared time off, the conflict check and its confirmation rule. Left open: the Opsgenie replacement (GoAlert), recorded as undecided.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 decisions/oncall.md states, in place with one dated change sentence each: schedules carry a purpose (on_call or point_of_contact) and incident declare reads only on_call; the self-managed source supports overrides that never move later turns and never change a past week; declared time off and holidays decide availability and unknown is never available; a substitute is proposed and written only when a person confirms
- [ ] #2 decisions/organisation-content.md lists rotation overrides and declared time off as managed kinds with their owner, and declared time off is deleted after its week ends
- [ ] #3 The governance cascade grep finds every reference to the changed rules (product-scope.md, DRAFT-12, TASK-146 children) and each is consistent
- [ ] #4 A human approves the amendment text before any child of TASK-221 other than the DST fix is planned
- [ ] #5 decisions/oncall.md classifies the CanadaLogin website ATC as point_of_contact (the static-website specialists within the CanadaLogin team, for website questions) and states that CanadaLogin product incidents stay with the product's on-call schedule
<!-- AC:END -->
