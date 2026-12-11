---
id: TASK-210.2.2
title: >-
  SNS sender floor reads the configured list plus the organisation's account
  groups through an injected view
status: To Do
assignee: []
created_date: '2026-12-11T14:33:00Z'
updated_date: '2026-12-11T15:01:00Z'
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
- [ ] #1 With no included group or an unavailable cloud_accounts, every floor caller (legacy route, leaked-key revoke, processor handler skip, pipeline entry point) uses the configured list and behaviour is unchanged (tests)
- [ ] #2 A Tier-1 interval job refreshes the snapshot on every replica; the effective list adds the snapshot's accounts and a sandbox account under an excluded group stays refused (tests)
- [ ] #3 A failed or timed-out refresh keeps the last good snapshot until its maximum age, then the configured list alone; an account neither list holds is never accepted; refresh outcomes log counts only, a stale drop at WARNING (tests)
- [ ] #4 Floor callers receive an injected read-only view read at each use; none captures the list at construction (tests, import contracts)
- [ ] #5 security.md (account-group filter, sandbox rule), reliability.md (per-replica read cache rule), dependency-injection.md (refreshed-view rule), managed-content.md and webhooks.md (topic_arns cannot name an account outside the effective list) updated; note on TASK-37.6.1.3 (review)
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
