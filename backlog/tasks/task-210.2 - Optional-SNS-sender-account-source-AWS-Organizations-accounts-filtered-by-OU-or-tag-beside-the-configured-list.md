---
id: TASK-210.2
title: >-
  Optional SNS sender-account source: AWS Organizations accounts filtered by OU
  or tag, beside the configured list
status: To Do
assignee: []
created_date: '2026-12-10T19:05:00Z'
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
- [ ] #1 With no source registered, the effective list is the configured list and behaviour is unchanged (tests)
- [ ] #2 With the Organizations source registered, the effective list adds only accounts that pass the configured OU or tag filter; a sandbox account outside the filter stays refused (tests)
- [ ] #3 A source failure or timeout keeps the last good read within its cache bound, then the configured list alone; the floor never accepts an account neither list holds (tests)
- [ ] #4 The webhooks capability reads the source only through its contract; the AWS implementation is registered at startup, never imported by the capability (import contracts)
- [ ] #5 security.md states the filter rule and the sandbox rule; plugin-architecture.md or cloud-portability.md records the optional binding; the managed-content assessment of per-instance topic_arns is recorded (review)
<!-- AC:END -->
