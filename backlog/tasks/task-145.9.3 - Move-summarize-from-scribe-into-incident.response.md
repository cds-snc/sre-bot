---
id: TASK-145.9.3
title: Move summarize from scribe into incident.response
status: Done
assignee:
  - '@me'
created_date: '2026-11-09T19:06:00Z'
updated_date: '2026-12-01T13:46:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.9.2
  - TASK-25.10.3
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9
priority: medium
type: task
ordinal: 518000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L L10c (size exception approved 2026-11-09: pure move). summary and its prompt move into response/service/summary.py and prompt.py; scribe loses its summary path, catalogue and test; behaviour unchanged; an optional text-generation use with no requirement in response.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 summarize lives in response/service/; scribe holds no summary path, catalogue or test; make check-package-shape passes with no new baseline entry (checks parent ACs #3, #11)
- [x] #2 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
- [x] #3 With AI writing unavailable, /sre incident summarize answers that it is unavailable, reads no transcript and calls no model, and incident.response declares no AI writing requirement
- [x] #4 The summary settings are [incident_response] summary_* keys and the zone is [incident_core] time_zone, with today's defaults; an unknown zone fails boot; IncidentSummarySettings is gone
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
PLAN (TASK-145.9.3, row 18.L10c), written 2026-11-30 against Stack L2's top (#1913), rebased onto main 90bf63d9. Revised 2026-11-30 after the program-scope assessment of OQ1-OQ3. APPROVED 2026-11-30 (human), with a size-gate rule 3 exception. Branch stack-l2/task-145.9.3-summarize-move, above #1913. Paths are under app/ unless said otherwise; scribe = features/incident/scribe, response = features/incident/response. Line numbers are at e8201fce.

## 1. State found
- Summary path in scribe: service.py from _CONTENT_INSTRUCTIONS (after _is_list_heading) to the end of the file: the two prompt constants, summarize_incident_conversation, summarize_transcript, _build_summary_payload, _resolve_summary_limit, _resolve_summary_window_start. Shared with draft: _transcript_line, _format_time, _now, EMPTY_HISTORY_CODE.
- Entry point: scribe/entrypoints/slack.py handle_summarize_command, its register_command block, _parse_since, _parse_since_seconds, _SINCE_UNITS; _parse_limit is shared with draft. Views (slack_views.py): to_slack_mrkdwn, mrkdwn_blocks, _SLACK_TEXT_LIMIT, summary_error_response, summary_success_response, summary_text, SUMMARY_DOMAIN. Only summarize uses them.
- Settings: scribe/settings.py IncidentSummarySettings (flat BaseSettings, five INCIDENT_SUMMARY__* aliases). No INCIDENT_SUMMARY name appears in terraform, .devcontainer or .github; app/.env.example was not read (denied).
- Catalogues: scribe/locales/incident_summary.{en-US,fr-FR}.yml (7 keys each).
- Registration: scribe/__init__.py registers draft and summarize; scribe requires openai.tenant and ai_writing.model. response/plugin.py -> entrypoints/slack.py register; response requires slack.tenant, so its early return without Slack loses nothing.
- Tests: scribe test_incident_scribe_summary_{service,slack,settings,locales}.py and test_incident_scribe_conversation_summarize.py (817 lines); test_incident_scribe_plugin_registration.py asserts both commands and both catalogues. Seam baselines: strict lines 47-49 and 53-55 (6 entries); legacy line 11 (summarize_transcript inline) and the legacy_scribe_transcript_reader_seam (TASK-145.11), which draft still needs.
- Pins: test_slack_command_registration_surface.py test_incident_summarize_returns_the_summary_ephemerally and ..._with_empty_history_says_there_is_nothing_yet; the command tree literal already lists sre.incident.summarize.
- modules/incident/incident_helper.py only lists the command in its help text: unchanged.
- response/entrypoints/ may hold no sentence literal (test_incident_response_locales.py), and scribe's views pass English fallbacks, so the moved views pass the key as the fallback (decisions/i18n.md).
- ADR: incident-management.md already places summarize in response; plugins.md:65 allows running without AI writing where the ADR designs that state; plugin-architecture.md:68 names scribe as requiring it.

## 2. Steps (two commits)
Commit 1, the move (behaviour unchanged).
1. response/service/prompt.py: the two prompt constants, verbatim.
2. response/service/summary.py: the summary functions; summarizer= becomes ai_writer=; reader, ai_writer, settings and `at` are passed in, not looked up (the response services' shape). Error code ErrorCode.EMPTY_HISTORY (same value). _transcript_line and _format_time are copied (about 25 lines) with TODO(TASK-145.9.4), the core renderer; commit 2 drops the copy's zone fallback.
3. response/entrypoints/slack_summary.py (register_summary, handle_summarize_command, argument parsing) and slack_summary_views.py (the views, key as fallback). slack.py register() calls register_summary. providers.py gains ai_writer(); incident_transcript_reader() exists.
4. git mv both catalogues to response/locales/; the one registration loads every file in the directory, as scribe's did.
5. Delete the summary path, views, catalogue, settings class and registration from scribe; its docstrings speak of draft only.
6. READMEs: scribe's summarize column and reference move to a Summarize section in response's README; umbrella README rows; ai_writing README consumers; INVENTORY.md summarize row repointed (its counts unchanged).
Commit 2, the two named changes.
7. N1: the service first asks ai_writer.is_available(). False: permanent error AI_WRITING_UNAVAILABLE, no transcript read and no model call; the entry point answers a new key result.unavailable (EN and FR). response/plugin.py declares no AI writing requirement; scribe keeps its own for draft.
8. N2 (OQ1): four values become [incident_response] keys in response/settings.py and base.toml with today's defaults: summary_history_limit 750, summary_max_history_limit 1000, summary_default_since_hours 24, summary_max_output_tokens 3000. The zone becomes [incident_core] time_zone, default America/Toronto, in common/settings.py (configuration.md: a value two or more subdomains read; TASK-145.9.4's core renderer reads it next). It is checked at boot as an IANA zone (the validator #1888 uses), so the copied formatter has no UTC fallback; scribe's draft keeps its own until TASK-145.11. Environment names: INCIDENT_RESPONSE__SUMMARY_* and INCIDENT_CORE__TIME_ZONE. ADR: configuration.md gains the one-zone sentence.
9. ADRs: plugins.md:65 and plugin-architecture.md:68 name summarize beside comms as a designed optional use, scribe's requirement being draft's; incident-management.md: the scribe shipped-state line and the tolerated line keep draft only; one dated Changes line each; configuration.md Changes line for the keys. These rulings are from 2026-11-09 (TASK-145.9).

## 3. Seams and pins
- Moved strict tests substitute through providers (a seam the guard allows) or pass fakes, so the 6 strict entries are removed and none added (47 -> 41). Legacy line 11 is removed (6 -> 5).
- Pins: ai_writer is replaced through response providers with InMemoryAIWriter, and the reader through response providers over the same FakeSlackClient. The first pin's check on the summarizer's argument becomes a check that one write call's source holds 'Rolled back the deploy'; the second pin gets an empty conversations_history reply. Every assertion on what the invoker sees is unchanged.
- The legacy_scribe_transcript_reader_seam fixture stays for draft; its docstring drops summarize.

## 4. Tests (app/tests/unit/features/incident/response/)
- test_incident_response_summary_service.py (from summary_service and conversation_summarize): empty history, prompts and budget sent, caller guidance, current time and time-stamped lines, window from --since, from the start, from the default; limits capped; failed start and failed read; unavailable writer: no read, no write.
- test_incident_response_summary_entrypoint.py: registration, arguments, reply, mrkdwn, empty, error, unavailable in EN and FR, no channel.
- test_incident_response_summary_settings.py: defaults, env override, non-positive limit refused, unknown zone fails validation. test_incident_response_locales.py: parity also for incident_summary.
- test_incident_response_plugin_requirements.py: response requires no openai.tenant and no ai_writing.model. scribe plugin registration test: draft only, incident_draft only.
- test_lifespan_incident_plugins_openai_requirement.py: unchanged (scribe's requirements stay).

## 5. Traceability
AC #1 (with parent #3 and #11): steps 1-6; registration tests of both plugins; rg finds no summar in scribe code or locales; make check-package-shape. AC #2: gates. Proposed AC #3 (OQ2): step 7; unavailable service and entry-point tests, requirements test. Proposed AC #4 (OQ1): step 8; settings test, make check-settings-key-ownership.

## 6. Size gate
Moved once: about 470 lines (service 190, entry point 120, views 95, settings 25, catalogues 16, README rest). New: about 110 (wiring, unavailable reply, keys). About 18 production files. The pure-move exception was approved 2026-11-09; it needs extending to N1 and N2 as a separate commit, a rule 3 exception (OQ3).

## 7. Blast radius and rollback
Production: the same command, prompts, budgets, reply and log events; only the plugin that registers it changes. Wrong wiring breaks summarize or, if both plugins register it, boot: one PR moves it and a test pins each plugin's commands. One git revert restores everything; no stored data, terraform, IAM or SSM change, so deploy-checks pre and post are not required. Deployments with response on and scribe off gain the command. An environment that overrides INCIDENT_SUMMARY__* falls back to the same defaults until it uses the new names.

## 8. Domain-model evolution
Not applicable: no entity, stored item or domain type changes.

## 9. Assumptions to verify at implementation
A1 no settings-inventory test pins [incident_response]'s key set (if one does, it gains the five). A2 import contracts allow response -> capabilities.ai_writing.api (comms and the on-call import are precedents). A3 a transcript reader fake exists in the capture tests to reuse. A4 git ls-files finds no other reader of scribe's summary names. A5 the human's env check shows no Codespaces secret named INCIDENT_SUMMARY__* (make env-checks, optional).

## 10. Not in this layer
TASK-145.9.4: security confirmation, the core renderer (it also replaces scribe draft's copy), find_incident_for_conversation, and replies through LanguagePolicy.reply_languages instead of user_locale. TASK-145.11: scribe's deletion and the INCIDENT_DRAFT__ settings.

## 11. Open questions
OQ1 settings: recommended as step 8. configuration.md answers it ('Migration rides with the work', 'a value moves once, to its end state', 2026-10-28), so the 2026-11-19 note to keep the flat names is superseded on approval. Sub-question: one [incident_core] time_zone (recommended) or a fourth zone key.
OQ2 unavailable reply: settled, in this layer. Ruled 2026-11-09 (TASK-145.9 notes); plugins.md: absence is reported as unavailable, never as an error. Withdrawn as a question.
OQ3 one PR of two commits (recommended) with a recorded size-gate rule 3 exception: N2 is required in the same change by configuration.md, and N1 cannot be reached in production while scribe requires ai_writing.model (precedents: TASK-145.7.6 OQ1, TASK-145.9.1 OQ5). N1 is an addition, so migration.md step 4 wants this explicit ruling.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-19 (human, #1877 review of TASK-25.10.2): the text-generation capability is named ai_writing: capabilities/ai_writing, Protocol AIWriter with is_available() and write(source, *, instructions, max_output_tokens=None), get_ai_writer(), error code AI_WRITING_UNAVAILABLE, log events openai_write_*. Its purpose is AI-written text only; any other AI use is a separate capability named for its purpose (plugin-architecture.md). Read 'text generation', TextGenerator and generate in this task as AI writing, AIWriter and write.

2026-11-19 (TASK-25.10.3): supersedes the signature and keyword in the two notes above. AIWriter.write is write(source, *, instructions, max_output_tokens: int, temperature: float | None = None): the budget is required. When summarize moves, name scribe's summarizer= parameter ai_writer= (typed AIWriter), not text_generator=. The summary's budget moves with it: INCIDENT_SUMMARY__MAX_OUTPUT_TOKENS (default 3000, IncidentSummarySettings.MAX_OUTPUT_TOKENS in features/incident/scribe/settings.py) goes to response's summary settings with the same env name, so production keeps sending 3000. The plugin that owns summarize declares Requirement('ai_writing.model') beside 'openai.tenant' only if it requires AI writing; per the 145.9/145.11 ruling (2026-11-09) response declares none, so the moved summarize meets an unset model as AI_WRITING_UNAVAILABLE (how it answers the invoker is this task's plan).

2026-11-30 implementation (stack-l2/task-145.9.3-summarize-move above #1913), as the approved plan, in two commits under the recorded rule 3 exception.
Commit 1, the move: response/service/summary.py and prompt.py, entrypoints/slack_summary.py and slack_summary_views.py, the incident_summary catalogues; scribe holds draft only. The service takes its reader, writer, policy and current time as arguments; the unused instructions argument is deleted (no production caller). Views pass the catalogue key as the fallback. Pins: the writer and the reader are substituted through response providers and the response catalogues are loaded; one assertion reads the model's source instead of an internal function's argument. Seam baselines 47 -> 41 and 6 -> 5.
Commit 2, N1: is_available() is asked before any read; result.unavailable in EN and FR; response declares no AI writing requirement. N2: four [incident_response] summary_* keys and [incident_core] time_zone (IANA, checked at boot); IncidentSummarySettings and the INCIDENT_SUMMARY__* names are gone. The startup configuration summary masks summary_max_output_tokens by its name (pinned, as openai.max_output_tokens was). ADRs: incident-management, plugins, plugin-architecture, configuration. The three stale lines about Done are fixed.
Evidence: ruff clean; mypy 32 errors in 10 files (baseline, none in touched files); import contracts 16 kept; settings-key ownership, package shape (2 baselined), test seams (41 strict, 5 legacy), fake coverage, sdk typing, vendor contract, runtime imports, aws seam and content schemas OK; pytest tests --ignore=tests/smoke: 8788 passed (run with the #1913 nudge fix in the tree). app/.env.example was not read. No terraform, IAM or SSM change: deploy-checks not required.

2026-12-01 (#1920 Copilot review): the default message limit is capped at summary_max_history_limit too, as the key promises; the entrypoint test's reader double implements the whole IncidentTranscriptReader. Both threads fixed.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-19T14:28:00Z

---

2026-11-19 (TASK-25.10.2 Q4, human): scribe keeps its summarizer= keyword (typed against the text-generation capability's TextGenerator) through 25.10.2 to avoid churning ~52 test sites; when this task moves the function, name the parameter for its role (text_generator=).

---

created: 2026-11-30T21:27:00Z

---

2026-11-30: planned in full, awaiting approval. Proposed ACs (not applied): #3 with AI writing unavailable, summarize answers that it is unavailable without reading the transcript or calling a model, and incident.response declares no AI writing requirement; #4 the summary settings are [incident_response] keys with today's defaults and IncidentSummarySettings is gone. Proposed wording for TASK-145.9.4: its core renderer also replaces scribe draft's copy, and summarize replies use LanguagePolicy.reply_languages.

---

created: 2026-11-30T21:54:00Z

---

2026-11-30 (program-scope assessment, human ask): OQ2 withdrawn (ruled 2026-11-09). OQ1 answered by configuration.md except the zone: an ADR gap, proposed [incident_core] time_zone. OQ3 needs a recorded rule 3 exception. Proposed, not applied: TASK-145.9.4 (renderer reads the zone; also replaces scribe draft's copy; reply_languages), TASK-145.11 (draft settings move to [incident_postmortem], its zone to [incident_core]), #1888 ([incident_postmortem] time_zone dropped before merge).

---

created: 2026-11-30T21:57:00Z

---

2026-11-30 (human): plan APPROVED as recommended, with a recorded size-gate rule 3 exception (N1 and N2 in one PR, two commits), AC #3 and AC #4 added, one [incident_core] time_zone with the scope changes of the table (145.9.4, 145.11, #1888/145.10.3, comms constant in the next task touching it), the stale Done-rule lines fixed in this layer, and the #1913 nudge fix prepared in its own layer with a TASK-99 note.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Summarize lives in incident.response; AI writing is optional there; its settings are [incident_response] summary_* and [incident_core] time_zone.
<!-- SECTION:FINAL_SUMMARY:END -->
