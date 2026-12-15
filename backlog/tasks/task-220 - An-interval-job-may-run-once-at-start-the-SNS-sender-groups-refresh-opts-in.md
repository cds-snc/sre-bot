---
id: TASK-220
title: An interval job may run once at start; the SNS sender-groups refresh opts in
status: Done
assignee: []
created_date: '2026-12-15T18:03:00Z'
updated_date: '2026-12-15T18:31:00Z'
labels:
  - webhooks
  - reliability
dependencies: []
priority: high
ordinal: 613000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
An interval job first runs one interval after registration (contracts/scheduler/registry.py register_interval; decisions/reliability.md Background jobs: no job takes another first run today). After each deploy the SNS sender-groups refresh (capabilities/webhooks/entrypoints/sender_groups_job.py, registered in capabilities/webhooks/plugin.py) waits sns_sender_groups_refresh_minutes (15), so the SNS sender floor uses the configured list alone until then. In enforce mode that answers 403 to a notification from an account known only through the account groups, and SNS does not retry a 403. Production runs report_only with the groups live (2026-12-15: account_count 56 on both replicas), so this lands before sns_sender_account_mode moves to enforce.

Row 22.0g.4 of the delivery map (Lane B). A single PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 BackgroundJobRegistry.register_interval takes a keyword-only run_at_start: bool = False; its docstring states the default first run (one interval after registration) and the opt-in (one run at scheduler start, the next one interval after it ends)
- [x] #2 The host adapter runs a job registered with run_at_start=True once when the scheduler thread starts, through safe_run and before its first run_pending, and its next run is one interval after that run ends; a job without it still first runs one interval after registration (tests on a real schedule.Scheduler)
- [x] #3 run_at_start=True together with lease_ttl is rejected at registration with ValueError and schedules nothing (Tier-1 only)
- [x] #4 A start run that raises is logged once by safe_run and the job stays scheduled one interval later
- [x] #5 The webhooks plugin registers the sender-groups refresh with run_at_start=True; the instance upgrade and the host, legacy and feature registrations keep the default (tests)
- [x] #6 decisions/reliability.md (Background jobs, per-replica read cache paragraph: the start run, which job takes it, the residual window) and decisions/lifecycle.md (a scheduled start run is not a warmup: scheduler thread, never holds yield, never aborts boot) are amended with Changes lines; the webhooks README sender-groups paragraph says the first read is at start
- [x] #7 ruff, the full mypy (no new error over the baseline), the full pytest and the four make checks pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-15; v1 the same day, revised after a program-scope assessment). Row 22.0g.4. Single PR from origin/main, branch task-220-interval-job-start-run. Production code path: every replica's start; one job opts in.

## Finding that changes the premise
The host adapter (app/jobs/scheduled_tasks.py) runs on the `schedule` library 1.2.2 (pyproject `schedule>=1.2.2`, latest on PyPI, released 2024-05-25), not APScheduler. reliability.md cites APScheduler's interval trigger only as practice for the default ("datetime.now() + interval otherwise", https://apscheduler.readthedocs.io/en/3.x/modules/triggers/interval.html); APScheduler's way to run first at a chosen time is `add_job(next_run_time=...)`, "when to first run the job, regardless of the trigger" (https://apscheduler.readthedocs.io/en/3.x/modules/schedulers/base.html), not `start_date`. The plan uses the `schedule` library's documented API and fixes the ADR's wording.

## Decisions (each with the recommendation taken)
D1 How the registry says it. A keyword-only `run_at_start: bool = False` on `BackgroundJobRegistry.register_interval` (contracts/scheduler/registry.py), next to `lease_ttl`. Default off, so every caller that does not pass it keeps the first run one interval after registration. `register_daily` gets no keyword: a daily job's time of day is its point, and no daily job needs a start run (add it when one does).

D2 How the host runs it. Registration tags the `schedule` job (`Job.tag`, documented) with a module constant; a new `run_start_jobs()` in jobs/scheduled_tasks.py calls `Job.run()` (documented: "Run the job and immediately reschedule it") for each tagged job; `run_continuously`'s thread calls it once before its first `run_pending`. The run goes through the same `safe_run` wrapper the registration built, on the scheduler thread, and `Job.run` counts the next run from the end of this one, as the registry contract already says for every run. Rejected: setting `Job.next_run` (works, but `next_run` on a Job is not in the reference: https://schedule.readthedocs.io/en/stable/reference.html); `schedule.run_all()` (runs every job, https://schedule.readthedocs.io/en/stable/examples.html); `job.run()` inside `register_interval` (blocks the lifespan on an organisation read, before the scheduler thread exists); a thread per start run (a second runner beside the scheduler thread).

D3 Tier-2. `run_at_start=True` with a `lease_ttl` is rejected at registration with ValueError, like a TTL under one second. Correction to v1's reason: replicas starting together would not race harmfully, since the lease lets one run and the others skip (ShedLock: "execution on other nodes does not wait, it is simply skipped", https://github.com/lukas-krecan/ShedLock). The reasons are: (1) a leased job is a fleet-wide writer (migration, sync, provisioning), and a start run makes it run once per deploy, several times a day, a deploy-coupled side effect nobody chose; (2) the job that needs a start run keeps a per-replica copy, which reliability.md already gives a Tier-1 job. TASK-204 compares "an earlier first run" for data migrations (its AC #2); if it chooses that, TASK-204 lifts this rule with its own reasons. A note goes on TASK-204.

D4 A failed start run. Same boundary as any run: `safe_run` logs it once at error; the next run is one interval later. For the sender job a failed read is already handled inside the job: no snapshot yet, so the floor keeps the configured list alone (today's state for the first 15 minutes) and the run logs `webhook_sns_sender_groups_refresh` at WARNING with `outcome` unauthorized or failed. No faster retry after a failed start run: it adds a second schedule for a fail-safe outcome.

D5 Readiness. The start run does not hold startup and does not gate readiness. lifecycle.md: the only network calls before `yield` are credential checks, "no connectivity probes, no warmups", and readiness is lifespan completion; health-checks.md: every health check is static, because a dependency in it makes that dependency a hard one for traffic (AWS Builders' Library, cited there). Gating readiness on the organisation read would make AWS Organizations a hard dependency of every deploy. The scheduler starts in lifespan phase 6 after every registration (server/lifespan.py `_start_scheduled_tasks`), and the read runs on the scheduler thread within about a second and takes seconds, bounded by the AWS client's connect and read timeouts and retries (integrations/aws/client.py) and the capability's max_groups and max_accounts. The ALB sends traffic to a new task only after two healthy `/version` checks 10 s apart (health-checks.md, terraform/alb.tf), so the read normally finishes first. Residual window: a notification reaching a replica during its first read is judged on the configured list alone; recorded in reliability.md. ADR gap: the start run may begin a moment before `yield` returns, so lifecycle.md gains one sentence: a scheduled job's start run is not a warmup; it runs on the scheduler thread, never holds `yield` and never aborts boot. Rejected: making the read a credential check (credential checks test access, not data, and keep no result).

D6 Other callers. None changes: oncall_sync, incident response (upgrade, list rebuild, stale nudge), webhooks instance upgrade and sweeper, the host heartbeat, health checks and legacy jobs keep the default. A test on jobs/scheduled_tasks.py `init` asserts no host or legacy registration opts in.

D7 Program scope. plugins.md and platform-transports.md: unchanged (jobs still register once at startup through the hookspec). No setting: whether the sender floor reads the organisation at start is part of its correctness in enforce, not tuning, so the job declares it in code; the refresh interval and maximum age stay settings.

## Program-scope assessment
- ADRs: reliability.md Background jobs already allows another first run "only when a job needs one" (no conflict; the condition is now met) and its per-replica read cache paragraph states the current gap (amended). lifecycle.md: gap (D5). health-checks.md: backs D5, unchanged. plugins.md, platform-transports.md, dependency-injection.md, security.md, webhooks.md: unchanged.
- Prior decision: TASK-64 OQ4 (2026-11-04) chose "no first_run parameter" because no current or planned job needed one, citing APScheduler's `next_run_time` override. TASK-220 is that need; TASK-64 is still To Do, so its plan line ("No first_run parameter") is now stale: a note goes on TASK-64 naming TASK-220.
- Upcoming tasks: TASK-204 (first run of data migrations, D3 note); TASK-65 and TASK-88 (legacy jobs move to features with the default); TASK-140.11 (Tier-2 interval job, default); TASK-127 (the health-check sweep's fate; a start sweep would duplicate the boot credential checks, so no). None conflicts.
- Industry practice: frameworks make an earlier first run an explicit per-job declaration over a default of one interval: APScheduler `next_run_time` (https://apscheduler.readthedocs.io/en/3.x/modules/schedulers/base.html), Spring `@Scheduled(initialDelay=...)` (https://docs.spring.io/spring-framework/docs/current/javadoc-api/org/springframework/scheduling/annotation/Scheduled.html), Quartz `startNow()` (https://www.quartz-scheduler.org/api/2.3.0/org/quartz/TriggerBuilder.html); Celery beat and `schedule` first run one interval later (https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html). A local cache that starts empty sends a burst to its dependency when servers start (AWS Builders' Library, Caching challenges and strategies): here one paged read per replica, two replicas.
- Map gap: no row or task moves `sns_sender_account_mode` to enforce (TASK-210's blast radius names "a separate enforce PR"). Proposed row 22.0g.5: a configuration PR, after TASK-220 is deployed and report_only has shown no webhook_sns_sender_unlisted report for an agreed window; not created until approved.

## Steps (TDD)
1. Tests first (failing):
   - tests/unit/contracts/scheduler/test_scheduler_contracts_registry_protocol.py: the fake takes `run_at_start`; a registration with it type-checks against the Protocol and is recorded.
   - tests/unit/jobs/test_jobs_scheduler_start_run.py (new), with a real `schedule.Scheduler` patched in for `jobs.scheduled_tasks.schedule_lib`: an opted-in job runs once in `run_start_jobs` and its next run is one interval after; a job without the keyword does not run there and first runs one interval after registration; a raising start run is logged once by `safe_run` and stays scheduled; `run_at_start` with `lease_ttl` raises ValueError and schedules nothing; the scheduled event logs `run_at_start`; `run_continuously`'s thread calls `run_start_jobs` before its first `run_pending`.
   - tests/unit/jobs/test_jobs_scheduler_init_registrations.py: no host or legacy registration passes `run_at_start`.
   - tests/unit/capabilities/webhooks/test_webhooks_sender_groups_refresh_job_runs.py: the refresh registers with `run_at_start=True`, Tier-1; the instance upgrade (Tier-2) registers without it.
   - Fakes typed as `BackgroundJobRegistry` in other tests gain the keyword where mypy requires it (mechanical, no behaviour).
2. Code: contracts/scheduler/registry.py (keyword and docstring); jobs/scheduled_tasks.py (validation, tag, `run_start_jobs`, call in `run_continuously`, `run_at_start` in `background_job_scheduled`); capabilities/webhooks/plugin.py (opts in, docstring); capabilities/webhooks/entrypoints/sender_groups_job.py module docstring (first run at start).
3. Docs: decisions/lifecycle.md: the start-run sentence (D5) and a Changes line. decisions/reliability.md Background jobs: replace "no job takes another first run today (APScheduler ... added here only when a job needs one)" with: an interval job may ask for one run at scheduler start (`run_at_start`, Tier-1 only); the SNS sender-groups refresh does, so a new replica reads the organisation within seconds of start; the analogue is APScheduler's `next_run_time` (cite next_run_time and Spring initialDelay). Per-replica read cache paragraph: replace "An interval job first runs one interval after start, so a new replica uses the fallback until then" with the start-run rule and the residual window (D5). Changes line: 2026-12-15 entry (TASK-220, human). capabilities/webhooks/README.md sender-groups paragraph: "the first time at start" instead of "one interval after it starts".
4. Gates: ruff and targeted tests during; then full mypy, then full pytest, sequentially; make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams.

## Size
Production: 4 code files, about 40 lines; 3 docs (reliability.md, lifecycle.md, webhooks README). Tests: 4 files plus mechanical fake updates. One subsystem (scheduler) and one consumer; under the gate.

## Blast radius and rollback
Merging deploys to every replica. Only the sender-groups refresh changes: it now runs once at each replica's start (one organisation read per replica per start, 2 replicas) and then every 15 minutes as before. A failure is fail-safe (configured list alone, as today before the first run). One `git revert` restores the first run one interval after start. No terraform, setting or data change.

## Change notice
Packet §7.4 / change-notice.md: a contributor-facing registry keyword gets a short contributor notice, no action, sent with the PR. No caller or user notice (SNS senders see no change in report_only; in enforce they are spared a 15-minute 403 window). No user announcement.

## Evidence after deploy
None manual (tests reach the behaviour). Optional: the first `webhook_sns_sender_groups_refresh` line on each replica appears within a minute of the rollout instead of 15 minutes.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Plan v2 approved 2026-12-15 (human). Row 22.0g.5 (move sns_sender_account_mode to enforce) added to the map the same day; it waits on this task deployed. The implementation adds a note on TASK-64 (its OQ4 'no first_run parameter' is met by run_at_start) and on TASK-204 (run_at_start is Tier-1 only; lift it if TASK-204 chooses an earlier first run for a leased migration job).

Implemented 2026-12-15 on task-220-interval-job-start-run (from origin/main b2575d25). AC1: contracts/scheduler/registry.py keyword and docstring; tests/unit/contracts/scheduler/test_scheduler_contracts_registry_protocol.py. AC2-4: jobs/scheduled_tasks.py (tag, run_start_jobs, run_continuously calls it before its first poll, ValueError with lease_ttl, run_at_start on background_job_scheduled); tests/unit/jobs/test_jobs_scheduler_start_run.py on a real schedule.Scheduler with freezegun. AC5: capabilities/webhooks/plugin.py; tests in test_webhooks_sender_groups_refresh_job_runs.py, test_webhooks_instance_upgrade_job_runs.py and test_jobs_scheduler_init_registrations.py. AC6: reliability.md (Background jobs, per-replica read cache, Changes), lifecycle.md (start run is not a warmup, Changes), webhooks README; notes on TASK-64 and TASK-204. AC7: ruff clean, format clean; mypy 28 errors in 8 files (main's baseline, no touched file); pytest 10870 passed, 8 skipped; import contracts 20 kept; settings-key-ownership, package-shape, test-seams, task-references OK. No manual post-deploy check: optional evidence is the first webhook_sns_sender_groups_refresh line on each replica within a minute of the rollout.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
register_interval gained run_at_start (keyword-only, default False, Tier-1 only): the host tags the job and the scheduler thread runs it once through safe_run before its first poll, the next run one interval after it ends. The SNS sender-groups refresh opts in, so a new replica reads the organisation within seconds of a deploy instead of using the configured list alone for 15 minutes; this unblocks moving sns_sender_account_mode to enforce (row 22.0g.5). reliability.md and lifecycle.md amended; notes on TASK-64 and TASK-204.
<!-- SECTION:FINAL_SUMMARY:END -->
