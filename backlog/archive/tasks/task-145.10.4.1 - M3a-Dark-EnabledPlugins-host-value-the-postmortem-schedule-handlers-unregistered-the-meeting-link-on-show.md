---
id: TASK-145.10.4.1
title: >-
  M3a Dark: EnabledPlugins host value, the postmortem schedule handlers
  unregistered, the meeting link on show
status: Done
assignee: []
created_date: '2026-12-07T16:35:00Z'
updated_date: '2026-12-07T17:40:00Z'
labels:
  - incident
  - features
  - slack
dependencies: []
parent_task_id: TASK-145.10.4
priority: medium
ordinal: 568000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M3a (bottom of the new Stack M from main), dark. The host publishes EnabledPlugins; postmortem/entrypoints/slack.py holds the schedule command, the dispatch_action previews, the submission and the nudge button, built but not registered (no plugin.py, no entry point); response's stale notice takes a schedule flag (default unchanged); incident show displays the postmortem meeting link from the record (TASK-145.10 AC #7), unreachable until M3b writes a reference. Plan: TASK-145.10.4 section 2 (M3a), approved 2026-12-07 (human).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 contracts/plugins EnabledPlugins (frozen; is_enabled) is registered by the host once plugins are loaded, from the loaded entry-point names; a disabled and a not-installed plugin both read as not enabled; nothing reads it yet
- [x] #2 postmortem/entrypoints/slack.py register() registers the schedule command (schedule and schedule retro), the three preview block actions (views.update with the overview), the view submission (working view, then the outcome or error view) and the nudge button (block action and the archive_channel/schedule_retro scoped alias); nothing calls register() yet
- [x] #3 The schedule view's two pickers and start-offset input dispatch their actions
- [x] #4 response's stale_notice takes schedule (default True, callers unchanged) and leaves the schedule button out when false
- [x] #5 incident show displays the postmortem meeting link from the record when it holds one, in the opener's language (TASK-145.10 AC #7)
- [x] #6 decisions/plugins.md states that a feature reads EnabledPlugins only to show or hide a control another plugin answers and never calls that plugin, with a Changes line
- [x] #7 ruff, mypy, the make checks (import contracts, settings key ownership, package shape, test seams, task references) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-07 (human: split and OQ1 (a) as recommended). Layer section of TASK-145.10.4's plan; grounding (section 1), tests (section 4, [M3a]), assumptions (section 6) and verification (section 7) are there.

M3a, TASK-145.10.4.1 (dark, bottom layer, branch stack-m/task-145.10.4.1-schedule-handlers):
1. contracts/plugins/enablement.py: `@dataclass(frozen=True) class EnabledPlugins` (names: frozenset[str]; is_enabled(name) -> bool), exported from contracts/plugins/__init__.py; the host registers it once plugins are loaded (server/lifespan.py beside HostInfo :264), from the loaded entry-point names, so a disabled and a not-installed plugin read the same. Nothing reads it yet.
2. postmortem/entrypoints/slack.py: register(registrar, scopes) with the command `schedule` under sre.incident (`retro` accepted), the three dispatch_action block actions (preview, views.update), the view submission (working view, schedule, outcome or error view, NC1), the nudge button as block action and attachment alias {archive_channel: (schedule_retro,)} opening the view in the instance languages. No plugin.py and no entry point, so nothing registers it (package shape allows a module without a hookimpl; M2b precedent, D14).
3. slack_views.py: dispatch_action on the two pickers and the start-offset input.
4. response: stale_notice takes `schedule: bool = True` (callers unchanged); build_show_view and slack_show.py show the meeting link from incident.postmortem_meeting.url (new AC #9). Unreachable in production until M3b: nothing writes a meeting reference yet.
5. decisions/plugins.md: the EnabledPlugins paragraph and a Changes line (OQ1).
Size: about 325 added production lines in about 9 files; under the gate.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 implemented (TDD) on stack-m/task-145.10.4-cutover at main 9e3d6968 (the branch becomes stack-m/task-145.10.4.1-schedule-handlers through tmp/task-145.10.4.1/commit.zsh).
What landed:
- contracts/plugins/enablement.py EnabledPlugins (frozen; is_enabled). server/plugins/manager.py load_plugins returns it from the loaded entry-point names; server/lifespan.py registers it in the service registry right after plugin loading. Nothing reads it yet (AC #1).
- postmortem/entrypoints/slack.py register(registrar, scopes): command schedule under sre.incident (empty text or retro, case-insensitive; anything else answers command.usage), block actions for the three view inputs (handle_preview: preview, then views.update with the overview, the person's picks and days kept, the view hash passed; a failed preview keeps the view with schedule.warning.preview_failed), the view submission (ack with response_action update and the working view, schedule, then the outcome or error view; an exception also ends on error.failed, logged postmortem_schedule_crashed), the nudge button as block action incident.postmortem.schedule and attachment action incident.postmortem.schedule_attachment with legacy_callback_values {archive_channel: (schedule_retro,)}, both opening the view in the instance languages. postmortem/entrypoints/scope.py: its own incident scope (store, conversation, Google tenant) and language helpers, as scribe has. Nothing calls register() (AC #2).
- slack_views.py: dispatch_action on the two pickers and the start-offset input; build_schedule_view takes start_after_days and preview_failed (AC #3). New catalogue keys EN/FR: schedule.warning.preview_failed, command.description, command.examples.default, command.usage, command.open_failed; the command passes no English description (the locale guard keeps wording in the catalogue).
- response: stale_notice(schedule=True) leaves the schedule button out when false (AC #4); show's links gain show.postmortem ':calendar: Retro meeting' / ':calendar: Réunion de rétro' from incident.postmortem_meeting.url, only when the record holds one (AC #5).
- decisions/plugins.md: the EnabledPlugins paragraph (read only to show or hide another plugin's control; never to call it; cites Django apps.is_installed and pluggy has_plugin and what they do not say) and a Changes line (AC #6).
Size: ~514 production lines added (442 in three new files, mostly slack.py with its docstrings; +72/-25 in modified files), 15 production files: over the plan's ~325 estimate and the gate's ~400; dark (nothing registers the handlers), so the rule-1 exception of the 2026-11-16 ruling applies; stated in the PR body.
Evidence (from app/): uv run ruff check . -> All checks passed!; make check-import-contracts -> Contracts: 16 kept, 0 broken; check-settings-key-ownership -> OK; check-package-shape -> OK (2 baselined); check-test-seams -> OK (41 strict, 4 legacy baselined); check-task-references -> OK (89 baselined); check-fake-coverage -> OK (4 baselined); mypy -> Found 30 errors in 9 files, none in a touched file (2 in google_calendar.py are the legacy insert_event M3b deletes); pytest tests --ignore=tests/smoke -> 9317 passed (AC #7). mypy was run a second time only to group the errors by file.
No user-visible change; contributor change notice (EnabledPlugins). Next: M3b (TASK-145.10.4.2) on gh stack add stack-m/task-145.10.4.2-cutover.

2026-12-07, Copilot thread on #1936 (slack.py:236): the submission read its settings, picks and slot policy after the working-view ack and outside the error boundary, so a failure there left the working view up with nothing logged. Fixed in a commit on this layer (made from the M3b session): the three reads moved inside the try; test test_a_failure_before_the_search_starts_replaces_the_working_view_with_a_failure (red, then green). Targeted postmortem tests 178 passed; full gates rerun with M3b.

Full gates with M3b on top: mypy 28 errors in 8 files (none touched); pytest 9264 passed, exit=0.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
EnabledPlugins host value registered at startup; incident.postmortem schedule handlers (command, nudge press with the legacy alias, dispatch_action previews, submission) built but unregistered; stale_notice can drop the schedule button; show links the postmortem meeting. Dark; M3b (TASK-145.10.4.2) wires it.
<!-- SECTION:FINAL_SUMMARY:END -->
