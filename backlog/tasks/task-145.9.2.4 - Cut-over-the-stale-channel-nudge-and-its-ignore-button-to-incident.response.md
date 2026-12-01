---
id: TASK-145.9.2.4
title: Cut over the stale-channel nudge and its ignore button to incident.response
status: Done
assignee: []
created_date: '2026-11-30T14:58:00Z'
updated_date: '2026-11-30T22:08:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.9.2.3
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 559000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.4, production. Steps in TASK-145.9.2's plan, section 3, L10b.4; named changes N4-N9. Waits on the human's answers to OQ4, OQ5, OQ6 and OQ8 of that plan.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The job registers through response's hookimpl, reads list_open and posts a Block Kit notice with one action id per button owner; scheduled_tasks.py no longer imports it
- [x] #2 Run twice in one day, the job posts one notice per incident (delivers TASK-99 AC #2 for this job)
- [x] #3 The ignore button is incident.response's for new notices and, through the value-scoped alias, for posted ones; the legacy ignore branch is deleted
- [x] #4 The nudge and ignore pins pass; only the assertions of named changes N4, N5, N7 and N8 are edited, citing the ruling; ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30 (agent, 18.L10b.4): implemented on stack-l2/task-145.9.2.4-nudge-cutover, uncommitted. service/nudge.py, entrypoints/slack_nudge.py, the daily job in response/plugin.py, [incident_response] stale_nudge_schedule, stale_after_days and stale_nudge_lease_ttl_seconds, the schedule bridge in incident_helper.register (TODO(TASK-145.10.4)). Deleted: notify_stale_incident_channels.py, its scheduler import and job, the ignore branch, /sre dev stale and their tests. Evidence: ruff clean; mypy 32 errors in 10 files (baseline, none in touched code); ten make checks ok (16 import contracts kept); pytest tests --ignore=tests/smoke: 8422 passed. 388 added production lines, 202 deleted.
Plan deviations: (1) block and attachment actions share one id namespace, so the attachment registrations that carry the archive_channel aliases are incident.response.archive_attachment and incident.response.ignore_attachment; no posted message carried incident.response.archive as a callback id. (2) DeclareEventSink becomes ResponseEventSink instead of a second sink. (3) Added, to be confirmed by the human: N12 (a) sent_stale_channel_notification is sent after a successful post, it was sent before the post; N13 (a) an ignore whose message update fails tells the presser, it was an unhandled error.
AC #2 left unchecked: a completed claim lives [coordination] record_ttl_seconds (3600 s), so two runs within an hour post once (tested, and two replicas are within it), but a second run more than an hour later the same UTC day could post again. Options for the human: accept it as documented in response/README.md, or a per-key lifetime on complete as a follow-up under TASK-99.
Open human check: no Sentinel query reads message.channel.name on sent_stale_channel_notification, nor the request body on incident_channel_archive_delayed, before the merge. The task stays In Progress until both are answered.

2026-11-30 (human): N12 and N13 approved, both ship as kind (a). Still open: AC #2 (the claim lifetime) and the Sentinel query check.

2026-11-30 (human): AC #2 accepted with the one-hour claim lifetime documented in response/README.md. Sentinel check done: no alert, workbook or saved query uses either event name or the removed fields. Nothing is open.

2026-11-30 (#1913 review): the notice is rendered before the claim, so a notice that cannot be rendered leaves no claim (test added).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The stale nudge and its ignore button are incident.response's: open records, one claimed post per incident per UTC date within the claim's one-hour lifetime, a Block Kit notice with one action id per button owner, posted attachment notices still answered. Legacy job, ignore branch and /sre dev stale deleted.
<!-- SECTION:FINAL_SUMMARY:END -->
