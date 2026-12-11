---
id: TASK-217.1
title: >-
  Legacy webhook log lines and the classic Sentinel copy carry instance_ref,
  never the URL token or the request body
status: Done
assignee: []
created_date: '2026-12-11T18:18:00Z'
updated_date: '2026-12-11T19:09:00Z'
labels:
  - webhooks
  - security
dependencies: []
parent_task_id: TASK-217
priority: high
ordinal: 596000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0c.1. The legacy route (api/v1/routes/webhooks.py) binds instance_ref instead of webhook_id and path once the record is read; webhook_invocation carries instance_ref (null for an unknown token) and the mount, never webhook_id; payload_validation_error logs the body length, not the body. The legacy store (modules/slack/webhooks.py) failure and toggle lines drop webhook_id. The legacy Slack admin (webhooks_create.py, webhooks_list.py) logs instance_ref, never the id or the URL. The classic Data Collector webhook_sent event keeps its shape with the stored record copy minus id. Production; one revert. TODO(TASK-37.5)/TODO(TASK-37.6.2) delete these files later.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 payload_validation_error logs the body length, never the body (test)
- [x] #2 The legacy Slack admin's create, reveal and toggle lines and the legacy store's lines never name the URL token or URL; they name instance_ref where the record is known (tests)
- [x] #3 The legacy-surface pins asserting webhook_invocation's webhook_id are updated with the stated reason; webhooks.md states the legacy route now meets the logging rule (review)
- [x] #4 observability.md's 2026-12-10 classic-table rule is amended: SREBot_CL keeps its old content except the stored record's id, the URL token (review)
- [x] #5 The webhook_sent sentinel_legacy line adds source_address (the caller's address as uvicorn derives it from the load balancer's forwarded header, as the audit table's SourceAddress); observability.md's webhook_sent exception names it (test, review)
- [x] #6 webhook_invocation adds the instance's name and channel when the record is known; neither is logged for an unknown token (test)
- [x] #7 No log line from a /hook request names the URL token, in any outcome (unknown, inactive, store failure, invalid body, refused, delivered, post failure), apart from the two request-path lines TASK-217.2 redacts (legacy_api_endpoint_accessed, the uvicorn access line); webhook_invocation carries instance_ref and mount instead of webhook_id (tests)
- [x] #8 The classic webhook_sent event keeps its shape with the stored record copy minus id, and the URL token masked wherever else it appears in the copy (the incident ignore button's value, a sender's own text), the Slack message unchanged; the sentinel_legacy line is otherwise unchanged (test)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-11 (plan v2). TDD. 1) Route (api/v1/routes/webhooks.py): the bound logger keeps user_agent and ip_address, drops webhook_id and path; once the record is read, instance_ref and mount (bare | api_v1, from the matched prefix) are bound with structlog.contextvars (bound and reset in the handler, so every line of the request, the legacy modules' included, such as replace_users_emails_with_mention_failed and the SNS lines, carries them; verify the binding reaches the threadpool and does not leak to the next request); webhook_invocation's fingerprint: instance_ref (null for an unknown token), mount, ip_address, user_agent, signing_indicator_present, matched_payload_type; docstring query updated. payload_validation_error logs error and body_length. 2) Store (modules/slack/webhooks.py): failure and toggle lines drop webhook_id; toggle lines name instance_ref where the item was read. 3) Slack admin: webhooks_create.py success line names instance_ref, channel, type, name, user; no id or URL; webhooks_list.py reveal and toggle lines name instance_ref (read from the item) and the user. 4) Classic copy: classic_payload's webhook is the record without id. 5) Pins: test_webhook_route_lookup_surface.py webhook_invocation assertions move to instance_ref, reason stated; a sweep test posts each outcome with a sentinel token value and asserts it appears in no captured line or Sentinel event. 6) webhooks.md section 8 and observability.md:111 lines. Human checks before merge: classic post count, fire-drill field. No change notice (team-only logs).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 human checks before implementation (both pass): (1) classic Data Collector posts still accepted after the announced 2026-09-14 retirement: /ecs/sre-bot-app, last 24 h, 1298 sentinel_event_sent lines and no sentinel_event_error (each post logs the event twice, about 650 posts); the token in the record copy does reach SREBot_CL today. (2) The fire-drill rule reads message_payload_channel_s and message_payload_blocks_s, not the record's id: dropping id changes no rule.

2026-12-11 (human-approved additions after the debugging and SIEM assessment): A2 source_address on the webhook_sent line, so Sentinel (2 years) shows where a delivery came from after CloudWatch's 30 days; SREBot_LegacyEvents_CL's Message column is dynamic, so no Sentinel repository change. A4 name and channel on webhook_invocation, so a search by the name a sender gives needs no table read. A3 is a note on TASK-191 (unknown or inactive legacy token as a security event, volume bounded by TASK-49's negative cache).

2026-12-11 implemented, TDD (new tests failed first: 14 route, 7 admin). Route (api/v1/routes/webhooks.py): the bound logger carries mount, user_agent and ip_address, no webhook_id or path; once the record is read, instance_ref and mount are bound with structlog.contextvars and reset in finally, so lines written deep in the legacy modules carry them (test: replace_users_emails_with_mention_failed carries instance_ref; the next request carries none); webhook_invocation: instance_ref (null for an unknown token), mount, webhook_name, channel (known record only), ip_address, user_agent, signing_indicator_present, matched_payload_type; payload_validation_error logs body_length. Classic copy: _classic_message drops the record's id and, found while implementing, the incident ignore button's value (the token) from the posted payload copy; the fire-drill rule reads channel and blocks only; AC #7 widened through the CLI. The webhook_sent line adds source_address. Store (modules/slack/webhooks.py): failure lines drop webhook_id; toggle lines name instance_ref once the item is read. Slack admin: create success names instance_ref (webhook_url and webhook_id gone); reveal and toggle lines name instance_ref and channel; not-found lines name only the user. Tests: test_webhook_route_log_lines_surface.py (token sweep over seven outcomes with contextvars merged, invocation fields, binding scope, body length, Sentinel line and classic copy), test_webhook_admin_log_lines_surface.py; pins updated with the reason in their docstrings (test_webhook_route_lookup_surface.py, tests/modules/slack). ADRs: observability.md classic-table and webhook_sent sentence plus Changes entry; webhooks.md section 8 plus Changes entry. AC #8 (was #1) reworded: the two request-path lines are TASK-217.2's. Still open elsewhere: the Slack message's ignore button carries the token (TASK-37.4.3 AC #6, TASK-145.7.11). Gates (cd app, flock, sequential): ruff clean; format clean; lint-imports 19 kept; check_settings_key_ownership, check_package_shape (after removing a stale ignored cloud_accounts __pycache__ from #1986's checkout), check_test_seams, check_task_references OK; mypy Found 28 errors in 8 files (the baseline; one new assignment error in the route fixed and rerun); pytest 10338 passed, 8 skipped. The worktree venv was synced from the lock (valkey from #1988 was missing). No change notice (team-only logs).

2026-12-11 Copilot review on #1992 (1 thread, real): only the generated ignore button's exact value was removed, so a sender that put its own URL in the payload still reached the classic table. Fix: _classic_message masks the token in every string, key and list item of the copy with the pipeline's ***REDACTED*** mask (the ignore button's value now carries the mask instead of losing the key); test_webhook_route_classic_sentinel_event_masks_a_token_the_sender_put_in_its_payload (text and a block's text object; Slack post unchanged); AC #7 reworded to AC #8 through the CLI; observability.md sentence and Changes entry match. ruff, format, targeted tests (488 passed) green; mypy clean on the changed file.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The legacy webhook route, store and Slack admin log instance_ref, never the URL token or the request body; webhook_invocation names instance_ref, mount, name and channel; the webhook_sent line adds source_address; the classic Sentinel copy drops the record's id and the ignore button's token value. ADRs updated. Request-path lines follow in TASK-217.2.
<!-- SECTION:FINAL_SUMMARY:END -->
