---
id: TASK-216
title: >-
  Notify key-leak handler refuses at boot timeouts that reach the webhooks
  inline deadline
status: To Do
assignee: []
created_date: '2026-12-11T16:35:00Z'
labels:
  - webhooks
  - configuration
dependencies: []
priority: low
ordinal: 594000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The Notify API-key-leak handler runs inside [webhooks] inline_processing_deadline_seconds (decisions/webhooks.md:79), so [notify_api_key_leak] revoke_timeout_seconds plus post_timeout_seconds must stay below it, or every revocation is cancelled. Today only a test checks it, on the development files (test_notify_key_leak_settings_load.py), and no test may read a deployment's file (decisions/testing.md, 2026-12-11), so a deployment that overrides either value is unchecked until a leak arrives. Make it a boot rule like the other cross-slice rules: the notify_key_leak plugin declares or validates it at registration (the host never imports a plugin that may be disabled: decisions/plugin-architecture.md), failing boot with one plugin_boot_failed naming both keys, never a value. Lane B, from the 'Tests read no deployment's configuration file' PR (human, 2026-12-11).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 With the notify_key_leak plugin enabled, revoke_timeout_seconds + post_timeout_seconds >= [webhooks] inline_processing_deadline_seconds fails boot with one CRITICAL plugin_boot_failed naming notify_api_key_leak.revoke_timeout_seconds, notify_api_key_leak.post_timeout_seconds and webhooks.inline_processing_deadline_seconds (tested with tmp_path files or slice keyword arguments)
- [ ] #2 With the plugin disabled, the rule does not run (tested)
- [ ] #3 decisions/webhooks.md records the rule with a Changes line
- [ ] #4 make check-deploy-configuration passes on production and local
<!-- AC:END -->
