---
id: TASK-37.4.1.3
title: >-
  Webhooks slice 4.1.3: rerun the instance upgrade job before the webhooks API
  is lit (dry run, apply, off)
status: In Progress
assignee: []
created_date: '2026-12-10T15:17:00Z'
updated_date: '2026-12-11T17:17:00Z'
labels:
  - webhooks
  - migration
dependencies:
  - TASK-37.4.1.2
references:
  - app/capabilities/webhooks/README.md
  - decisions/webhooks.md
parent_task_id: TASK-37.4.1
priority: high
ordinal: 587000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.6g.2's fallback, approved by the human 2026-12-10. The TASK-37.4.1.2 gate (a read-only recount just before TASK-131.2.2 merges) read 3 records without record_version and instance_ref on 2026-12-10 (0 on 2026-12-09). All 3 carry the legacy create's attributes and were created before the 2026-12-01 apply, so the job upgrades them; the dry run's scanned count (123 on 2026-12-01) tells whether they came back since or were missed.

Three configuration PRs on app/config/production.toml, as TASK-37.4.1.1, following the README run procedure:
1. upgrade_mode dry_run with upgrade_interval_minutes 5 (a report about 5 minutes after each deploy; the scheduler's lease hold margin is 5 s). The human reads the report.
2. upgrade_mode apply. The human reads the report: upgraded equals to_upgrade, pending 0, no failures. The recount then reads 0 and TASK-131.2.2 merges with the mode still apply, so a record the legacy create writes meanwhile is upgraded too.
3. upgrade_mode off and the interval line removed, opened right after TASK-131.2.2 deploys; its own PR, so a revert of the lighting PR never switches the job on.

Blast radius per step: one Scan and one Slack auth.test per 5 minutes; only apply writes, and only the version marker, instance_ref, auth_tier and destination on records without the marker; legacy behaviour unchanged. A refused record fails each run at error and the error alarm fires every 5 minutes until the mode is off. Other deploying merges wait while each report is read.
Rollback: one revert, or the off PR. Change notice: none.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The dry-run report is recorded as counts in the notes, with no unreadable record and the tenant check succeeded (human run)
- [ ] #2 The apply report is recorded as counts: upgraded equals to_upgrade, pending 0, no failures, and the recount reads 0 records without record_version (human run)
- [x] #3 The README's runs so far names the rerun (review)
- [ ] #4 Production resolves the upgrade job off with the default interval after TASK-131.2.2 deploys (third configuration PR; review and make check-deploy-configuration, no test)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human), as the description. PR 1 (this branch): tests/unit/capabilities/webhooks/test_webhooks_settings_environments.py asserts production resolves dry_run, interval 5, lease 900, cap 1000, and ci and local stay off (real loader; failing first); app/config/production.toml [webhooks] upgrade_mode dry_run and upgrade_interval_minutes 5; README runs so far names the rerun (AC #4). The lease (900 s) may exceed the 5-minute interval: the scheduler holds a short run's lease until min(ttl, every - 5 s), so runs stay one per tick. PR 2 sets apply (test updated). PR 3 sets off and removes the interval line (AC #3), opened after TASK-131.2.2 deploys.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 PR 1 (dry run) implemented, TDD: the environment test failed first (production resolved off, 30), then passed with [webhooks] upgrade_mode dry_run and upgrade_interval_minutes 5 in production.toml. README runs so far names the rerun (AC #4). ruff clean; check-import-contracts (19 kept), check-settings-key-ownership, check-package-shape (2 baselined), check-test-seams, check-task-references OK.

Gates (cd app, flock, sequential): mypy Found 28 errors in 8 files (the baseline, untouched legacy files); pytest 9903 passed.

2026-12-10 correction: the 3 unmarked records behind this rerun were read from the devcontainer's local DynamoDB (the count commands lacked env -u AWS_ENDPOINT_URL_DYNAMODB); production had 0, as the 2026-12-09 counts said. Dry-run report 2026-12-10 17:47 UTC after #1970 deployed: scanned 123, already upgraded 123, to upgrade 0, no failures, unreadable none, tenant check success. No apply now: the dry run stays on as the guard for records the legacy Slack create writes until TASK-131.2.2 lights the API; at TASK-131.2.2, apply first only if a report shows records to upgrade, then a pull request sets the mode off. The production.toml [webhooks] table also holds TASK-210's sender keys (merged in #1972).

2026-12-11 (TASK-37.6.4): once TASK-37.6.4 deploys, the legacy create writes the upgraded shape, so the dry run's to_upgrade stays 0 for new records; the apply-first branch at TASK-131.2.2 covers only records created before that deploy.

2026-12-11 (human rule, decisions/testing.md): no test reads production.toml or pins its values. The production row of test_webhooks_settings_environments.py added by PR 1 is deleted by the PR 'Tests read no deployment's configuration file'; PRs 2 and 3 are configuration-only: production.toml lines, ruff, review, and the CI step make check-deploy-configuration (it validates the file without asserting values). The production criterion was replaced through the CLI (remove, then add): it is now AC #4 and the README criterion is AC #3; the plan and the earlier notes keep the old numbers (production AC #3, README AC #4).
<!-- SECTION:NOTES:END -->
