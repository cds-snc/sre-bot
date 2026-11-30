---
id: TASK-125
title: >-
  Build the app/capabilities/notifications/ capability with its first consumer,
  the access 'no approvers found' operator alert
status: To Do
assignee: []
created_date: 2026-09-24 20:07
updated_date: '2026-11-30T17:16:00Z'
labels:
  - plugin-architecture
  - capabilities
  - notifications
milestone: m-4
dependencies:
  - TASK-106
  - TASK-109
  - TASK-110
  - TASK-114.2
  - TASK-26.1
references:
  - decisions/plugin-architecture.md
  - decisions/platform-entrypoints.md
  - decisions/cloud-portability.md
  - https://github.com/cds-snc/sre-bot/issues/1671
priority: medium
type: feature
ordinal: 273000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/plugin-architecture.md lists notifications among the shared business capabilities, and decisions/platform-entrypoints.md makes "messaging people or channels outside a request" a capability with one adapter per platform. Nothing exists yet: app/infrastructure/notifications/ was a README placeholder (deleted by TASK-32). Capabilities are never built speculatively, so this one is built with its first real consumer: the access/request "no approvers found" operator alert, published today as an in-process event (TASK-30 deletes the bus).

Scope:
- create app/capabilities/notifications/ with api.py (a Protocol shaped by the operator-alert need: notify a channel or a person, with a transport-neutral message intent), a Slack adapter that sends through the Slack client factory (TASK-25.4) with a bot-scoped credential, an in-memory fake, and a README with its classification and feature consumer;
- register it through its entry point and enablement key.
Its vocabulary is the organization's (reach a person, post to a channel), not Slack's. Routing a person to their chat home arrives later with the people capability (TASK-83).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 app/capabilities/notifications/ matches the capability layout; api.py exposes a Protocol shaped only by its first consumer's need, and its README names access as a consumer
- [ ] #2 Only adapters/ imports app.integrations; the Slack adapter classifies failures with classify_slack_error into OperationResult
- [ ] #3 An in-memory fake of the notifications Protocol lives in the package and is exercised by tests
- [ ] #4 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-26 (TASK-37.2.3, human-approved): the webhooks capability has its own ChannelPoster port (platform-neutral ChannelMessage, one adapter per WorkplaceSystem) for posting alerts and notifications outside a request. At this task's planning, decide whether the webhooks Slack adapter moves onto the notifications capability.

2026-11-30 (TASK-37.3 plan, human-approved): TASK-37.3.1's Notify key-leak feature posts its outcome through its own Slack adapter (platform-entrypoints.md Path B), since this capability's first consumer is access; it is a later consumer.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-25T19:10:00Z

---

2026-11-25 (human, TASK-193 approved): the notifications intent carries the bot's own wording as MultilingualText (contracts/i18n/languages.py) in the instance languages for shared targets and the person's language for a direct one; forwarded content keeps its source language (decisions/languages.md).

---

created: 2026-11-25T19:24:00Z

---

2026-11-25 (TASK-193 implemented): MultilingualText and LanguagePolicy live in contracts/languages.py (not contracts/i18n/languages.py as the earlier comment said).

---
<!-- COMMENTS:END -->
