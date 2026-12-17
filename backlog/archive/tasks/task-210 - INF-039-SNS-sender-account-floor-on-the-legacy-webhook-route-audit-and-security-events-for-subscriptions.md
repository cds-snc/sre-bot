---
id: TASK-210
title: >-
  INF-039: SNS sender-account floor on the legacy webhook route, audit and
  security events for subscriptions
status: Done
assignee: []
created_date: '2026-12-10T16:29:00Z'
updated_date: '2026-12-10T17:18:00Z'
labels:
  - security
  - webhooks
dependencies: []
references:
  - decisions/security.md
  - decisions/webhooks.md
  - decisions/observability.md
  - decisions/outbound-clients.md
  - >-
    https://docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message.html
priority: high
ordinal: 587000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0a, INF-039 (CCCS, reported MEDIUM/P2). The legacy webhook route confirms an AWS SNS subscription for any signed SubscriptionConfirmation from any AWS account (modules/webhooks/aws_sns.py), and any validly signed notification reaches the shared SNS handlers, including the API-key revoke handler. Past-abuse search (2026-12-10, read-only, totals): about 100 confirmations since 2022-09 from 30 accounts, all in the organisation (8 personal sandboxes); none foreign.

Scope:
- An SNS sender-account floor shared by the legacy route and the pipeline: [webhooks] sns_sender_accounts (12-digit AWS account ids, production values in production.toml: configuration.md, an account id is not secret) and sns_sender_account_mode (report_only | enforce, default report_only).
- Legacy route: a SubscriptionConfirmation from an unlisted account is never fetched and answers 403, in both modes; a listed one is fetched only when SubscribeURL is https on an SNS host, without redirects and with the sns_fetch_timeout_seconds timeout. A notification from an unlisted account is refused in enforce and reported in report_only; the API-key revoke handler never revokes or posts to the leak channel for an unlisted account in either mode. The builtin id and webhook_id=TopicArn log bugs are fixed.
- A confirmed subscription and an unsubscribe are audit records (surface webhook, actor machine aws-sns / the TopicArn); a refused sender is a security_audit event.
- ADRs: security.md and webhooks.md fail closed on topics with the account floor; outbound-clients.md no redirects for a caller-supplied URL; observability.md the webhook surface, the SNS actor, refused senders as security events, and the Sentinel table contract (three DCR tables by record shape).
Not here: the pipeline floor (22.0a.2), the URL token out of legacy logs (22.0c), legacy Slack admin audit (22.0d), Sentinel delivery (22.0e/22.0f, TASK-171, TASK-25.7).

Production: prod. Blast radius: new SNS subscriptions from unlisted accounts are refused at once (existing subscriptions are unaffected); notifications are reported, not refused, until a separate enforce PR; the revoke handler requires a listed account. Rollback: one revert. Change notice: action needed (owners of SNS topics in unlisted accounts ask to be listed before enforce).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A SubscriptionConfirmation from an unlisted account is never fetched and answers 403, in both modes and with an empty list (tests)
- [x] #2 A listed SubscriptionConfirmation is fetched only for an https SNS-host SubscribeURL, without redirects and with the configured timeout (tests)
- [x] #3 An unlisted notification is refused in enforce and reported (event, one ops message per instance and account) and delivered in report_only (tests)
- [x] #4 The API-key revoke handler never revokes or posts to the leak channel for an unlisted account, in either mode (tests)
- [x] #5 A confirmed subscription and an unsubscribe leave an audit record; a refused sender logs one security_audit event without the URL token or SubscribeURL (tests)
- [x] #6 Production lists the sender accounts with mode report_only; ci and local list none (test, counts only)
- [x] #7 security.md, webhooks.md, outbound-clients.md and observability.md state the floor, the redirect rule, the audit and security events and the Sentinel table contract (review)
- [x] #8 The action-needed developer change notice is drafted for sending before the merge (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, approved by the human 2026-12-10 after a program-scope assessment.

Decisions:
- Q1 floor: fail closed on topics; the organisation's sender-account list is the floor until an instance's topic_arns is set. Reverses security.md 'enforced once backfilled', webhooks.md 'unset means no topic allowlist', TASK-37.2.2 D10 and TASK-37.4.3's 2026-12-01 note (correction notes added). AWS: reject a message with an unexpected TopicArn; no endpoint-side account control exists, so the account inside the TopicArn is the practical floor.
- Q1b: personal sandbox accounts are not listed unless an owner asks; production lists 22 accounts.
- Q2: the notification mode is report_only | enforce (not monitor, which auth_tier uses); new subscriptions are refused at once, as admission controls check at creation.
- Q3: account ids stay in production.toml (configuration.md: an AWS account id is shared deliberately, not secret).
- Q4: the SubscribeURL host rule (security.md) applies to the legacy confirm; outbound-clients.md gains: a URL a caller supplied is fetched without redirects (OWASP SSRF).
- Q7: the URL token leaves the legacy logs in 22.0c. Q8: the pipeline floor is 22.0a.2 (dark).
- Q9: observability.md gains the webhook surface and an SNS machine actor (issuer aws-sns, subject the TopicArn); a confirmed subscription and an unsubscribe are audit records; a refused sender is a security_audit event (OWASP: security log apart from the audit trail; ASVS 16.3.1, 16.3.3).
- Sentinel contract (human, 2026-12-10): three DCR tables by record shape (SREBot_Audit_CL, SREBot_SecurityEvents_CL, SREBot_LegacyEvents_CL) documented in observability.md; a new event reuses a shape, a new column or shape needs a Sentinel repository PR first; columns are only added.

Steps (TDD, failing tests first):
1. capabilities/webhooks/domain/sns_senders.py: topic_account (strict ARN parse) and SnsSenderPolicy (admits_subscription, notification verdict); exported through capabilities/webhooks/api.py with is_sns_host_url.
2. WebhooksSettings: sns_sender_accounts (12 digits, unique), sns_sender_account_mode; base.toml defaults; production.toml values and report_only.
3. Legacy: the route passes the instance_ref and an audit context to handle_webhook_payload -> process_aws_sns_payload; confirm/refuse/report as the ACs; the revoke handler takes the verdict; log and ops-message fixes.
4. Audit records through capabilities/audit (AuditSurface.WEBHOOK, machine actor), the refusal on security_audit.
5. ADR edits (security.md, webhooks.md, outbound-clients.md, observability.md) and the README procedure for listing an account.
6. Task hand-offs (22.0b): TASK-37.4.2.2, 37.4.3, 37.5, 37.6.1.3, 37.2.2, 171, 191, 48 notes.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 implementation: the capability owns the floor (check_sns_sender in capabilities/webhooks/service.py over domain/sns_senders.py; [webhooks] sns_sender_accounts, sns_sender_account_mode, sns_topic_arn_max_chars, sns_unlisted_sender_memory); the legacy route reaches it through capabilities.webhooks.api (transitional exports, TODO(TASK-37.5)). AC1/AC3: unlisted confirmations and unsubscribes answer 403 with nothing fetched in both modes and with an empty list; unlisted notifications are delivered and reported in report_only, 403 in enforce; one webhook_sns_sender_unlisted WARNING on security_audit per message (verdict, message_class, account, instance_ref, mode), one ops message per (instance, account) per process (test_webhooks_sns_sender_check.py, test_webhooks_aws_sns_sender_floor.py, test_webhook_route_sns_sender_floor_surface.py). AC2: SubscribeURL must pass the SNS host rule; fetched with allow_redirects=False and sns_fetch_timeout_seconds; a redirect, non-2xx or network error is a failed confirmation. AC4: api_key_detected checks sns_sender_listed first (test_api_key_detected.py). AC5: a confirmed or ended subscription is an audit record (surface webhook, actor machine aws-sns with the TopicArn, target the instance_ref or unreferenced), recorded after the answer; a refused one leaves none (test_webhooks_sns_subscription_audit.py and the surface test). AC6: test_webhooks_settings_sns_senders.py (production count and report_only; ci and local none). AC7: security.md, webhooks.md, outbound-clients.md (redirect rule; Sentinel adapter owner corrected to TASK-25.7), observability.md (webhook surface, SNS actor, refusals as security_audit events, Sentinel tables contract); README procedure for listing an account. AC8: notice drafted in the session handoff, to be sent before the merge. The pipeline entry point's floor is the next task (dark). Gates: ruff clean; make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams and check-task-references OK; mypy 28 errors in 8 untouched files (infrastructure/i18n, modules/role, legacy webhook patterns), the same 28 in a checkout without this change; pytest 9973 passed. Pre-existing, not fixed: tests/modules/webhooks/test_webhooks_aws_sns_notification.py clears NOTIFICATION_HANDLERS, so the SNS surface tests fail when that file runs first (suite order passes). Open human check before merge: the account that sends Notify leaked-key alerts is on the production list.

2026-12-10 human check passed: the Notify production account's https subscriptions to the bot come from 1 account, and it is on the production list (tmp/deploy-checks/task-210-notify-topics-20261210T171819Z.txt, not committed).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
SNS sender-account floor on the legacy webhook route (INF-039): unlisted confirmations and unsubscribes answer 403 with nothing fetched; notifications report_only (production) or enforce; the leaked-key revoke needs a listed account; SubscribeURL host rule, no redirects, configured timeout; subscription changes are audit records (surface webhook), unlisted senders security_audit events; production lists the organisation's accounts. ADRs: security, webhooks, outbound-clients (redirect rule), observability (Sentinel tables contract).
<!-- SECTION:FINAL_SUMMARY:END -->
