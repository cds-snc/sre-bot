---
id: TASK-210.2.2
title: >-
  SNS sender floor reads the configured list plus the organisation's account
  groups through an injected view
status: Done
assignee:
  - '@me'
created_date: '2026-12-11T14:33:00Z'
updated_date: '2026-12-14T18:41:00Z'
labels:
  - webhooks
  - security
  - aws
dependencies:
  - TASK-210.2.1
parent_task_id: TASK-210.2
priority: medium
ordinal: 594000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0g.2 (TASK-210.2 plan v2, D4-D6). The webhooks floor's effective list becomes the configured [webhooks] sns_sender_accounts plus a per-replica snapshot of the organisation's ACTIVE accounts under the configured included account groups and outside the excluded ones, read through the cloud_accounts capability. Behaviour is unchanged while no group is listed (production until the configuration PR).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With no included group or an unavailable cloud_accounts, every floor caller (legacy route, leaked-key revoke, processor handler skip, pipeline entry point) uses the configured list and behaviour is unchanged (tests)
- [x] #2 A Tier-1 interval job refreshes the snapshot on every replica; the effective list adds the snapshot's accounts and a sandbox account under an excluded group stays refused (tests)
- [x] #3 A failed or timed-out refresh keeps the last good snapshot until its maximum age, then the configured list alone; an account neither list holds is never accepted; refresh outcomes log counts only, a stale drop at WARNING (tests)
- [x] #4 Floor callers receive an injected read-only view read at each use; none captures the list at construction (tests, import contracts)
- [x] #5 security.md (account-group filter, sandbox rule), reliability.md (per-replica read cache rule), dependency-injection.md (refreshed-view rule), managed-content.md and webhooks.md (topic_arns cannot name an account outside the effective list) updated; note on TASK-37.6.1.3 (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (TASK-210.2 plan v2, approved 2026-12-11).
1. Settings in [webhooks]: sns_sender_account_groups and sns_sender_excluded_account_groups (group ids, default empty), sns_sender_groups_refresh_minutes (15), sns_sender_groups_max_age_minutes (360).
2. capabilities/webhooks: a SenderAccounts view (configured list plus snapshot with its read time; current() returns the effective SnsSenderPolicy); the refresh as a Tier-1 interval job registered in plugin.py when a group is listed; every floor caller takes the view instead of a policy built at construction; legacy callers reach it through capabilities.webhooks.api.
3. Tests first per AC; the legacy surface and pipeline tests keep passing unchanged.
4. ADR lines and the TASK-37.6.1.3 note. Production configuration unchanged; the configuration PR lists the groups after the organisations-role check.

5. Package shape: the capability README rule (bin/check_package_shape.py, feature-packages.md) accepts a capability consumer reached through its api.py (contract s), listed as - capabilities.<name>; capabilities/cloud_accounts lists capabilities.webhooks and its baseline entry is removed.

6. The refresh outcome line carries what the configuration PR's post-deploy evidence reads: outcome (ok, unauthorized, failed, stale), the account count and the error code, never an id.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-14 implemented, TDD. SenderAccounts (capabilities/webhooks/service.py) is the read-only view: current() returns the configured policy plus the process snapshot while it is within its maximum age, checked by the reader. SenderSnapshots holds the last good read; only entrypoints/sender_groups_job.py writes it. Callers: the legacy check and the leaked-key re-check through api.py (sns_sender_accounts()), AwsSnsProtocol and WebhookProcessor through their constructors; none keeps a policy. The job (webhooks_sender_groups_refresh, Tier-1, no lease) is registered only when a group is listed. Refresh line webhook_sns_sender_groups_refresh: outcome, account_count (organisation accounts the floor adds after the run), error_code; a run that drops a snapshot past its age logs stale once, at WARNING.
Settings refuse a blank, spaced or repeated group id, a group both included and excluded, and a maximum age not above the refresh interval.
Package shape: the README rule accepts - capabilities.<name>; cloud_accounts lists capabilities.webhooks and its baseline entry is gone; plugin-architecture.md Checks line follows.
ADRs: security.md, reliability.md, dependency-injection.md, managed-content.md, webhooks.md, plugin-architecture.md. The TASK-37.6.1.3 note was already written on 2026-12-11.
Known limit (registry contract: an interval job first runs one interval after start): after each deploy a replica uses the configured list alone for up to 15 minutes. Harmless in report_only; to settle before sns_sender_account_mode moves to enforce (doc-11).
Gates (cd app, flock, sequential): ruff and format clean; lint-imports 20 kept; package-shape, settings-key-ownership, test-seams, task-references, fake-coverage, sdk-typing, runtime-imports, deploy-configuration, content-schemas OK; mypy 28 errors in 8 files (baseline, none in touched files); pytest 10557 passed, 8 skipped. No change notice: behaviour is unchanged while no group is listed.

2026-12-14, review of #2001 (Copilot's overview, no thread): the package-shape README rule accepted a layout directory inside a package (capabilities.webhooks.entrypoints) as a consumer; it now refuses one, for features too (test_a_directory_inside_a_package_is_no_consumer). The security.md Changes line moved beside the INF-039 one, so #1994 and #1995 merge without a conflict. Checks: tests/unit/bin 427 passed, ruff and package-shape OK.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The SNS sender floor reads the configured accounts plus a per-replica snapshot of the organisation's active accounts by account group, through an injected read-only view at every caller. A Tier-1 job refreshes it when a group is listed, the last good read counts to a maximum age, then the configured list stands alone. No group is listed, so behaviour is unchanged.
<!-- SECTION:FINAL_SUMMARY:END -->
