---
id: TASK-171.1
title: >-
  Audit-stream log lines for Sentinel: the legacy envelope on its own logger,
  webhook_handler_skipped on security_audit, webhook_sent without payload; ADR
  ruling
status: Done
assignee: []
created_date: '2026-12-10T21:38:00Z'
updated_date: '2026-12-10T23:25:00Z'
labels:
  - integrations
  - security
dependencies: []
parent_task_id: TASK-171
priority: high
ordinal: 590000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0e.1 (TASK-171 plan v3). The app's side of the platform route: every line the subscription filter will select carries the fields the Sentinel rule's transform reads. log_to_sentinel also writes one INFO line on the sentinel_legacy logger (event, sentinel_message) beside the unchanged Data Collector post; webhook_sent's message becomes the webhook id only (webhooks.md); webhook_handler_skipped (reason sender_unlisted) moves onto the security_audit logger. The ADR ruling rides here. Needs no Azure output; nothing reads the new line until TASK-171.2.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 log_to_sentinel writes one INFO line on the sentinel_legacy logger with event set to the legacy event name and sentinel_message to the caller's flat allowlist (typed Mapping[str, str]), and still posts to the Data Collector API
- [x] #2 The webhook_sent line carries instance_ref (when the record has one) and channel only, never the URL webhook_id, the stored record or the posted payload
- [x] #3 The provision_entities line carries flat integration, entity, operation and status names plus the affected account and group addresses (user, group), never the provisioned record
- [x] #4 webhook_handler_skipped with reason sender_unlisted is logged on the security_audit logger
- [x] #5 cloud-portability.md, observability.md, outbound-clients.md, configuration.md and deployment.md record the platform route, the column sources, the line allowlist and its two named exceptions, the 2-year Sentinel retention and the put-parameter exception
- [x] #6 SREBot_CL receives exactly its old content (webhook_sent with the stored record and payload, provisioning with the event dict and the entity record), because existing alert rules read it until TASK-171.3
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (scope approved with TASK-171 plan v3, 2026-12-10). 1. integrations/sentinel/client.py: log_to_sentinel writes one INFO line on the sentinel_legacy logger (event, sentinel_message) before the unchanged Data Collector post; TODO(TASK-171.3) marks the post. 2. api/v1/routes/webhooks.py: webhook_sent carries {webhook_id} only. 3. capabilities/webhooks/service.py: webhook_handler_skipped on the module's security_audit logger; README line. 4. ADRs: cloud-portability.md rule 2, observability.md (log destinations, Sentinel tables with the column sources, 2-year retention, classic table), outbound-clients.md (Sentinel out of scope), configuration.md (tolerated slice deleted by TASK-171.3), deployment.md (put-parameter exception, data-source inputs). Tests first: tests/integrations/sentinel/test_sentinel_legacy_line_write.py, a webhook_sent case in test_webhook_route_lookup_surface.py, a logger-name case in test_webhooks_processor_sns_handler_sender.py (recording structlog logger factory, no internal patch).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10: AC #1-#3 verified by tests written first and seen failing: test_sentinel_legacy_line_write.py (4), test_webhook_route_sentinel_event_carries_the_webhook_id_only, test_the_skip_is_a_security_audit_event. AC #4: the five ADR edits. Targeted folders in suite order (legacy_surface, integrations/sentinel, unit/capabilities/webhooks, unit/features/incident): 4841 passed. ruff clean; check-import-contracts 19 kept 0 broken, settings-key-ownership OK, package-shape OK (2 baselined), test-seams OK (38 strict, 4 legacy baselined), task-references OK (89 baselined). AC #5 is the human check before merge.

2026-12-10 full gates, sequential under flock: mypy . 28 errors in 8 untouched files (infrastructure/i18n resolvers and service, modules/role, five legacy modules/webhooks pattern files), the baseline; pytest tests --ignore=tests/smoke: 10192 passed. Stays In Progress until the human confirms AC #5.

2026-12-10 Copilot review on #1978 (3 threads, all real, fixed at once): (1) webhook_sent carried the URL webhook_id, a credential (webhooks.md: instance_ref in logs); now instance_ref, or an empty message for a record the upgrade job has not reached. (2) the legacy line copied any message; provisioning passed the whole entity record with a dict event, so provisioning now sends provision_entities with flat names and log_to_sentinel's message is typed Mapping[str, str] (the allowlist stays with each caller, per observability.md). (3) the new test moved to tests/unit/integrations/sentinel/. Tests first: test_webhook_route_sentinel_event_carries_the_instance_ref_only (2 cases), test_provision_entities_sentinel_event_never_carries_the_entity_record and the success-case call assertion; targeted folders 4875 passed; ruff and the five make checks OK. Unrelated: the github-actions failure comment on #1978 is comment-failure-action v0.1.1 counting the skipped security-report job (TASK-160, #1977) as failed; the run succeeded.

2026-12-10 full gates after the review fixes, sequential under flock: mypy . 28 errors in the same 8 untouched files (baseline); pytest tests --ignore=tests/smoke: 10194 passed. Stays In Progress until the human confirms AC #6.

2026-12-10 human check (former AC #6): alert rules read SREBot_CL (5 rules: 4 provisioning, 1 fire drill), including the fields the review fix had removed (the provisioning event dict, the account and group addresses, the webhook_sent payload channel and blocks). Human decision: SREBot_CL keeps its old content until TASK-171.3 (log_to_sentinel's classic_payload); the new line keeps the allowlist, with the account and group addresses on provision_entities and instance_ref and channel on webhook_sent (the fire drill uses its own webhook, so its new rule matches instance_ref and channel). Replacement queries for the new table were drafted for the human in chat; the rules live outside this repository. Tests first: test_a_classic_payload_is_posted_unchanged_while_the_line_keeps_the_allowlist, test_webhook_route_sentinel_line_carries_the_instance_ref_and_channel_only (2 cases), test_provision_entities_line_names_the_account_and_never_the_record, the success-case call assertion; 89 passed in the touched files.

2026-12-10 full gates after the classic-payload change, sequential under flock: mypy . 28 errors in the same 8 untouched files (baseline); pytest tests --ignore=tests/smoke: 10195 passed; ruff and the five make checks OK. No human check left open: Done in the closing commands.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The audit-stream log lines for the platform route: log_to_sentinel writes a sentinel_legacy line with each caller's flat allowlist (webhook_sent: instance_ref and channel; provision_entities: names plus the account and group addresses) while SREBot_CL keeps its exact content for its alert rules until TASK-171.3; webhook_handler_skipped is a security_audit event; the ADRs record the route, the column sources, the allowlist exceptions, 2-year retention and the put-parameter exception.
<!-- SECTION:FINAL_SUMMARY:END -->
