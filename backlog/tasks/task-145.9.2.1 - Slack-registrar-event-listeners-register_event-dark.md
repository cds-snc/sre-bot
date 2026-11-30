---
id: TASK-145.9.2.1
title: 'Slack registrar: event listeners (register_event), dark'
status: Done
assignee:
  - '@me'
created_date: '2026-11-30T14:58:00Z'
updated_date: '2026-11-30T15:20:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.7.10
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.2
priority: medium
ordinal: 556000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L10b.1. Steps in TASK-145.9.2's plan, section 3, L10b.1. Contract, provider, plugin registrar and fake; transport-slack.md Events paragraph. No consumer yet.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A plugin registers one listener per Slack event type; a blank or duplicate type, or one registered after startup, is refused
- [x] #2 A registered listener runs ahead of a legacy listener of the same event type (dispatch test)
- [x] #3 decisions/transport-slack.md states event registration; ruff, mypy, lint-imports, the make checks and pytest pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30: SlackCommandRegistrar.register_event(event_type, listener) in the contract, provider, plugin registrar and fakes: one listener per Slack event type across every plugin, no prefix, no matcher, attached with the other listeners and so ahead of the legacy ones. transport-slack.md Events paragraph. Dark: no plugin calls it. Also in this PR: migration.md step 5 (a verified successful deploy is the post-deploy check unless the plan names a risk the tests cannot reach) and the approved planning edits (TASK-145.9.2 and its subtasks, 189, 99, 147.1, 145.10.4, 200, 201; TASK-145.7.10 Done).
Evidence (from app/): ruff check and format clean; import contracts 16 kept; settings-key-ownership OK; package shape 2 baselined; test seams 47/7; fake coverage 4; mypy 32 errors in 10 files, the 18.L9b.1 baseline, none in touched files; targeted 515 passed; pytest tests --ignore=tests/smoke 8276 passed. 41 production lines added in 3 files.
Nothing is left for a human check.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Slack events register through the registrar: one listener per event type, ahead of the legacy ones. Dark; full suite 8276 passed.
<!-- SECTION:FINAL_SUMMARY:END -->
