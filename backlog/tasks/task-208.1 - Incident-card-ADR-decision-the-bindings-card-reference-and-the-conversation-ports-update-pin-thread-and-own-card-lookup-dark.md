---
id: TASK-208.1
title: >-
  Incident card: ADR decision, the binding's card reference and the conversation
  port's update, pin, thread and own-card lookup (dark)
status: Done
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T00:50:00Z'
labels:
  - incident
  - features
  - slack
dependencies: []
parent_task_id: TASK-208
priority: medium
ordinal: 616000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 1 of TASK-208 (plan v3 on TASK-208, D1-D4, D7). Dark: no caller. decisions/incident-management.md turns 'The incident's primary message and central modal (direction)' into a decision (D2, with D7's decided gap: no reconcile yet); languages.md capped-label fix (D3). IncidentBinding.card (a MessageReference in the bound conversation; no rendered or layout version, since record_version is a shape marker and every refresh rebuilds the whole card), stored as a 'card' map on the binding item and read tolerantly; IncidentStore.list_bindings(incident_id) and set_binding_card (compare-and-set on the stored message id, refused on an archived binding; a lost guard where the binding already holds the same card is success); fake parity. IncidentConversation: post with thread and a MessageTag (Slack message metadata), update, pin and the generic find_own_message(conversation, tag, max_messages), which finds the bot's own message carrying the tag and fails INVALID_RESPONSE when auth.test names no bot; on the Slack adapter and the fake; is_inactive classified as not writable. Stages TASK-208, this task and TASK-209's task file (plan v2 and deferral note). One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 decisions/incident-management.md records the card decision (one card per active bound conversation, reference on the binding, rebuilt from the record, notices in its thread, pinned, archived binding final, recovery by the bot's own card before reposting, no reconcile yet by decision) with a dated Changes line; languages.md carries the capped-label rule (joined by ' / ' when it fits the cap) with a dated Changes line
- [x] #2 IncidentBinding has an optional card; an item without a card or with an ill-formed card map reads as no card (logged); a test round-trips the card map
- [x] #3 set_binding_card writes only when the stored message id equals the expected one (absent when none) and the binding is not archived; a lost guard is a conflict the caller re-reads; the fake behaves the same under the shared parity tests
- [x] #4 list_bindings returns every binding of an incident from its partition
- [x] #5 IncidentConversation posts in a thread and with metadata, updates, pins (already_pinned is success; missing scope, too_many_pins, not_pinnable and unsupported are reported, never raised) and finds the bot's own card by metadata, on the Slack adapter and the fake
- [x] #6 is_inactive is classified as not writable; message_not_found stays NOT_FOUND
- [x] #7 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
What changed (dark, no caller):
- decisions/incident-management.md: 'The incident card and the central modal' replaces the direction (one card per active bound conversation, reference on the binding by compare-and-set, rebuilt from the record, notices in its thread, pinned, recovery by the bot's own tagged card, bookmarks and canvas kept, no reconcile yet); Changes line 2026-12-16.
- decisions/languages.md: the cap is judged against the joined label (' / '); Changes line 2026-12-16.
- core/domain.py: MessageTag(kind, incident_id); IncidentBinding.card (MessageReference in the binding's own conversation, validated); card_belongs_to, require_message_in.
- core/adapters/binding_items.py: the 'card' map (card_item), read tolerantly (incident_binding_card_unreadable, read as no card).
- core/store.py: IncidentStore.list_bindings and set_binding_card (guard: card.message_id equals expected or absent, archived_at absent; a retried own write is a success; else INCIDENT_RECORD_CONFLICT; a missing binding NOT_FOUND/NOT_AN_INCIDENT); validate_binding_card, no_such_binding shared with the fake.
- core/api.py IncidentConversation: post(thread=, tag=), update, pin, find_own_message(conversation, tag, max_messages); core/adapters/slack.py (thread_ts, metadata, chat.update, pins.add with already_pinned done and too_many_pins/not_pinnable/cant_update_message/edit_window_closed reported with their code, history with include_all_metadata matched on auth.test's bot_id); core/adapters/in_memory.py fake parity (StoredMessage, message(), pinned_in()).
- integrations/slack/settings.py: is_inactive in not_writable_errors.
- app/features/incident/README.md: the new port and store methods.
- Tests: four new files (binding card convert; set_binding_card and list_bindings on real and fake; conversation message parity on Slack and fake; Slack request shapes); conftest StubSlack keeps messages and answers chat.update, pins.add, conversations.history, auth.test; api surface and visibility read/write guards extended (list_bindings a read: TASK-208.2's caller adds its _ALLOWED entry).

Gates (from app/, under flock /tmp/sre-bot-heavy-gates.lock):
- uv run ruff check .: All checks passed.
- lint-imports: Contracts 20 kept, 0 broken; check_settings_key_ownership OK; check_package_shape OK (2 baselined); check_test_seams OK (35 strict-zone, 3 legacy baselined); check_fake_coverage OK (3 baselined).
- mypy . --exclude .venv: Found 28 errors in 8 files (checked 593 source files): the existing baseline, all in modules/, none in touched files.
- pytest tests --ignore=tests/smoke: 11042 passed, 8 skipped, 22 subtests passed in 397.76s.

Size: about 530 added production lines with docstrings over 8 files: above the ~400 guide as a dark slice with no consumer (doc-11 dark-slice exception). Deviations: see the 2026-12-16 comment (no rendered_version; generic find_own_message). Nothing for the human to verify after merge (dark). Stays In Progress while its PR is open.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T00:06:00Z

---

2026-12-16, during implementation (two deviations from plan v3, recorded rather than ACs edited): (1) the card is a plain MessageReference on the binding, without rendered_version or layout version: record_version is the item's shape marker (always RECORD_VERSION), not a revision counter, so it cannot mark which state a card shows; the marks only served the reconcile the human dropped. TASK-208.3's convergence loop compares the re-read record with the one it rendered, in memory. (2) The lookup is the generic IncidentConversation.find_own_message(conversation, tag, max_messages) with a platform-neutral MessageTag(kind, incident_id), not find_own_card: the port names no feature concept, Slack renders the tag as message metadata, and the caller passes the bound (as conversation_name_attempts is passed). The not-found binding answer reuses NOT_FOUND with NOT_AN_INCIDENT, so no error code is added to the contracts.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Dark slice 1 of TASK-208, PR #2021. decisions/incident-management.md records the incident card decision (one card per active bound conversation, reference on the binding, rebuilt from the record, notices in its thread, pinned, recovery by the bot's own card before reposting, no reconcile by decision); languages.md carries the capped-label rule. IncidentBinding.card is read tolerantly; IncidentStore gains list_bindings and set_binding_card (compare-and-set on the stored message id, refused on an archived binding); IncidentConversation gains post with thread and MessageTag, update, pin and find_own_message (INVALID_RESPONSE when auth.test names no bot), on the Slack adapter and the fake; is_inactive is not writable. No caller yet. Gates: ruff clean, 20 import contracts kept, make checks OK, mypy baseline 28 in 8 files (modules/), pytest 11042 passed.
<!-- SECTION:FINAL_SUMMARY:END -->
