---
id: TASK-208.4
title: 'Incident card: Roles, Update and Details / Détails buttons (dark)'
status: Done
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T20:10:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.3
parent_task_id: TASK-208
priority: medium
ordinal: 619000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 4 of TASK-208 (plan v3, D8). Action handlers registered at startup with ids incident.response.card.*: Roles opens the roles modal, Update opens the existing update modal (status, severity), Details / Détails opens the show modal; each in the clicker's language and through the incident's existing checks. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Details / Détails opens the central incident modal (show) in the clicker's language
- [x] #2 Roles, Status and Severity open the existing roles modal and that field's update modal in the clicker's language, with the same checks as their commands
- [x] #3 Each action id is registered once at startup (a duplicate aborts boot)
- [x] #4 ruff, the make checks and the targeted tests pass, the full pytest in CI; mypy adds no error to the baseline (28 errors in 8 files, all in infrastructure/i18n and legacy modules/); output in the notes
- [x] #5 A closed incident's card shows no Roles, Status or Severity buttons (its link and Details buttons stay)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human, program-scope assessment of decisions 1-12, approved as recommended): 'Update' is two buttons, Status and Severity, each opening that field's existing update modal on its own (2026-12-10 Q4 'direct buttons'; incident-management.md:91 names them; practice, incident.io and openstatus, is one combined update modal: a possible follow-up, not this slice). The clicker's language comes from a new SlackReplySender.user_locale contract (users.info include_locale; Slack's block_actions payload names no locale; i18n.md:31), matched by the language policy, else the instance's first language; languages.md gains the sentence for a view opened from a block action (:22 and :24 disagreed). Buttons carry the incident id; a channel whose incident is not the card's is refused with the command's not_an_incident line. Who may click: the commands' own checks (incident-management.md:34). A field modal opened on its own refreshes no information modal. No button style (Slack: primary for one confirming action per set). ADR edits in this PR: incident-management.md (buttons, closed card, accepted refresh/close limit, TASK-208.3 (e)), transport-slack.md (link-button rule), languages.md (one sentence), i18n.md (Changes line). AC #2 and #4 reworded accordingly.

2026-12-16 implementation (TDD; tests written first and seen failing: missing action ids and slack_card_actions module, no SlackWebReply.user_locale, the information modal still refreshed). AC #1 test_incident_response_card_press.py::test_details_opens_the_information_modal_in_the_clickers_language (fr-CA clicker -> fr-FR modal, opened, not pushed) and ::test_a_failed_language_lookup_opens_the_modal_in_the_instances_first_language. AC #2 ::test_status_and_severity_open_that_fields_update_modal_on_its_own, ::test_roles_opens_the_roles_modal_in_the_clickers_language_named_for_the_channel, refusals in the clicker's language (::test_a_channel_with_no_incident_is_refused_privately_in_the_clickers_language, ::test_a_card_whose_incident_is_no_longer_the_channels_is_refused, ::test_a_modal_that_fails_to_open_is_told_privately), test_incident_response_show_entrypoint.py::test_a_field_modal_opened_on_its_own_writes_the_field_and_refreshes_no_information_modal, test_slack_provider_reply_user_locale.py (3). AC #3 ::test_registering_the_card_buttons_twice_aborts_boot (real provider through PluginSlackRegistrar) and ::test_each_control_button_is_registered_under_the_plugins_card_prefix. AC #5 test_incident_response_card_render.py::test_a_closed_card_keeps_its_links_and_details_only (plus order, value, no style, labels in both orders, severity offered unrated). AC #4 (from app/, uv run --no-sync, under flock /tmp/sre-bot-heavy-gates.lock): ruff check . -> All checks passed!; ruff format --check . -> 1664 files already formatted; lint-imports -> Contracts: 20 kept, 0 broken; check_settings_key_ownership OK; check_package_shape OK (2 baselined); check_test_seams OK (35 + 3 baselined); check_fake_coverage OK (3 baselined); check_task_references OK (88 baselined) after removing a task id from a docstring; mypy on the 11 changed source files -> Success: no issues found (repo baseline 28 errors in 8 files, infrastructure/i18n and modules/, untouched); targeted area tests/unit/features/incident, tests/unit/integrations/slack, tests/unit/server/plugins, tests/unit/contracts -> 4936 passed and 2 failed before the fix below, the 2 then passing (56 passed in their files); the full pytest runs in CI. Main was red since #2027 (TASK-208.3) merged with its tests job failing: test_error_code_registry (CARD_REFRESH_UNSETTLED not registered) and test_incident_core_visibility_read_paths (card.py::_ended::list_bindings unlisted); fixed here: ErrorCode.CARD_REFRESH_UNSETTLED and CARD_REPOST_FAILED registered, card.py uses them, the _ended read listed as found-first. Deviation: none from the approved decisions; the stale-card refusal uses the command's not_an_incident line. Production: dark (card_enabled false in production), about 230 production lines across 8 code files plus 4 ADR Changes lines, the README and both catalogues.

2026-12-16 (dev workspace check, human): Details and Severity failed for a French-language clicker with views.open invalid_arguments: the French show.title 'Information sur l'incident' is 26 characters, past Slack's 24-character modal title limit (the show and every field modal share it; /sre incident show in French was already affected on main). Fixed in #2030: show.title fr-FR 'Détails de l'incident' (21), a test that every show and field modal's title, submit and close fit 24 characters in en-US and fr-FR (test_incident_response_show_views.py), the pinned title in test_incident_response_show_entrypoint.py updated; the roles modal fits (23). Targeted tests: 90 passed.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T15:43:00Z

---

2026-12-16 (TASK-208.2 program-scope review, human-approved): this slice also writes the link-button rule into decisions/transport-slack.md (shared ADR: a doc-11 line for Lane A first): every button with a url carries an action id under the plugin's prefix and an ack-only listener, since Slack sends an interaction payload for URL buttons too and shows a warning when it is not acknowledged (Slack Block Kit reference, button element: 'you'll still receive an interaction payload and will need to send an acknowledgement response'). TASK-208.2 already registers incident.response.card.meet and .report that way (entrypoints/slack_card.py register_card); this slice's Roles, Update and Details buttons join the same incident.response.card.* prefix.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Incident card buttons (dark): Roles, Status, Severity and Details / Détails open the roles modal, that field's update modal on its own, or the information modal, in the clicker's language via the new SlackReplySender.user_locale contract (users.info include_locale, else the instance's first language); the incident is found from the channel with the commands' checks and a card whose incident is no longer the channel's is refused; a closed card keeps only its links and Details; ids incident.response.card.* registered once. ADRs: incident-management.md (buttons, closed card, accepted close-time limit), transport-slack.md (link-button rule), languages.md (views opened from block actions), i18n.md (first per-user locale contract). Also fixes main's two failing tests left by TASK-208.3 (card error codes registered, _ended read listed).
<!-- SECTION:FINAL_SUMMARY:END -->
