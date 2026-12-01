---
id: TASK-145.9.4
title: >-
  Core security guard, shared transcript rendering and the summarize command
  check
status: Done
assignee: []
created_date: '2026-11-09T19:06:00Z'
updated_date: '2026-12-01T16:56:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.9.3
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9
priority: medium
type: feature
ordinal: 519000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L L10d. One core security guard used by comms and summarize (comms behaviour and log events unchanged), one core transcript renderer (each prompt's text unchanged), summarize resolves through find_incident_for_conversation and reads the primary binding's conversation; inline baseline lines 10-12 removed.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Security refusal, rendering and command-check tests pass (checks parent ACs #4, #9, #10, #12)
- [x] #2 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN (TASK-145.9.4, row 18.L10d), written 2026-12-01 against Stack L2's top (#1920 at e4c858fa, main 74c042a7). AWAITING APPROVAL. Paths are under app/ unless said otherwise; core, comms, scribe and response are under features/incident/.

## 1. State found
- Guard: comms/service/draft.py `_security_gate` (one caller, generate_status_update_draft). It logs incident_status_update_security_confirmation_required (info) or incident_status_update_security_flag_unreadable (warning: status, read_error_code) and returns SECURITY_CONFIRMATION_REQUIRED with one of two messages. A confirmed call reads no flag. 12 tests in test_incident_comms_status_update_security_gate.py enter through generate_status_update_draft, never the private function.
- The flag: IncidentStore.read_security_flag rereads the record; a failure is never false. Both stores have it.
- Rendering, three copies: comms/service/prompt.py build_transcript (no times), response/service/summary.py _transcript_line and _format_time (TODO(TASK-145.9.4)), scribe/service.py _transcript_line and _format_time (UTC fallback for an unknown zone). Scribe reads IncidentDraftSettings.TIMEZONE (INCIDENT_DRAFT__TIMEZONE, default America/Toronto, the same default as [incident_core] time_zone); the name appears in no terraform, .github or .devcontainer file; app/.env.example was not read (denied).
- Summarize: response/entrypoints/slack_summary.py builds the channel's reference, calls the service with no record lookup, discards the store incident_scope yields, and replies in payload.user_locale. No channel id answers the generic error. Window and --limit/--since parsing stay.
- Command check precedents: response/service/{status,roles,archive,fields}.py call find_incident_for_conversation; entry points map NOT_AN_INCIDENT, AMBIGUOUS_INCIDENT_CONVERSATION, INCIDENT_RECORD_UNREADABLE and the rest, one line per reply language.
- The record's conversation is the primary binding's copy (incident-management.md, Bindings). comms and draft already read incident.conversation. Only declare attaches a binding and it is primary; BindingKind has one value, so an incident has one conversation today.
- Pins: test_incident_summarize_returns_the_summary_ephemerally and ..._with_empty_history_says_there_is_nothing_yet (test_slack_command_registration_surface.py). build_harness seeds CHANNEL_ID as a legacy incident, so both pass with assertions unchanged.
- Parent plan's "inline baseline lines 10-12" is out of date: one inline line of test_incident_updates_command_surface.py is left (modules.sre.platforms.slack._web_client). It belongs to the legacy sre handler, not to summarize, and legacy_sre_web_client_seam (TASK-145.13) already covers the same target, so the test can use that fixture and the line goes.

## 2. Size gate: trips rule 3. Two layers.
A mechanical move in core, comms and scribe mixed with a change to what responders see. Split, both in Stack L2:
- 18.L10d.1 = TASK-145.9.4.1 "Core security guard and shared transcript rendering": no behaviour change. About 110 changed production lines (about 55 moved, 55 new), 8 code files. Dark for users, so it may merge at any time after #1920.
- 18.L10d.2 = TASK-145.9.4.2 "Summarize: command check, security confirmation, reply languages": the behaviour change. About 260 production lines, 6 code files (summary.py, slack_summary.py, slack_summary_views.py, the two catalogues, README). Production cutover: its own quiet day, one git revert.
TASK-145.9.4 becomes the coordinator; its AC #1 and #2 become "both subtasks done". Submitting 18.L10d.1 lets #1920 merge; submitting 18.L10d.2 lets 18.L10d.1 merge. Subtasks are created after approval.

## 3. 18.L10d.1 steps
1. core/domain.py (pure, the zone an argument; TASK-188 precedent): `render_transcript(messages, *, time_zone: str | None = None)`, one `author: text` line per message, with `[YYYY-MM-DD HH:MM ZZZ] ` in front when a zone is given and the message has a time; and `format_incident_time(moment, time_zone)`. Exported by core/api.py.
2. core/api.py, beside find_incident_for_conversation: `check_security_confirmation(incidents, incident_id, *, confirmed) -> SecurityCheck`. SecurityCheck is a frozen dataclass: `allowed` and `failed_read` (the flag's failed result). It reads no flag when confirmed, allows only a successful False, and neither logs nor words anything, so each caller keeps its own events and message.
3. comms/service/draft.py: _security_gate becomes a thin caller of it; events, levels, fields, messages and code unchanged. comms/service/prompt.py: build_transcript deleted, draft.py calls render_transcript(messages).
4. response/service/summary.py: the two helpers and the TODO go; it passes policy.time_zone. scribe/service.py: its two helpers go; it passes get_incident_core_settings().time_zone. scribe/settings.py: TIMEZONE deleted (approved 2026-11-30: the core zone also replaces draft's copy). Default unchanged, so the prompt is byte-identical; the UTC fallback goes because the zone is checked at boot.
5. test_incident_updates_command_surface.py uses legacy_sre_web_client_seam; the inline baseline line is removed (legacy 5 -> 4).
6. Docs: scribe README's TIMEZONE lines; incident-management.md and configuration.md each one Changes line; umbrella README where it names the shared helpers.
Named change: none for users. INCIDENT_DRAFT__TIMEZONE stops being read (change notice: none unless make env-checks shows it set).

## 4. 18.L10d.2 steps
1. response/service/summary.py: summarize_incident_conversation takes the IncidentStore and `security_confirmed`. Order: is_available, find_incident_for_conversation, check_security_confirmation, read, write. The read and the window use incident.conversation; an incident without one is EMPTY_HISTORY and reads nothing (as comms). A refusal is SECURITY_CONFIRMATION_REQUIRED, logged incident_summary_security_confirmation_required (info) or incident_summary_security_flag_unreadable (warning, same fields as comms). A refused check is returned as its classified result. The guard runs before the read: nothing of a security incident is fetched until confirmed.
2. response/entrypoints/slack_summary.py: replies through LanguagePolicy.reply_languages; no channel id answers not-an-incident, as status, roles and close do. On the refusal it answers the confirmation (OQ1).
3. The press (OQ1 a): register_block_action("incident.response.summarize_confirm"). Ack; channel and user from the body, never from the button's value; since, limit and locale from the value, validated again (anything unreadable is the default). respond(replace_original=True) with "Summarizing…", so a second press finds no button, then the result replaces it. The command check runs again. Log incident_summary_security_confirmed (incident_id, user_id) so there is a record of who sent it. At most 2 of Slack's 5 response_url posts in 30 minutes.
4. slack_summary_views.py and both catalogues: not_an_incident, ambiguous, unreadable, lookup_failed, confirm.security, confirm.unreadable, confirm.button, working. Several reply languages: one line each; the AI text once (languages.md).
5. Docs: response README Summarize; incident-management.md: the Test line at 125 already states the rule, one Changes line; INVENTORY.md only if a button row is needed (new id, not legacy: expected none).
Named changes (migration.md step 4), all kind (b), an accepted ADR replaces the behaviour: B1 not an incident channel is refused; B2 a security incident or an unreadable flag waits for confirmation; B3 reply languages; B4 no channel id answers not-an-incident. Legacy incidents stored before 2026-10-07 without the flag read as not security (TASK-140.10) and need no confirmation.

## 5. Tests
18.L10d.1
- core/test_incident_core_security_check.py: False allows; True refuses; transient, NOT_FOUND and unreadable reads refuse with failed_read; confirmed allows and reads nothing; a legacy item without the flag is allowed; over the real and in-memory stores.
- core/test_incident_core_transcript_render.py: with and without a zone, a message without a time, summer and winter abbreviations, a day boundary, order kept, empty. The moved cases of scribe's _format_time tests and comms' build_transcript test.
- Unchanged and green: all 12 comms gate tests (plus one new asserting both log events and their fields), draft, summary and scribe prompt tests. test_incident_core_api_surface.py lists the new names. Scribe's zone test reads the core slice.
18.L10d.2
- test_incident_response_summary_service.py: refused security incident makes no read and no write; unreadable flag the same; confirmed reads no flag and writes once; non-security needs no confirmation; unavailable wins before any lookup; not an incident, ambiguous, unreadable and store failure returned unread; reads the record's conversation, not the one passed; no conversation is empty; logs hold no message text.
- test_incident_response_summary_entrypoint.py: each reply in EN and FR and with two reply languages; the button carries since, limit and locale and nothing else.
- test_incident_response_summary_confirm.py: ack first; working then result; tampered, missing or oversized value falls to defaults; channel of the value ignored; a channel that stopped being an incident; AI unavailable between the two; model failure; locale respected.
- Plugin and catalogue tests: the action id, and parity of the new keys. The two pins pass unedited. New pin: a non-incident channel gets the refusal and no Slack history call.

## 6. Traceability
AC #1: 3.1-3.5, 4.1-4.3. Parent #4: the seam line (3.5). Parent #9: 3.2, 3.3, 4.1, 4.3. Parent #10: 3.1, 3.3, 3.4. Parent #12: 4.1, 4.2. AC #2: gates per layer. Proposed ACs: 145.9.4.1 #1 one guard and one renderer in core/api.py, no copy left in comms, scribe or response; #2 comms gate tests unchanged and both its log events asserted; #3 gates. 145.9.4.2 #1 parent #9's summarize half; #2 parent #12; #3 replies follow reply_languages; #4 the confirmation is logged with the incident and the user, never with message text; #5 gates.

## 7. Domain-model evolution
No entity, stored item or domain field changes; SecurityCheck is a return value. Scenario checked: an incident with several conversations (TASK-165.5, TASK-165.11, doc-15). Run from a secondary channel, summarize would show the primary conversation to people who may not be members of it. Not reachable today (one conversation). AC #12 rules primary; proposed: a note on TASK-165.5 that the first secondary binding decides who may read the primary one before it ships.

## 8. Blast radius and rollback
18.L10d.1: a wrong guard affects comms drafting only; the unchanged gate tests cover it. Boot: none. 18.L10d.2: summarize only. One git revert each. No stored data, terraform, IAM, SSM or env-name addition, so deploy checks pre and post are not required. A reverted 18.L10d.2 leaves confirmation buttons posted in the last minutes unanswered (ephemeral, gone on reload).
User announcement and screenshots ship with 18.L10d.2. #1888 edits core/api.py and core/domain.py too and already conflicts; it rebases after.

## 9. Assumptions to verify
A1 no plugin-inventory test pins the block-action ids of incident.response. A2 the SlackBlockKitFormatter passes CommandResponse.blocks with an actions block through unchanged. A3 the layout check accepts the additions to core/api.py and core/domain.py (no new file). A4 no Codespaces secret INCIDENT_DRAFT__TIMEZONE (make env-checks, human, optional). A5 Bolt gives respond for a press on an ephemeral reply to a slash command.

## 10. Not in these layers
draft's own security check and the INCIDENT_DRAFT__ settings (TASK-145.11, AC #8); the comms zone constant (no owner yet); who may read a primary conversation from a secondary channel.

## 11. Open questions
OQ1 How a responder confirms. (a) RECOMMENDED: a "Summarize anyway" button on the private refusal. (b) A --confirm argument. (c) A modal with a checkbox, as comms has inside its form.
  (a) one click, in the responder's language, nothing to learn during an incident; costs about 90 lines and one block action. (b) about 25 lines; the responder retypes the command with an English flag, and the flag can be typed by habit on every incident, which empties the confirmation. (c) the same safety as (a) with one more screen and about 60 more lines; summarize has no form to put the box in.
  ADR: incident-management.md requires the confirmation and leaves its form open. Practice (re-read 2026-12-01, corrects the first version): Rootly keeps AI off in private incidents by default (opt-in); Datadog's chat does not summarize private incidents; incident.io has an organisation control whose default is all incidents, so AI is on there by default. None states a per-use confirmation, so it is this bot's own accepted rule and stays. Prior decisions: TASK-140.10.2 (human, 2026-10-07) was a Confirm button shown after the refusal; TASK-144.3/144.5 made it a checkbox shown after the refusal because the form was already open. Neither used an upfront flag. Slack allows 5 response_url posts in 30 minutes and replaces an ephemeral message only through it.
OQ2 SETTLED 2026-12-01 (human): two layers. As asked: two layers (RECOMMENDED) or one PR of two commits under a rule 3 exception, as 18.L10c. Two layers: the shared code merges with no user impact and a revert of the responder-facing change leaves comms alone; costs one more review. One PR: one review, but reverting summarize also reverts the guard comms runs on.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30 (human, TASK-145.9.3 approval): the core renderer reads [incident_core] time_zone and also replaces scribe draft's copy (_transcript_line, _format_time); summarize replies use LanguagePolicy.reply_languages instead of user_locale. summarize lives in response/service/summary.py and entrypoints/slack_summary.py, whose transcript helpers carry TODO(TASK-145.9.4).

2026-12-01: planned in full, awaiting approval. Size gate rule 3: split proposed into TASK-145.9.4.1 (core guard and renderer, no behaviour change) and TASK-145.9.4.2 (summarize behaviour); subtasks and ACs not created yet. OQ1 confirmation form, OQ2 two layers or one PR.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-01T15:14:00Z

---

2026-12-01 (human): OQ2 approved, two layers (18.L10d.1 and 18.L10d.2). OQ1 was sent back for a program-scope assessment; its result and the proposed ADR and scope changes wait for a ruling. Subtasks are created with that ruling, not before.

---

created: 2026-12-01T15:21:00Z

---

2026-12-01 (human): approved. OQ1 (a), the button on the private refusal, with the incident-management.md consent text and TASK-145.11 AC #4; the core guard logs one incident_security_confirmed event in 18.L10d.2 (comms included), TASK-191 gains it; the visibility note goes on TASK-165.2, none on TASK-165.5; TASK-145.9.4.3 is created (organisation switch, default confirm). Superseded in the plan: section 4 step 3's summarize-only log event, section 7's TASK-165.5 note, section 3 step 2's 'logs nothing' from 18.L10d.2 on.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
One core security guard and one transcript renderer, summarize's command check and confirmation, and the organisation switch, as 18.L10d.1 to 18.L10d.3.
<!-- SECTION:FINAL_SUMMARY:END -->
