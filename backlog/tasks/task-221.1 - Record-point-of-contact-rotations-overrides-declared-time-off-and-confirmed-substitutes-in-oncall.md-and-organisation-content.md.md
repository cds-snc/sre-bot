---
id: TASK-221.1
title: >-
  Record point-of-contact rotations, overrides, declared time off and confirmed
  substitutes in oncall.md and organisation-content.md
status: Done
assignee: []
created_date: '2026-12-15T21:48:00Z'
updated_date: '2026-12-15T23:56:00Z'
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
- [x] #1 decisions/oncall.md states, in place with one dated change sentence each: schedules carry a purpose (on_call or point_of_contact) and incident declare reads only on_call; the self-managed source supports overrides that never move later turns and never change a past week; declared time off and holidays decide availability and unknown is never available; a substitute is proposed and written only when a person confirms
- [x] #2 decisions/organisation-content.md lists rotation overrides and declared time off as managed kinds with their owner, and declared time off is deleted after its week ends
- [x] #3 The governance cascade grep finds every reference to the changed rules (product-scope.md, DRAFT-12, TASK-146 children) and each is consistent
- [x] #4 A human approves the amendment text before any child of TASK-221 other than the DST fix is planned
- [x] #5 decisions/oncall.md classifies the CanadaLogin website ATC as point_of_contact (the static-website specialists within the CanadaLogin team, for website questions) and states that CanadaLogin product incidents stay with the product's on-call schedule
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-221.2's PR): ACs checked against the text #2018 merged (ae5c2f62). #1 oncall.md purpose paragraph (declare reads only on_call, now 'as on-call'), 'Overrides replace, never shift' (later turns never move, past never changes), 'Availability is declared' (time off and holidays, unknown never free, substitute written only on confirmation). #2 organisation-content.md kinds table: rotation overrides and declared time off, Owner TASK-221.4, time off deleted after its period ends. #3 cascade grep (decisions/, DRAFT-12, TASK-146*): one gap, organisation-content.md:15 'every swap live in Opsgenie', now also names TASK-221.4's managed overrides and time off; product-scope.md:22, DRAFT-12 (shifts and escalation only) and TASK-146 children consistent. #4 the human reviewed and merged #2018 (2026-12-15 23:45 UTC); both 2026-12-15 Changes lines now read 'Accepted with #2018'. #5 oncall.md purpose paragraph.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The 2026-12-15 amendments to decisions/oncall.md (schedule purpose, overrides that replace and never shift, declared availability with confirmed substitutes, the CanadaLogin website ATC as point_of_contact) and organisation-content.md (rotation overrides and declared time off as managed kinds) were approved with #2018; TASK-221.2's PR marks them accepted and closes the one cascade gap at organisation-content.md:15.
<!-- SECTION:FINAL_SUMMARY:END -->
