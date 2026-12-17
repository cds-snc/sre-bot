---
id: TASK-221.5
title: >-
  Conflict check proposes a substitute weeks ahead when an assignee is away more
  than the rotation allows (deferred)
status: To Do
assignee: []
created_date: '2026-12-15T21:50:00Z'
updated_date: '2026-12-17T16:20:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.4
references:
  - app/integrations/canada_holidays
  - decisions/incident-management.md
  - decisions/service-accounts.md
parent_task_id: TASK-221
priority: medium
ordinal: 619000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. The website skips any member whose declared vacation touches a weekday of their week and gives the week to the next available member automatically, and posts every Monday who is on (with a holiday notice instead on a Monday holiday). Nobody is asked, and an all-away week only fails the job. SRE Bot needs the same coverage with a person in the loop: the decision (2026-12-15) is to propose a substitute and write the Replace override only when a person confirms.

DESIGN (TASK-221.1). A job scans each rotation's upcoming weeks through get_schedule(horizon), so it works for any source. Availability counts working days in the week: weekdays in the member's zone less federal holidays (an on-call-owned holiday port over integrations/canada_holidays; capabilities cannot import the incident feature's port) less declared time off. A member is in conflict when away more than the rotation's max_away_days (default 0, the website's rule). Unknown availability (lookup failure, holiday API down) is never treated as free: the week is flagged, not reassigned. Calendar free/busy is out of scope until TASK-83.10 (service-accounts.md allows free/busy only, and it cannot tell time off from meetings).

On conflict the bot tells the assignee and the rotation channel L weeks ahead and proposes the next eligible member; confirmation writes the override (TASK-221.4). If nobody is eligible, the week is announced as uncovered with the rotation's fallback contact. The Monday announcement reads the same assignment the usergroup sync uses.

OPEN for the plan: L and the freeze point; what happens if nobody confirms by the freeze (keep the assignee and announce, or apply the next-eligible rule and announce, which keeps today's website behaviour); the fallback contact; whether a Slack usergroup can be emptied (verify before relying on it); posting by the bot versus the webhook.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 With max_away_days 0, one declared day off in the week is a conflict; with max_away_days 2, two days are not and three are; a federal holiday is not counted as time off
- [ ] #2 A conflict notifies the assignee and the rotation channel with a proposed substitute; only a confirmation writes an override, and later turns do not move
- [ ] #3 A holiday or time-off lookup failure flags the week as unknown and changes nobody's assignment
- [ ] #4 A week with no eligible member is announced as uncovered with the fallback contact and is never silently given to someone away
- [ ] #5 The Monday announcement names the same person the usergroup holds, shows a holiday notice on a Monday holiday, and is reposted when the current week is swapped
- [ ] #6 Notifications, logs and the schedule view never show the reason for absence, only that a member is unavailable
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-221.3 plan v2, human H137): (1) the Monday announcement shows times per decisions/i18n.md's rule for times shown to a reader (TASK-221.3.2, G2): each member's hours in their own zone as text, the reader's time through Slack date tokens; no team zone. (2) Answered: a Slack usergroup cannot be emptied (usergroups.users.update refuses an empty list, no_users_provided; usergroups.disable is the only way), so the sync keeps a group through a coverage gap. (3) The federal-holiday port extends on_call_now and coverage_resumes, so a holiday counts as outside coverage before TASK-165.1 reads them.

2026-12-17 (TASK-221.4.1 built): read time off through RotationAdmin.list_time_off and write a confirmed substitute through RotationAdmin.swap. Human direction 2026-12-17: rotation work is kept basic (GoAlert likely takes schedules after the holidays via TASK-146); trim this task to what the website cutover needs.

2026-12-17 (TASK-221.4.2 K4, K5, K14, human): the weekly announcement is folded into TASK-221.4.2: a rotation file's announcement block posts each handover in its channel (AC #5's first clause: it reads build_oncall_lookup, so it names the person the usergroup holds). Deferred with the rest of this task, until rotation work resumes (GoAlert may take schedules through TASK-146): the conflict check and substitute proposals (AC #1-#4), the holiday notice on a Monday holiday and the re-post when the current shift is swapped (AC #5's other clauses), and the website's team-zone line (no team zone, H137). AC #6 holds for the post already: it never names a reason.
<!-- SECTION:NOTES:END -->
