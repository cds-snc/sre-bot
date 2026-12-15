---
id: TASK-37.4.4
title: >-
  Rejected-delivery capture and a per-instance content tier (monitor | enforce)
  before cutover
status: To Do
assignee: []
created_date: '2026-12-15T21:34:00Z'
updated_date: '2026-12-15T21:41:00Z'
labels:
  - webhooks
  - security
  - migration
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.2.2
parent_task_id: TASK-37.4
priority: high
ordinal: 614000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.7a (doc-11; approved 2026-12-15 by the human after a program-scope assessment, proposals v2, P2). After cutover the new route answers 400 to a body that fails its instance's protocol and 415 to an unexpected content type, and keeps nothing; SNS does not retry a 4xx, and a 2-3 week observation window will miss rare senders (50 of 105 active instances had no matched traffic in the 2026-12-01 export). This extends packet Q6's approved fail-soft rule (unmatched and render failures are persisted, answered 200 and replayable) to content refusals of authenticated deliveries, as Hookdeck keeps rejected requests with their reason and retries them, and as a queue's dead-letter queue keeps poison messages for redrive.

Scope: an inbox state for a rejected delivery with its reason, the raw body under the body cap for an authenticated instance only, listed with the instance's deliveries and replayable after a fix; an unauthenticated request (unknown id, bad signature, an SNS body that cannot be decoded and so cannot be signature-checked) stores metadata only; a per-instance `content_tier` field (monitor | enforce), its own field and separate from `auth_tier`: auth_tier governs authenticity, which a signed protocol such as SNS always enforces (TASK-47), and content_tier only what a content refusal answers, so an SNS instance can be content monitor while its signature stays enforced (the two words are borrowed from auth_tier, the field is not): monitor answers 200, posts the fallback rendering and captures; enforce answers the 4xx and still captures; upgraded instances start in monitor, instances created through WebhookAdmin in enforce; a per-instance cap on captured items until TASK-49's rate limit lands; passthrough drops are not refusals (the item records the dropped field names, never values). webhooks.md states the capture, the tier and the unauthenticated rule (rides with this task's PR). The instance-model field goes through domain-model-evolution at planning.

Production: dark until TASK-37.4.3 moves an instance. Change notice: covered by TASK-48.1's observation notice.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 For an instance whose authenticity passed (SNS signature, HMAC, or the legacy tier's URL), a delivery refused for its content (protocol decode, content type, a size or passthrough-limit rule) is persisted as a rejected inbox item with its reason, listed with the instance's deliveries and replayable after a fix (test)
- [ ] #2 An unauthenticated request (unknown id, bad signature, an SNS body that cannot be decoded) stores no body, only metadata (test)
- [ ] #3 Content tier monitor answers 200 and posts the fallback rendering (no body for an instance with a sensitive kind); enforce answers the 4xx; both capture (test)
- [ ] #4 `content_tier` is its own optional instance field, independent of auth_tier (an SNS instance can be content monitor while its signature is always enforced); the upgrade job writes monitor on existing records, WebhookAdmin creates instances in enforce, shows the field and PATCHes it under the revision guard with an audit record; a record without it does not move to pipeline, and an unknown value is unreadable, never defaulted (test)
- [ ] #5 A captured body is the raw bytes under the body cap, never logged, kept for the inbox TTL; past a per-instance cap on captured items (a [webhooks] setting) capture stops and logs once (test)
- [ ] #6 A passthrough drop is recorded on the item by field name, never value, and the message still posts (test)
- [ ] #7 webhooks.md states the capture, the content tier and the unauthenticated rule, with a Changes line (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 (#2017 Copilot review, fixed): content_tier is a distinct field, not auth_tier reused: the two dimensions differ (authenticity versus content refusals), and TASK-47 keeps signed protocols always enforced. Description and AC #4 reworded.
<!-- SECTION:NOTES:END -->
