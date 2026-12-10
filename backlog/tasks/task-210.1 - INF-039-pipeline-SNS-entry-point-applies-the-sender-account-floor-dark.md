---
id: TASK-210.1
title: INF-039 pipeline SNS entry point applies the sender-account floor (dark)
status: Done
assignee: []
created_date: '2026-12-10T19:05:00Z'
updated_date: '2026-12-10T20:01:00Z'
labels:
  - webhooks
  - security
dependencies: []
parent_task_id: TASK-210
priority: high
ordinal: 588000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The pipeline's SNS entry point (capabilities/webhooks/entrypoints/http_aws_sns.py) applies the same sender-account floor as TASK-210 on the legacy route (decisions/security.md Webhooks, amended 2026-12-10). An instance with an empty topic_arns falls back to [webhooks] sns_sender_accounts; a non-empty topic_arns keeps refusing other topics. Dark: the pipeline serves no instance until TASK-37.4.3. Planned in its own session.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 An empty topic_arns falls back to the account list: a SubscriptionConfirmation or UnsubscribeConfirmation from an unlisted account is refused (403, nothing fetched) in both modes (tests)
- [x] #2 A notification from an unlisted account under an empty topic_arns follows sns_sender_account_mode: accepted and reported in report_only, refused in enforce (tests)
- [x] #3 A non-empty topic_arns refuses any other topic, listed account or not, as before (tests)
- [x] #4 An unlisted sender logs webhook_sns_sender_unlisted on security_audit with the legacy route's fields, never the URL token or SubscribeURL (tests)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Scope: the pipeline's SNS entry point applies the sender-account floor of TASK-210 (decisions/security.md Webhooks, amended 2026-12-10). Dark: the pipeline serves no aws_sns instance until TASK-37.4.3, which moves one only with a non-empty topic_arns. No ADR change: security.md already states the rule for every SNS entry point.

Changes (2 production files, ~40 LOC; 2 test files):
1. capabilities/webhooks/service.py: extract the policy-and-log step of check_sns_sender into report_sns_sender(policy, message_type, topic_arn, instance_ref) -> tuple[SenderVerdict, str | None]. It applies SnsSenderPolicy.subscription or .notification and logs webhook_sns_sender_unlisted on the security_audit logger (verdict, message_class, account, instance_ref, mode) for any verdict other than LISTED. check_sns_sender calls it and keeps the (instance, account) memory that drives the legacy route's ops-channel message. One event shape for both entry points, so the CloudWatch query in the README and the later Sentinel table (22.0e) see both.
2. capabilities/webhooks/entrypoints/http_aws_sns.py: AwsSnsProtocol builds its SnsSenderPolicy once from its injected WebhooksSettings. In decode, after the signature verifies: a non-empty topic_arns refuses any other topic as today (account not consulted). An empty topic_arns runs report_sns_sender. REFUSED returns UNAUTHENTIC (403, generic body; webhook_sns_rejected reason sender_account) before the document is built and before any SubscribeURL reaches the processor, so nothing is fetched. REPORTED continues to delivery. Module docstring states the floor.

Decisions (recommendations, for approval):
- D1 The pipeline posts no ops-channel message for an unlisted sender. Its signal is the security_audit event alone, which 22.0e carries to Sentinel. The ops-channel message stays with the legacy route until TASK-37.5. Why: the pipeline is dark, and an ops post from a capability would add a chat dependency the bot-runs-standalone rule avoids.
- D2 The floor runs after the signature check, so an unsigned message cannot write a security_audit event naming an account it chose. Same order as the legacy route.

Tests (TDD, failing first):
- tests/unit/capabilities/webhooks/test_webhooks_sns_protocol_sender_floor.py (new): AC1 (confirmation and unsubscribe from an unlisted account refused in both modes, no SubscribeURL in any result, one certificate fetch only); a listed account's confirmation decodes; AC2 (notification reported and delivered in report_only, refused in enforce); AC3 (non-empty topic_arns: other topic refused whether its account is listed or not; listed topic from an unlisted account accepted); AC4 (event fields exactly verdict, message_class, account, instance_ref, mode, log_level, event; no SubscribeURL, Token or topic in any value).
- test_webhooks_sns_protocol_verifies.py: the confirmation and unsubscribe tests install the test topic's account; the "empty allowlist accepts any verified topic" test is replaced by the floor tests above.
- Legacy tests (test_webhooks_sns_sender_check.py) stay green unchanged and prove the extraction kept the legacy behaviour.

Verification: ruff and targeted tests during work; at the end mypy then pytest under flock, and the five make checks.
Rollback: one git revert. Blast radius on merge: none in production (no instance on the pipeline).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
AC1: test_a_subscription_change_from_an_unlisted_account_is_refused_in_both_modes (both confirmation types x both modes: UNAUTHENTIC, only the signing certificate fetched, no SubscribeURL); a listed account's confirmation decodes.
AC2: test_an_unlisted_notification_is_reported_and_delivered_in_report_only (delivered, one reported event) and test_an_unlisted_notification_is_refused_in_enforce.
AC3: test_a_topic_allowlist_refuses_any_other_topic_listed_account_or_not (3 message types x listed/unlisted); a topic on the allowlist passes whatever its account, without an event.
AC4: test_an_unlisted_sender_is_one_security_audit_event_without_the_url_token_or_topic: one webhook_sns_sender_unlisted WARNING with exactly verdict, message_class, account, instance_ref, mode; no SubscribeURL, Token or TopicArn in any value. Both entry points log through report_sns_sender (service.py); the legacy check's tests pass unchanged.
Decisions (approved 2026-12-10): D1 the pipeline posts no ops-channel message, its signal is the security_audit event alone; D2 the floor runs after the signature check.
Targeted folders green in suite order: unit/capabilities/webhooks 855, integration/legacy_surface 329, modules/webhooks 169, features/notify_key_leak 102. Five make checks green.

Full gates (sequential, under flock): mypy 28 errors in 8 untouched files (baseline); pytest tests --ignore=tests/smoke: 10074 passed. ruff clean.

Review on #1976 (Copilot, 2 threads), fixed on the branch: (1) report_only delivered an unlisted notification to the pipeline's handlers, so the shipped notify_key_leak.revoke could act on it, against security.md (a content-acting handler requires a listed account in either mode). The processor now runs a kind's handler on an aws_sns instance with no topic_arns only when the envelope's TopicArn account is listed; otherwise it logs webhook_handler_skipped (handler, reason sender_unlisted, instance_ref; no topic) and the item finishes without the body posted. Tests: test_webhooks_processor_sns_handler_sender.py and test_an_unlisted_sender_revokes_nothing_in_report_only. The processor fakes and the shipped-kind test give their aws_sns instance the signed test topic as topic_arns, as every pipeline instance will have (TASK-37.4.3). (2) The protocol tests' _instance() defaults to the signed topic as allowlist, so they no longer depend on the default mode (they passed before: the default is report_only).

Gates after the review fixes (sequential, under flock): ruff clean; five make checks green; mypy 28 errors in 8 untouched files (baseline); pytest 10080 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The pipeline's SNS entry point applies the sender-account floor while an instance's topic_arns is empty: confirmations and unsubscribes from unlisted accounts are refused (403, nothing fetched) in both modes, notifications follow sns_sender_account_mode, and a set topic_arns still refuses other topics. Both entry points log webhook_sns_sender_unlisted through report_sns_sender. Dark: the pipeline serves no instance yet.
<!-- SECTION:FINAL_SUMMARY:END -->
