---
id: TASK-37.3.1
title: >-
  Webhooks slice 3.1: the Notify key-leak feature, its sender kind and the
  sensitive-kind flag (dark)
status: To Do
assignee: []
created_date: '2026-11-30T17:07:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.3
  - TASK-25.8
references:
  - decisions/webhooks.md
  - decisions/reliability.md
  - decisions/platform-entrypoints.md
parent_task_id: TASK-37.3
priority: high
ordinal: 560000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack W layer W4b, split from TASK-37.3 (human, 2026-11-30; the size gate tripped). The Notify key-revocation handler as a small feature package registered through the webhooks hookspec, the api_key_detected sender kind with its example, the sensitive-kind flag, and the move of the [notify_api_key_leak] settings class into the feature (absorbs TASK-161, archived with this task's plan). Design input: TASK-37.3 plan D11-D16 and section 8 (Q5, Q6, Q7), awaiting approval. Production: dark for deliveries; the settings move changes one import in the live legacy handler. Change notice: none. Planned in full at pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The handler lives in its own feature package, is registered by id through the webhooks hookspec, finds the key in linear time and revokes it with async httpx through the TASK-25.8 Notify client under its own timeout settings (test)
- [ ] #2 A confirmed outcome never repeats for a delivery id; an unfinished attempt is re-executed as reliability.md rules; a failed announcement never revokes again (test)
- [ ] #3 No log, exception, fallback post or consumer carries the key, and a sensitive kind's stored envelope is emptied once the item is done (test)
- [ ] #4 The api_key_detected kind and its example load, carry both languages (French reviewed by a human) and pass injection cases (check + review)
- [ ] #5 A kind whose handler id no plugin registered fails boot naming the kind (test)
- [ ] #6 The package is in product-scope.md's area table and its enablement key in that area's table; the webhooks key stays in that area (check)
- [ ] #7 [notify_api_key_leak] is owned by one settings class, in the feature; the legacy handler reads it from there with its pins unchanged (test + make check-settings-key-ownership)
<!-- AC:END -->
