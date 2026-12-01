---
id: TASK-145.9.4.3
title: Organisation switch for AI on security incidents
status: Done
assignee: []
created_date: '2026-12-01T15:17:00Z'
updated_date: '2026-12-01T16:56:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.9.4.2
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.4
priority: medium
type: feature
ordinal: 564000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-12-01 (human, TASK-145.9.4 program-scope assessment Q4). [incident_core] security_incident_ai = confirm | off, default confirm (the current rule). With off the core guard refuses and no subdomain offers a confirmation. Small PR after 18.L10d.2 and before TASK-145.11, so draft gets it too. If the security officer answers that the configured model is not approved for security incidents, build it straight after 18.L10d.2 and set it to off in production. Plan in full at pickup.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 [incident_core] security_incident_ai accepts confirm and off, defaults to confirm, and any other value fails boot naming the key
- [x] #2 With off, a security incident or an unreadable flag is refused with no model call and no confirmation offered, in comms and summarize
- [x] #3 decisions/incident-management.md records the organisation-level rule with its sources
- [x] #4 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [x] #5 With off, /sre incident draft is refused for a security incident or an unreadable flag before anything is read or sent; with confirm it is unchanged
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN (TASK-145.9.4.3, row 18.L10d.3), written 2026-12-01 against #1923 (0a13e4d3, same tree as local 52085942; main 8d15ec2b). AWAITING APPROVAL. Paths are under app/ unless said otherwise; common, core, comms, response and scribe are under features/incident/.

## 1. State found
- Guard: core/api.py check_security_confirmation(incidents, incident_id, *, confirmed, user_id, action). Confirmed logs incident_security_confirmed and reads no flag; otherwise only a flag read as false allows. Two callers: response/service/summary.py _security_refusal and comms/service/draft.py _security_gate. Both answer SECURITY_CONFIRMATION_REQUIRED.
- Who turns that code into a confirmation: response/entrypoints/slack_summary.py _summarize (the button; SummaryStop.SECURITY_FLAG picks the wording) and comms/entrypoints/slack_views.py build_filled_form_view (the checkbox, security_confirm=failure_code == the code; notice from _GENERATE_FAILURE_KEYS). No other reader of the code.
- The press: handle_summarize_confirm reruns the service with security_confirmed=True, so today it passes the guard without a flag read. The checked box does the same for comms.
- Third AI path: scribe/service.py draft_incident_document_from_conversation (/sre incident draft) sends the incident's transcript to the model and never calls the guard (TASK-145.11 AC #8 adds it). No other code in features/ calls the AI writer; modules/ has no model call.
- Settings: IncidentCoreSettings in common/settings.py; response/settings.py UpgradeMode is the precedent for a StrEnum beside its slice. test_base_declares_the_tables_and_empty_document_ids pins the whole [incident_core] table; test_no_environment_file_holds_a_table_or_a_document_id lists the keys an environment file may set. A slice value that fails to parse raises ConfigurationError naming the key, at boot (config is read once: the switch takes effect at a deploy).
- The comms service reads its own slice inside the service, and scribe reads get_incident_core_settings() inside its service; summarize takes a SummaryPolicy built in response/providers.py.

## 2. Decisions taken in the plan
D1 Telling the refusals apart: a second code, SECURITY_INCIDENT_AI_OFF (contracts/operations/codes.py), final where SECURITY_CONFIRMATION_REQUIRED is answerable. Every surface shows its confirmation only for the second code, so a surface that does not know the new code falls to its generic failure and never offers one. operation-result.md: fidelity lives in error_code and data is present only on success, so no SummaryStop value is added or read for it; one code covers a security incident and an unreadable flag, told apart in the logs. Status PERMANENT_ERROR: the refusal does not depend on who asks; its HTTP code is TASK-165.2's.
D2 The guard takes the rule as a required keyword, security_incident_ai: SecurityIncidentAI, no default (a new caller cannot forget it; TASK-188 rule: a domain rule takes its setting as an argument). SecurityCheck gains switched_off: bool = False, true when the refusal comes from off.
D3 A press or a checked box from before the switch: under off the guard ignores `confirmed` and reads the flag. Security or unreadable is refused and the button or checkbox goes; false is allowed. No confirmation event under off, because nobody's consent decided anything.
D4 An unreadable flag under off is refused (AC #2), as fail closed is the point of the switch. Cost: while the flag cannot be read, AI is refused for every incident. A successful read carrying no value is refused too, as today.
D5 comms keeps its AI section after a refusal under off, without the checkbox: a carry-forward needs no model, the flag may be corrected, an unreadable one may be read next time. Typed values are kept as after any refusal.
D7 Configuration file, not a runtime flag: configuration.md keeps organisation policy as typed settings and reserves OpenFeature for a switch without a deploy, added only when a feature needs one (none is built). Cost: turning it on or off takes a merged PR and a deploy. The 2026-12-01 ruling already named the [incident_core] key and the default.
D6 Not logged as consent; each caller logs its refusal with a new info event (incident_summary_security_ai_off, incident_status_update_security_ai_off), or its existing unreadable warning with the new error_code.

## 3. Size gate
About 190 added production lines, default confirm, so nothing changes in production until an environment says off. Files: 9 code files plus base.toml for D1-D6, and 4 catalogues. With OQ1 (a), scribe adds 3 code files, about 45 lines and 2 catalogues: 12 code files, over the ~10-file mark (rule 1). One PR with that exception is proposed (OQ2): no consumer until a config PR, one revert. Two subsystems (contracts, incident), no mechanical refactor mixed in, no domain entity changed.

## 4. Steps
1. common/settings.py: SecurityIncidentAI(StrEnum) CONFIRM="confirm", OFF="off", beside IncidentCoreSettings, with a docstring; field security_incident_ai default CONFIRM with a description; class docstring's key list. config/base.toml: security_incident_ai = "confirm" with a comment. ci.toml, local.toml and production.toml untouched. Update the two pinning tests in step with it (section 5).
2. contracts/operations/codes.py: SECURITY_INCIDENT_AI_OFF, alphabetical.
3. core/api.py: the guard and SecurityCheck per D2 and D3; docstrings say what off does. core/api.py already imports common.settings.
4. response/service/summary.py: SummaryPolicy.security_incident_ai; _security_refusal takes the policy value and returns SECURITY_INCIDENT_AI_OFF, with no data, when switched_off; Returns docstring. response/providers.py summary_policy passes the core setting. entrypoints/slack_summary.py: the code joins _LOGGED_BY_SERVICE and joins _NOTICES as result.security_off, so it is a notice with no button.
5. comms/service/draft.py: _security_gate passes get_incident_core_settings().security_incident_ai (read in the service, as its neighbour settings are) and maps switched_off. entrypoints/slack_views.py: the new code in _GENERATE_FAILURE_KEYS ("generate_security_off") and in generate_notice's docstring list. The checkbox condition is unchanged, so it cannot show for the new code.
6. Catalogues, EN and FR (parity gate). incident_summary result.security_off: "This incident is, or may be, a security incident, and AI isn't used for security incidents here, so it was not summarized." / « Cet incident est, ou pourrait être, un incident de sécurité, et l'IA n'est pas utilisée ici pour les incidents de sécurité; il n'a donc pas été résumé. » incident_status_update: generate_security_off "This incident is, or may be, a security incident, and AI isn't used for security incidents here. Write the update by hand; what you typed is kept." / « Cet incident est, ou pourrait être, un incident de sécurité, et l'IA n'est pas utilisée ici pour les incidents de sécurité. Rédigez la mise à jour à la main; ce que vous avez saisi est conservé. »
7. OQ1 (a) only. scribe/service.py: after the report is found and before on_started, only when the setting is OFF, check_security_confirmation(confirmed=False, action="draft"); refused returns SECURITY_INCIDENT_AI_OFF (info event incident_draft_security_ai_off; the unreadable warning's shape of the other two callers). TODO(TASK-145.11): the check becomes unconditional with the confirmation. It takes user_id, which scribe/entrypoints/slack.py passes; scribe/entrypoints/slack_views.py render_error gains the code (result.security_off, EN and FR). Under confirm, draft is unchanged.
8. decisions/incident-management.md: the Consent paragraph gains: an organisation can switch AI off for security incidents ([incident_core] security_incident_ai = "off"; "confirm" is the default): the guard then refuses a security incident or an unreadable flag whatever was confirmed, no surface offers a confirmation, the refusal is SECURITY_INCIDENT_AI_OFF, and a confirmation posted before the switch does not pass. The Test line names the off case. The tolerated list gains draft's missing confirmation under confirm, closing with TASK-145.11 AC #8 (today the paragraph says every subdomain and does not name the gap). A Changes line (2026-12-01, TASK-145.9.4.3) with the sources of section 8. configuration.md gets no line: the key is the incident ADR's.
9. READMEs: umbrella (core guard line 16, common line 17, the new-AI-use-case row 145 gains "and pass the setting"), response Summarize, comms security gate, scribe. backlog: a note on TASK-145.11 (drop the off-only condition, keep user_id; AC #8 covers confirm) and on TASK-165.2 (map both codes on the API: one asks for the request field, the other is final).

## 5. Tests (TDD; docstrings per testing-standards; names test_incident_<subdomain>_...)
- common/test_incident_common_settings_load.py: default confirm (field and base.toml); "off" from the environment and from a file; "", "Off ", "on", "true", a TOML boolean and an unknown word each fail naming security_incident_ai; base table pin gains the key; the environment-file allow list gains security_incident_ai (so a production PR can set it) while asserting ci.toml holds no [incident_core] table.
- core/test_incident_core_security_check.py: the existing cases run under CONFIRM unchanged in assertions; new under OFF, over the in-memory and the real store: false allows; true, the three failed reads and a None read refuse with switched_off and failed_read; confirmed changes none of these, reads the flag and logs no event; a legacy item without the flag is allowed.
- response/test_incident_response_summary_service.py: OFF with a security incident and with an unreadable flag: code, no data, no transcript read, no write, one log event without message text; confirmed the same; a non-security incident summarizes.
- response/test_incident_response_summary_entrypoint.py and _confirm.py: OFF: the wording in EN, FR and two reply languages with no actions block; a press made with the old button replaces it with the notice and no button; a press on a non-security incident summarizes.
- comms/test_incident_comms_status_update_security_gate.py: OFF refuses a security incident and an unreadable flag, confirmed or not, with no write and the typed draft kept; carry-forward still works; both log events. _form_view.py: the new code's notice with no checkbox and the AI section kept. The setting is set through INCIDENT_CORE__SECURITY_INCIDENT_AI and the cached provider cleared, so no new patched seam (make check-test-seams stays 41/4).
- scribe/test_incident_scribe_conversation_draft.py and _draft_slack.py (OQ1 a): OFF refuses before on_started, the transcript read and the model; CONFIRM reads no flag and behaves as before.
- integration/server: one boot test that a bad value aborts naming the key, in test_lifespan_vendor_slice_validation.py beside its [incident_core] case, through the environment variable rather than a second [incident_core] table. Catalogue parity tests pick up the new keys.

## 6. Traceability
AC #1: step 1, settings and boot tests. AC #2: steps 2-6, core, response and comms tests. AC #3: step 8. AC #4: gates. Proposed AC #5 (OQ1 a): "With off, /sre incident draft is refused for a security incident or an unreadable flag before anything is read or sent; with confirm it is unchanged": step 7.

## 7. Domain-model evolution
Not applicable: no entity, stored item or domain field; one setting, one result code, one field on a return value.

## 8. Sources (pages read 2026-12-01 for AC #3)
- incident.io: an organisation control "AI incident access", default "All incidents and alerts"; its Slack agent is stated to be unaffected and to never surface private incident information (https://docs.incident.io/admin/ai-governance). Values other than the default and a per-use confirmation: not stated.
- Rootly: "Opt-in only: Rootly AI in private incidents is disabled by default" (https://rootly.com/changelog/rootly-ai-for-private-incidents); its privacy page says private incident data is never sent to OpenAI for the classic features (https://docs.rootly.com/ai/data-privacy-for-ai), which the changelog's catchup in private incidents sits uneasily with; unresolved. Per-use confirmation: not stated.
- Government of Canada generative AI guide: "Seek the approval of the institutional chief security officer before using" generative AI for protected or other sensitive information (https://www.canada.ca/en/government/system/digital-government/digital-government-innovations/responsible-use-ai/guide-use-generative-ai.html; read to 39851 of 71830 characters). That approval is the institution's, not a responder's: the reason for an organisation setting beside per-request consent.
- Datadog's incident settings page has no AI setting (https://docs.datadoghq.com/incident_response/incident_management/incident_settings/information); not cited in the ADR. What differs here: vendors switch on private visibility, the bot on the security flag.

## 9. Blast radius and rollback
Default confirm: a wrong guard affects comms drafting and summarize; the unchanged CONFIRM assertions cover it. No terraform, IAM, SSM or secret, so deploy checks pre and post are not required. One revert restores today, provided no environment file says security_incident_ai: if production.toml holds it, revert that config PR first, because the key is then unknown and extra=forbid fails boot. Order: merge this code, deploy, then the one-line production.toml PR (only if the security officer answers not approved), user announcement with that PR.
Conflicts: #1888 edits core/api.py and features/incident/README.md and already conflicts; it rebases after. #1922 shares config/base.toml, in another table.

## 10. Assumptions to verify
A1 StrEnum parsing refuses TOML booleans and case variants (settings tests). A2 withdrawn (no catalogue key is named off). A3 scribe's existing tests pass with the added argument. A4 plugin boot builds [incident_core] whenever an incident plugin is enabled (the boot test).

## 11. Not in this layer
draft's confirmation under confirm (TASK-145.11 AC #8); the production.toml value (waits for the security officer); the audit record (TASK-191); visibility by role (TASK-165.2). Known limit: a legacy incident stored without the flag (before 2026-10-07) reads as not a security incident (TASK-140.10) and is not blocked by off; someone must set its flag in the update form.

## 12. Program-scope assessment (2026-12-01) and what is left to rule
Sources read: every ADR naming AI, consent, flags or enablement; doc-1, doc-2, doc-11, doc-15, doc-17 to doc-19; large-scale-incident-analysis.md; the AI tasks (140.10, 140.10.2, 140.11, 144.5, 145.9, 145.11, 165.2, 179, 191). Cited pages read: OWASP Authorization, NIST AI RMF core, Google Small CLs, Fowler Feature Toggles (first 39937 of 59079 characters), Microsoft Power Pages AI governance. RFC 9110 15.5.4 could not be read in full, so it is not cited.
OQ1 (off also refuses draft). ADR: the rule exists (incident-management.md Consent: every subdomain that sends content, through the guard; 2026-11-06), the gap is that draft does not call it and the tolerated list does not say so. Prior: TASK-140.10 AC #4 puts the check in the service so no other entry point bypasses it; but this task's own description (human, 2026-12-01) gives draft the switch through TASK-145.11, and AC #2 names comms and summarize, so extending it is a scope change. Upcoming: TASK-145.11 AC #8 only, after 145.10.3 to 145.10.6. Practice: OWASP "Validating permissions correctly on just the majority of requests is insufficient"; NIST MANAGE 2.4 asks for mechanisms "in place and applied" to disengage AI; Microsoft's tenant block "overrides any maker configurations" and names what it does not cover.
  (a) RECOMMENDED: step 7 and AC #5. (b) leave to 145.11 as first ruled. (c) no code: the production PR that says off also sets "incident.scribe" = false in [plugins.incident_response]; draft then disappears for every incident, security or not, until 145.11 or a switch back, and base.toml and the ADR say the two go together. (c) is also available today, before any of this merges. (d) give draft the whole guard now: rejected, 145.11 builds its button in postmortem and the work would be done twice.
OQ2 withdrawn as a question: Google counts files as size and asks for one self-contained change; the skill's gate says ~10 files; approved precedents are TASK-145.7.2 (~11 code files, 2026-11-10) and TASK-134, and the 2026-11-16 ruling joins slices with no consumer. Approving the plan approves the rule-1 exception (12 code files with OQ1 (a), 9 without).
OQ3 (new, in #1923, before its review): summarize's SummaryStop is data on an error result. operation-result.md says data is present only on SUCCESS and fidelity lives in error_code; it is the only such use found in app/features and app/capabilities. (a) RECOMMENDED: fix in 18.L10d.2's own layer: two registry codes (SECURITY_FLAG_UNREADABLE, offered the same button; INCIDENT_LOOKUP_FAILED for a lookup failure no reply is worded for, the store's code kept in the log), SummaryStop deleted, about 20 lines; comms unchanged. (b) leave it and amend operation-result.md to allow a typed detail on an error. (c) leave it and the ADR as they are.
Proposed task text, only once ruled: TASK-145.11 (drop the off-only condition), TASK-165.2 (both codes on the API), TASK-179 AC #1 (decisions/investigations.md states how an incident's security flag and security_incident_ai apply to a cloud investigation started from an incident: large-scale-incident-analysis.md rules unclassified information only, and the guard covers content sent to a model), TASK-140.11 AC #11 note (a periodic run is refused under either setting: it passes no confirmation).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-01: planned in full, awaiting approval. OQ1 (off also covers /sre incident draft: recommended yes, AC #5 proposed) and OQ2 (one PR under a size exception: recommended). Status stays To Do until approved.

2026-12-01: program-scope assessment done (plan section 12). OQ1 restated with the no-code option; OQ2 withdrawn (precedent); OQ3 new (SummaryStop conflicts with operation-result.md, fix proposed in #1923). Awaiting approval.

2026-12-01: implemented above 18.L10d.2 and its OQ3 commit. AC #1: settings tests (file, environment) and the boot test. AC #2: guard, summarize, press and comms tests under off, confirmed or not. AC #3: incident-management.md rule, test line, tolerated line and sources. AC #5: scribe tests under both rules. AC #4: ruff, mypy 32/10 (baseline, none in touched files), import contracts 16 kept, package shape, settings ownership, test seams 41/4, fake coverage, full pytest (on the combined tree of both commits, based on 09614524's tree). Deviation: one refusal wording for a security incident and an unreadable flag, told apart in the logs.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-01T16:40:00Z

---

2026-12-01 (human): approved as recommended after the program-scope assessment: OQ1 (a) off also refuses draft (AC #5), OQ3 (a) SummaryStop replaced by two codes in 18.L10d.2's own layer (#1923), the rule-1 size exception, and the proposed text on TASK-145.11, 165.2, 179 and 140.11.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
[incident_core] security_incident_ai = confirm (default) or off: under off the core guard refuses a security incident or an unreadable flag whatever was confirmed, no surface offers a confirmation, and draft is refused too. 9086 tests passed.
<!-- SECTION:FINAL_SUMMARY:END -->
