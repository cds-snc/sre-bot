---
id: TASK-210.2
title: >-
  Optional SNS sender-account source: AWS Organizations accounts filtered by OU
  or tag, beside the configured list
status: Done
assignee: []
created_date: '2026-12-10T19:05:00Z'
updated_date: '2026-12-15T16:08:00Z'
labels:
  - webhooks
  - security
  - aws
dependencies:
  - TASK-210.1
parent_task_id: TASK-210
priority: medium
ordinal: 589000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Today the SNS sender-account floor reads one static list, [webhooks] sns_sender_accounts in the environment's configuration file, changed by a reviewed pull request (TASK-210). This task adds an optional second source so a new organisation account does not wait for a pull request: a contract in contracts/ that a deployment with an AWS Organizations binding implements (the existing Organizations adapter in packages/aws_platform, through its assumed organisations role), registered as a plugin at startup. The effective list is the configured list plus the organisation accounts that pass a filter (an organisational unit or an account tag, a setting); personal sandbox accounts are excluded by that filter, as security.md requires. The last good read is cached for a bounded time; when the source is unavailable the configured list still applies, so the floor never opens and a refused confirmation is the worst case. A deployment without an AWS binding (the bot hosted on Azure or GCP still receives SNS deliveries) uses the configured list alone. The webhooks capability reads the source through the contract only (import contracts). Planning assesses decisions/managed-content.md: the organisation-wide list stays configuration (a security policy that changes rarely; the pull request review is its approval), while an instance's topic_arns, already managed content behind WebhookAdmin and owner-scoped by TASK-37.6.3, is the per-instance path; planning decides whether an owner may name a topic in an unlisted account there (for example a sandbox) and how that write is approved and audited. Wanted before sns_sender_account_mode moves to enforce.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With no account source available, the effective list is the configured list and behaviour is unchanged (tests)
- [x] #2 With the source available, the effective list adds only ACTIVE accounts under the configured included account groups and outside the configured excluded groups; a sandbox account stays refused (tests)
- [x] #3 A source failure or timeout keeps the last good read within its maximum age, then the configured list alone; the floor never accepts an account neither list holds (tests)
- [x] #4 The webhooks capability reads organisation accounts only through the cloud_accounts capability's api.py; the AWS Organizations adapter lives in that capability and nothing outside it imports it (import contracts, fake coverage)
- [x] #5 security.md states the account-group filter and the sandbox rule; reliability.md the per-replica read cache rule; dependency-injection.md the refreshed-view rule; managed-content.md and webhooks.md the per-instance topic_arns ruling (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, approved 2026-12-11 (human) after a program-scope assessment. Coordinator of TASK-210.2.1 and TASK-210.2.2; a configuration PR then lists production's account groups.

Decisions
D1 Filter by account group (an AWS organisational unit; an Azure management group or a GCP folder in another binding), never by tag: OUs group accounts by function and controls, tags serve attribution and cost (AWS Organizations best practices). Two settings, both group ids in the environment's configuration file only: the included groups (each and every group under it, recursive) and the excluded groups (excluded wins, with their subtrees; production excludes the sandbox group). Accounts in State ACTIVE only (Status was retired 2026-09). Ids, never names: a group can be renamed.
D2 A capability, capabilities/cloud_accounts, not a contracts/ Protocol registered by the host: plugin-architecture.md says an optional backing is a capability whose provider resolves to a no-op answering is_available() false; TASK-88 dissolves packages/aws_platform and promotes Organizations reads to a capability on a second consumer, which the webhooks floor is. Vendor-neutral vocabulary in api.py (account groups, accounts); the AWS Organizations adapter in the capability's adapters/; an in-memory fake (cloud-portability.md contract 4).
D3 The adapter walks list_organizational_units_for_parent and list_accounts_for_parent, paginated, through the organisations role.
D4 Each replica keeps its own snapshot, refreshed by a Tier-1 interval job; a failed read keeps the last good snapshot until its maximum age (default 6 h), then the configured list alone (static stability). A per-replica cache of an external read is not shared state when each replica converges alone and its age is bounded (reliability.md gains the rule; precedents: the SNS certificate cache, the webhook secret TTL).
D5 A value refreshed at runtime reaches a service as an injected read-only view read at each use, never captured at construction (dependency-injection.md gains the rule; the .NET IOptionsMonitor.CurrentValue pattern); configuration files stay unreloaded.
D6 An instance's topic_arns cannot name a topic in an account outside the effective list (security.md: an account is added by a pull request; the TASK-37.6.1.3 write-time check reads the effective list). The pull request is the owner's ask and its review the approval; no approval mechanism is added.

Order: TASK-210.2.1 (dark, no consumer), TASK-210.2.2 (the floor reads the effective list; behaviour unchanged while no group is listed), then the configuration PR after the organisations role is shown to allow the two listings. Wanted before sns_sender_account_mode moves to enforce.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 planning: the description's contracts/ Protocol registered as a plugin is superseded by D2 (plan v2); AC #2 and #4 reworded accordingly (tag filter dropped, account groups configurable). Notes on TASK-88 and TASK-37.6.1.3.

2026-12-11 (human-approved): no manual organisations-role check before the configuration PR. The bot's task role already assumes the organisation role, and the floor fails safe, so the configuration PR lists the account groups while sns_sender_account_mode stays report_only. Its evidence is the refresh log line after the deploy: an account count above 0 and no UNAUTHORIZED. A denial logs a WARNING, the floor keeps the configured list, and the grant goes to the organisation account's own repository.

2026-12-14: all ACs met by TASK-210.2.1 (#1986) and TASK-210.2.2. Stays In Progress for the configuration PR that lists production's account groups; its evidence is webhook_sns_sender_groups_refresh with outcome ok and account_count above 0 on every replica.

2026-12-15 (human-approved): production includes the whole organisation by its root id and excludes the sandbox and quarantine units; sandbox accounts that need webhooks are listed one by one in sns_sender_accounts (the configured list holds them whatever group excludes them), found from the webhook_sns_sender_unlisted reports after the groups deploy. The root and unit ids are non-public by the organisation's choice (they map it for social engineering, although AWS treats such ids as not secret): two SSM parameters, /sre-bot/WEBHOOKS__SNS_SENDER_ACCOUNT_GROUPS and /sre-bot/WEBHOOKS__SNS_SENDER_EXCLUDED_ACCOUNT_GROUPS (JSON lists), never in a file, a task or a pull request. The configuration PR became two: the SSM names (terraform/ssm.tf) and the fields made env_only (base.toml keys removed, configuration.md, security.md, webhooks README). The env_only PR merges first, since until then the startup configuration summary logs the values in full; a parameter holding terraform's placeholder fails boot, so both values are set right after the SSM apply and before any deploy. Org-unit check passed 2026-12-15 as sre_bot_role (ListAccountsForParent and ListOrganizationalUnitsForParent; ListRoots and ListParents denied, as expected). Gates on the env_only branch: ruff clean, mypy baseline 28 in 8, pytest 10830 passed with one failure, the .env.example drift test, fixed by make env-example before the commit.

2026-12-15, #2012 review (Copilot, 3 threads, all real): an env_only field was still read from a configuration file, so a slice build now refuses a non-empty env_only value in any file (contracts/configuration.py, naming file and key, never the value; the access permission-set test that read ARNs from a file now reads the environment); base.toml keeps both group keys empty, as configuration.md requires, instead of removing them; the README shows the full put-parameter commands. Full gates after the fix: mypy baseline 28 in 8, pytest 10833 passed plus the corrected access test.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The SNS sender floor adds the organisation's active accounts by account group beside the configured list (TASK-210.2.1, 210.2.2); production includes the whole organisation and excludes the sandbox and quarantine units, ids in SSM; sandbox accounts are listed one by one.
<!-- SECTION:FINAL_SUMMARY:END -->
