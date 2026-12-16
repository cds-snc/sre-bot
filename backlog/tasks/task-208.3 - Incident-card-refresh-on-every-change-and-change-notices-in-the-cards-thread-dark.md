---
id: TASK-208.3
title: >-
  Incident card: refresh on every change and change notices in the card's thread
  (dark)
status: Done
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T19:06:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.2
  - TASK-224
parent_task_id: TASK-208
priority: medium
ordinal: 618000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 3 of TASK-208 (plan v3, D5, D9). Status, severity and fields, roles and archive/close call CardProjector.refresh and post their notice as a reply in the primary binding's card thread; with no card they stay top-level as today. A gone card (message_not_found) is reposted and its reference replaced; a conversation that is not writable is skipped and logged. The closed rendering is written before the archive. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Each status, severity, role and close change rebuilds the whole card from the current record by chat.update and posts its notice in the card's thread
- [x] #2 Two concurrent changes converge on the newest record (test)
- [x] #3 A card deleted by a person is reposted and its reference replaced; an archived or frozen conversation is skipped and logged; a binding archived mid-render is not updated
- [x] #4 The close path renders the card closed before archiving the conversation
- [x] #5 Without a card, notices stay top-level as today
- [x] #6 ruff, the make checks and the targeted tests pass, the full pytest in CI; mypy adds no error to the baseline (28 errors in 8 files, all in infrastructure/i18n and legacy modules/, which CI does not type-check); output in the notes
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Decisions 1-12 assessed at program scope and approved 2026-12-16 (human); recorded in doc-11's open decisions (Lane B, row 18.L14 TASK-208.3) and incident-management.md (Refresh, A deleted card, Rollout; Changes 2026-12-16). Decision 1 became TASK-224 (#2026, strong record reads), which this task depends on.
AC #1: service/card.py CardProjector.refresh renders every active chat binding's card from the record (chat.update via IncidentConversation.update) and returns the primary card; status.py card_stage then channel_stage/post_notice reply under it; change_status (the close included), update_fields (severity and fields) and assign_roles (one reply per role) take cards: CardProjector | None. Entry points get the projector from entrypoints/scope.py incident_card_scope (providers.card_projector, built whatever card_enabled says: decision 5). Tests: test_incident_response_status_change.py, _fields_update.py, _roles_assign.py (with a card: refreshed, notice in the card's thread).
AC #2: refresh re-reads the record (strongly consistent after TASK-224) and renders again while IncidentCard.of(record) differs, at most [incident_response] card_refresh_attempts (default 3, ge 1); out of attempts logs incident_card_refresh_unsettled. Tests (test_incident_response_card_refresh.py): two changes settle on the newest record in either order; a change landing during the edit is rendered by the next attempt; out of attempts logged.
AC #3: NOT_FOUND on update reposts under claim incident:card:<id>:<binding key>:<deleted ts>, pins, stores by compare-and-set on the deleted id; an own-card lookup returning the deleted card is ignored; a repost that fails returns no card (notice on its own); CONVERSATION_NOT_WRITABLE logs incident_card_not_writable and leaves the card; bindings are listed again each attempt, so one archived between attempts is not edited again (the remaining window goes to TASK-165.11's new AC). Tests in test_incident_response_card_refresh.py. Fake: InMemoryIncidentConversation.delete_message and replies_to.
AC #4: archive_incident passes cards to change_status, so the card renders Closed before the archive; the archived notice replies under the card. Tests in test_incident_response_archive_service.py (the fake refuses edits after the archive, so a card showing Closed was edited before it).
AC #5: cards None or no card: notices stay top-level (existing tests unchanged, plus test_with_cards_but_no_card_the_notice_stays_top_level); the security reminder stays top-level (test_with_a_card_the_public_channel_reminder_stays_top_level).
AC #6 (2026-12-16, from app/, uv run --no-sync): ruff check . -> All checks passed!; ruff format --check . -> 1657 files already formatted; lint-imports -> Contracts: 20 kept, 0 broken; check_settings_key_ownership OK; check_package_shape OK (2 baselined); check_test_seams OK (35 + 3 baselined); check_task_references OK (88 baselined); check_fake_coverage OK (3 baselined); pytest tests/unit/features/incident tests/unit/infrastructure/records tests/integration/legacy_surface -k 'incident or records' -> 4328 passed; mypy . (under flock) -> Found 28 errors in 8 files, all pre-existing and unrelated (infrastructure/i18n 15, modules/role 1, modules/webhooks 12), none in a file this task changes. The full pytest runs in CI on the PR.
TDD: the service, archive, fields and roles tests failed first; the projector's refresh tests (test_incident_response_card_refresh.py) were written right after CardProjector.refresh and passed on first run; each was checked to fail without the rule it names (old-id guard, re-read loop).
Guard tests updated: test_incident_core_visibility_read_paths.py classifies refresh's get and list_bindings as found first (the caller found the incident from the conversation); test_incident_response_settings_load.py adds card_refresh_attempts.
Size gate: 16 files (13 code: card, status, fields, roles, archive, scope, slack, slack_show, slack_roles, slack_archive, providers, settings, the in-memory fake; plus base.toml, README, incident-management.md), about 300 production lines, one subsystem (incident response). Exception recorded (human-approved decision 11): four entry points, the toml and the docs are one-line wiring or text.
Cascade applied: TASK-208.4 AC #5 (closed card: no Roles or Update buttons), TASK-208.5 AC #5 (dev check deletes a card), TASK-165.11 AC #5 (final card rendered again after archiving; Lane A line in doc-11 first).
Blast radius on merge (dark): production has no cards (card_enabled false), so every status, field and role change makes one more bindings read and posts exactly as before. No change notice and no user announcement (nothing users or developers see changes; the card's announcement ships with TASK-208.5).

AC #6 reworded (same finding as Copilot's on #2026): it names the verification done; the 28 mypy errors are the baseline on main (venv matches the lock, CI runs no mypy).

Copilot review on #2027 (2026-12-16): refresh returns CardRefresh(card, settled, error_code). A refused edit (not retried: the client already retried it), a failed re-read, running out of attempts and a deleted card not posted again (CARD_REPOST_FAILED) are unsettled, a failed card stage in the services, with the notice still under the card; the notice's card is the primary binding's as stored when the refresh ends (one more listing); a replacement claim another run holds or completed makes the next attempt re-list and render that card; a card the own-card lookup recovers is edited to the current record before it is kept. Not changed (pushed back, open for the human): serialising refreshes with the close and archive, since chat.update has no conditional form and reliability.md says a lease is not fencing for Slack. Targeted checks (human: only the checks for the changes): ruff and format on response/service and its tests pass; mypy on card.py and status.py: no issues; 7 test files (card refresh, ensure, declare card, status, fields, roles, archive): 110 passed.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T15:20:00Z

---

2026-12-16 (from TASK-208.2's implementation): CardProjector.refresh and [incident_response] card_refresh_attempts (default 3) land here with their first callers, not in 208.2: refresh renders every active chat binding that has a card (list_bindings), chat.update, re-reads the record and repeats while it changed, bounded by card_refresh_attempts; message_not_found reposts through ensure with the old message id as expected_message_id (ensure today stores with expected None). 208.2 delivered IncidentCard, CardRenderer, SlackCardRenderer, capped_label and CardProjector.ensure in service/card.py.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Card refresh on every status, field, role and close change (converges on a strong re-read, at most card_refresh_attempts; a deleted card reposted; unwritable left), notices in the card's thread, the close renders the card closed first; dark.
<!-- SECTION:FINAL_SUMMARY:END -->
