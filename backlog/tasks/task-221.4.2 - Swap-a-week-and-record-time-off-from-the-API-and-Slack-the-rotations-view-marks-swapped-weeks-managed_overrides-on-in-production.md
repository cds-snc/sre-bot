---
id: TASK-221.4.2
title: >-
  Rotation MVP: swap a shift and declare time off from the API and Slack, post
  each handover in the rotation's channel, managed_overrides on in production
status: In Progress
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-18T20:17:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.4.1
references:
  - decisions/oncall.md
  - decisions/managed-content.md
parent_task_id: TASK-221.4
priority: medium
ordinal: 626000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The rotation MVP in one PR (human, 2026-12-17: size exemption; rotation work kept basic). API first: /api/v1/oncall/rotations/{handle}/overrides (GET, PUT /{shift}, DELETE /{shift}) and /api/v1/oncall/time-off (GET ?member=, POST, DELETE /{id}), one tag, problem details per errors-and-http.md (refusal 409 with its reason, lost write 409, stale If-Match 412, 403, 404). Slack: /sre rotations swap <handle> <day> <@person>, timeoff add|list|remove; ephemeral replies, a DM to the other party in their own language; the view marks swapped shifts and flagged ones without a reason. oncall_sync and the view read stored swaps through build_oncall_lookup(services) in their service scopes. A rotation file's optional announcement block (channel id, enabled) has the oncall_handover_post job post each handover in that channel, once per shift, within a grace window, in every language of the deployment's policy; a channel the bot cannot write to is announced once in the ops channel mentioning the admin group (human, 2026-12-17). Taken from TASK-221.5; its conflict check and substitute proposals stay deferred. production.toml turns [oncall] managed_overrides on; the oncall.rotation.manage grant waits for TASK-221.4.3. Also: [managed_content] joins the host's boot slice validation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The API answers success and every mapped error for overrides and time off (409 refusal with its reason, 409 lost write, 412 stale If-Match, 403, 404), through the one write service
- [x] #2 Slack swap and timeoff add, list and remove work for the shift's member and the substitute, refuse others with a clear message, and DM the other party in their own language
- [x] #3 /sre rotations view marks swapped shifts without showing a reason, and flags an override whose member left the roster
- [x] #4 oncall_sync and the view build the lookup with build_oncall_lookup(services) in their service scopes; production.toml turns [oncall] managed_overrides on
- [x] #5 A rotation file's announcement block posts each handover once in its channel, within the grace window, in each policy language, naming a swapped shift; a refused channel notifies the failure channel mentioning the group once; adding or changing a post needs no code change
- [x] #6 [managed_content] is validated at boot with the other slices
- [ ] #7 Gates: ruff, targeted tests, make checks, mypy (no new errors), full pytest in CI
- [x] #8 The CanadaLogin website ATC rotation file carries its announcement block (channel C095RPGK3C4, enabled false until the channel is confirmed)
- [ ] #9 Human check: the post channel id is confirmed, and enabled is set to true in cl-atc-website.json
- [x] #10 Leased interval jobs keep their cadence across deploys: a Tier-2 interval job runs when its interval has passed since the fleet's last start, an overdue one once within due_check_seconds of boot, never on every deploy; reliability.md states it
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-17 (human): implementation decisions K1-K15 (tmp/task-221.4.2/decisions.md, untracked). K1 the post block lives in the rotation file (bare channel id tolerated with the member ids). K2 one Tier-2 interval job every 5 minutes computing the handover in the rotation's zone. K3 an idempotency claim per rotation and shift, grace 30 minutes under the claim's one-hour life. K4 one line per policy language; hours in the member's zone. K5 no re-post on swap (deferred to TASK-221.5). K6 swap by any day of the shift; a shift in progress from now. K7 statuses per errors-and-http.md. K8 time off under /api/v1/oncall/time-off. K9 timeoff remove by its exact dates. K10 DM the other party in their locale. K11 no production role grant (TASK-221.4.3). K12 scoped lookups. K13 switch on in production; managed_content boot validation. K14 one PR with task edits. K15 failure notice in the ops channel mentioning @sre.

## Addendum 2026-12-18 (human): leased interval jobs keep their cadence across deploys (AC #10)
Folded in here instead of a task of its own (human, 2026-12-18); the ATC post toggle (AC #9) is a nice-to-have with no rush, so this ships first in its own PR under this task and the toggle follows whenever H164 is answered.

Problem: a Tier-2 (leased) interval job first runs one interval after registration (reliability.md:47, TASK-64 OQ4), so every deploy restarts its count and merges faster than the interval starve it. On 2026-12-18 the people Google import last ran at 17:44 UTC while deploys at about 18:01, 19:1x and 19:43 each pushed it back. Affected: the people imports (60 min), the incident and webhooks upgrades (30 min), the Identity Center provisioning (2 h), this task's handover post (5 min).

Approved D1-D5 (human, 2026-12-18, as recommended after a program-scope survey and the db-scheduler, RedBeat, APScheduler 4, Temporal and ShedLock references):
- D1 due record: each Tier-2 interval job has a per-job due record `scheduler-due:<job>` on the coordination store's conditional write (the lease primitive), whose expiry is the job's next due time; a replica claims it only when `expires_at < now` (checked in the condition, dynamodb.py:87), and the claim sets the next due time to start + interval - margin. The run lease, its minimum hold and its deadline stay as they are and still prevent overlap. Not a job-status store (reliability.md:24, 26).
- D2 misfire: an overdue job runs once on the first due check (coalesce), never once per missed interval; a run overlapping another replica's run is skipped (the due claim is consumed, as a skipped tick is today). Tier-2 still never runs at start (TASK-220 D3 kept); the first deploy has no due records, so each Tier-2 interval job runs once on its first check, an idempotent body.
- D3 a failed run waits one interval, as the minimum hold does today (no retry setting).
- D4 `[scheduler] due_check_seconds` (typed setting, default 60, ge 1): a Tier-2 interval job ticks every min(interval, due_check_seconds) and goes through the due record only when its interval is longer than due_check_seconds; the queue relay (30 s) and the webhooks sweeper (60 s) keep their timing; daily and Tier-1 jobs unchanged. An interval change takes effect at the job's next run.
- D5 reliability.md Background jobs: replace "every deploy restarts the count" for Tier-2 interval jobs with "due one interval after the fleet's last start"; add the misfire and overlap rules; the due record is not a job-status store; record EventBridge Scheduler to the existing SQS queue as the later option when cron-exact timing or many more jobs appear; a Changes line superseding TASK-64 OQ4 for Tier-2 interval jobs.

Files: app/jobs/scheduled_tasks.py (`register_interval` and `_leased_or_plain`: the due gate for leased interval jobs, tick at min(interval, due_check_seconds), `due_check_seconds` on the background_job_scheduled log); app/jobs/settings.py (`due_check_seconds`); decisions/reliability.md (Background jobs, Checks, Changes); app/tests/unit/jobs/test_jobs_scheduler_cadence_due.py (in-memory conditional-write store and a fake clock: not due before the record expires; due after; a second replica does not run inside the interval; a restart, a new registry over the same store, does not run before due and runs on the first check after; an overdue job runs once, not once per missed interval; a failed run waits one interval; a job whose interval is at most due_check_seconds ticks at its interval with no due record; Tier-1 and daily registrations unchanged); the existing lease, minimum-hold and start-run tests stay green.

Rollout: one extra run of each Tier-2 interval job within a minute of the first deploy, then the fleet cadence; webhooks holiday pause: no webhooks behaviour changes, only when its upgrade job is due. Rollback: revert the PR. Cost: about one conditional write attempt per affected job per replica per minute, cents a day on demand. Size: one subsystem (scheduler host), about 60 production lines in 2 files, tests and the ADR; this PR carries no rotation change, so no size exception.

Implementation decisions I1-I7 (human, 2026-12-18, as recommended, each checked against the ADRs, doc-11 and TASK-64, TASK-220 and TASK-221.4.2 K3): I1 the due record goes through the LeaseStore facade, `get_lease_store(interval - lease_hold_margin_seconds)`, key `scheduler-due:<job>`, acquired and never released (reliability.md:47, the facade owns acquire and release). I2 each check takes the due record first, then the run lease as today; a held run lease consumes the check (D2). I3 the first check is one due_check_seconds after the scheduler starts, never on its first poll (lifecycle.md:47, TASK-220 D3 and D5). I4 a check that finds the job not due logs nothing, as run_if_leased skips silently today (observability.md:28); background_job_scheduled gains due_check_seconds. I5 rollout: nothing merges before H201's check. I6 the due record fails closed like the run lease (reliability.md:16): a store that cannot be read means not due. I7 the handover post's 30-minute grace window (K3) still holds: its checks run at most one due check late; a test pins one interval plus one due check as the longest gap across a deploy.
Tests written first: app/tests/unit/jobs/test_jobs_scheduler_cadence_due.py. Pinned surfaces to update with the implementation: test_jobs_scheduler_lease_minimum_hold.py (one store per TTL; its control runs with the due check off so it still shows the hold), test_jobs_scheduled_tasks_registry_lease.py (get_lease_store is also called for the due record), test_jobs_scheduler_init_registrations.py and test_scheduled_tasks.py (a leased job longer than the due check is scheduled every due_check_seconds, not its interval), and the registry Protocol docstring in contracts/scheduler/registry.py.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-221.3.2 E3, human H144): the view gives each shift its own section block (Slack's section text holds at most 3000 characters); AC #3's swapped-week mark and departed-member flag go in that shift's block.

2026-12-16 (TASK-178.2 decision F5, human): the routes follow errors-and-http.md Conditional requests: a strong ETag from the item's version, If-Match passed as based_on (412 PRECONDITION_FAILED when false or lost), a write without one recomputes then 409 WRITE_CONFLICT; Slack passes the version it showed.

2026-12-17 (TASK-221.4.1 built): call capabilities.oncall.api.build_rotation_admin(services) from each surface (swap, cancel_swap, add_time_off, remove_time_off, list_*); refusals are INVALID_STATE with a reason sentence (422), PERMISSION_DENIED (403), NOT_FOUND (404), PRECONDITION_FAILED (409). Time-off ids are generated, so timeoff remove picks from the member's list. Before turning [oncall] managed_overrides on, switch the oncall_sync job and the /sre rotations view to build_oncall_lookup(services) inside their service scopes (registry.service_scopes, registrar.service_scopes); get_oncall_lookup() never reads stored swaps. The view marks Shift.swapped_from and needs_attention.

2026-12-17 (K7, human): the 2026-12-17 note's 422 and 409 are superseded: refusals (INVALID_STATE with a reason) are 409, a lost write is 409 WRITE_CONFLICT, a false If-Match is 412 PRECONDITION_FAILED, per errors-and-http.md. Time off is removed from Slack by its exact dates (K9); its HTTP id is the generated one. service.py grew into service/ (lookup, desk, announcements, notices, messages) per feature-packages.md.

2026-12-17 (human): the ATC post channel is C095RPGK3C4, pending the human's confirmation; the block ships with enabled false, so the post job is not registered and nothing is posted. Turning it on is a one-line change to cl-atc-website.json (enabled true, the id corrected if needed); the task stays In Progress until then (AC #9).

2026-12-17 (#2037 Copilot review): a Slack code the classification table does not name is a result on the DM and locale path, so a saved swap is still confirmed (the channel post still raises to the job boundary); a reversed time-off range is 422 at request validation; the current substitute may hand a shift, the one in progress included, back to its scheduled member, never on to another (human ruling, 2026-12-17; oncall.md Changes).

2026-12-17 (human, i18n check): RotationRefusal values are stable codes (operator text only); Slack answers from refusal.<code> in the reader's language, the HTTP routes from their own English detail per code and per error code, never result.message (errors-and-http.md: problem text is English protocol text); a test fails a code without both catalogue keys or an HTTP detail.

2026-12-18 (human): AC #10 folded in (leased interval jobs keep their cadence across deploys, plan addendum D1-D5); it ships before the AC #9 toggle, which is a nice-to-have with no rush. The task stays In Progress until AC #9.

2026-12-18 (AC #10 built): jobs/scheduled_tasks.py `_when_due` gates a Tier-2 interval job longer than `[scheduler] due_check_seconds` (base.toml 60) behind `scheduler-due:<job>` on `get_lease_store(interval - margin)`; the job is scheduled every due check. Production effect at deploy: the provisioning (2 h), the people imports (60 min), the incident and webhooks upgrades (30 min) and the rotation handover post (5 min, when enabled) run once on their first check, then on the fleet cadence; the queue relay (30 s) and the webhooks sweeper (60 s) are unchanged. Pinned tests updated: the minimum-hold tests run with the due check off, the registry-lease and init tests expect the due record's store and the 60 s check.
<!-- SECTION:NOTES:END -->
