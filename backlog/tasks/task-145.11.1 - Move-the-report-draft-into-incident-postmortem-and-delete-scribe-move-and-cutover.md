---
id: TASK-145.11.1
title: >-
  Move the report draft into incident/postmortem and delete scribe (move and
  cutover)
status: Done
assignee: []
created_date: '2026-12-15T14:14:00Z'
updated_date: '2026-12-15T14:47:00Z'
labels:
  - incident
  - features
  - slack
dependencies: []
parent_task_id: TASK-145.11
priority: medium
type: task
ordinal: 609000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice M5a of TASK-145.11 (plan v2, approved 2026-12-15). Scribe's draft path moves into incident/postmortem: postmortem/service/report.py and postmortem/service/prompt.py, the draft types into postmortem/domain.py, the Slack entrypoints beside postmortem's, the incident_draft texts into the incident_postmortem catalogue as draft.*. The report, transcript reader and AI writer are reached through postmortem/providers.py. The draft settings become [incident_postmortem] draft_* keys. The draft asks the AI writer whether it is available and answers unavailable otherwise; postmortem declares no AI requirement and declares incident_core.folder_id and report_template_id. features/incident/scribe is deleted with its entry point, enablement keys and seam baseline entries. Draft rules stay in core's adapter (M5b); the security confirmation and organisation wording are M5c.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 /sre incident draft is registered by incident.postmortem and handled by postmortem/service/report.py; features/incident/scribe no longer exists and incident.scribe is neither an entry point nor an enablement key
- [x] #2 The umbrella layers contract lists comms, postmortem and response above core above common, exhaustive; the import-linter ignore list has not grown
- [x] #3 The draft's behaviour and output are unchanged where AI writing is configured: the moved tests pass under test_incident_postmortem_report_* names with their assertions unchanged, and the legacy draft pins pass
- [x] #4 With [ai_writing] model unset, postmortem boots and /sre incident draft answers that AI writing is not set up, in EN and FR, without reading the conversation
- [x] #5 The draft settings are [incident_postmortem] draft_default_history_limit, draft_max_history_limit, draft_default_since_hours and draft_max_output_tokens with today's defaults; no INCIDENT_DRAFT__ name remains
- [x] #6 Of the nine scribe test-seam baseline entries, the four a postmortem provider replaces (the report and transcript reader factories, the legacy reader fixture) are deleted and the other five are re-keyed to the moved files (testing.md's move rule); make check-test-seams, check-package-shape, check-settings-key-ownership, check-import-contracts and check-task-references pass
- [x] #7 ruff, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-15 (H115) with TASK-145.11 plan v2; full plan on the parent.
## M5a TASK-145.11.1: move and cutover

1. `git mv` with no edits first (one commit, so review sees renames), then the rewiring commit:
   - scribe/service.py → postmortem/service/report.py (orchestration, parsing, PR helpers) and postmortem/service/prompt.py (`_DRAFT_INSTRUCTIONS`, field labels, the prompt assembly).
   - domain.py's `AI_AUTHOR`, `DraftedDocument` → postmortem/domain.py.
   - entrypoints → postmortem/entrypoints/slack_draft.py and slack_draft_views.py; `render_error` moves with them (one consumer; it stays out of core).
   - locales: `incident_draft.*` joins the `incident_postmortem` catalogue as `draft.*`, texts unchanged in EN and FR.
2. Ports through postmortem/providers.py: `incident_report()`, `incident_transcript_reader()`, `ai_writer()`, like response's providers. The `summarizer=` keyword becomes `ai_writer=` (comment of 2026-11-19). Tests override the providers, so the nine scribe seam entries are deleted from both baselines, not renamed, and the legacy fixture `legacy_scribe_transcript_reader_seam` goes (migration.md step 2: rewired to the Protocol fakes).
3. Settings (ruling 2026-11-30): `IncidentDraftSettings` becomes four `[incident_postmortem]` fields `draft_default_history_limit` 500, `draft_max_history_limit` 1000, `draft_default_since_hours` 24, `draft_max_output_tokens` 4000, with bounds, mirrored in base.toml. The `INCIDENT_DRAFT__*` names are set nowhere (no terraform, SSM or environment file; env-checks run confirms before the merge), so nothing reads differently.
4. The plugin: postmortem registers the `incident draft` subcommand and declares `incident_core.folder_id` and `incident_core.report_template_id` (the draft's copy needs them; production sets both, since scribe requires them today). It declares no AI requirement: report.py asks `ai_writer().is_available()` first and answers `AI_WRITING_UNAVAILABLE` with an EN/FR "AI writing is not set up here" reply (summary.py :105 pattern). `openai.tenant` and `ai_writing.model` leave the incident feature's draft path.
5. Deletions: features/incident/scribe/ (README too), the pyproject entry point and test env line, base.toml and ci.toml `incident.scribe` keys, protected_modules :468; umbrella layers `comms | postmortem | response` above core above common, exhaustive (AC #2); umbrella README scribe rows; INVENTORY.md row for `/sre incident draft` repointed.
6. Tests: the 8 files become test_incident_postmortem_report_*.py (service, conversation, slack, settings, locales, requirements, report default, plugin registration), assertions unchanged; patch strings rewritten to providers; the two legacy pins pass unchanged except their seam (pins edited only in their wiring). New tests: unavailable answer, postmortem boots with `[ai_writing] model` unset, the subcommand under `incident.postmortem`. Server/plugin tests drop `incident.scribe`.
7. ADRs: incident-management.md (tolerated line :140 deleted; log line), plugins.md :115 and plugin-architecture.md (the 2026-11-09 ruling: the moved use is optional, no requirement), feature-packages.md :98, configuration.md if it lists slices.
8. Named changes (migration.md step 4): NC1 kind (b), environments without an AI model: the draft answers "unavailable" instead of postmortem failing boot (ruled 2026-11-09). NC2 kind (d), the `incident.scribe` plugin key and the `INCIDENT_DRAFT__*` environment names retire. No log event renamed (`incident_draft_*` stay; Sentinel queries may read them).

Change notice (developer FYI): `incident.scribe` and `INCIDENT_DRAFT__*` are gone; the draft is switched by `incident.postmortem` and tuned by `[incident_postmortem] draft_*`. No user announcement.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 implemented on branch task-145.11.1-draft-into-postmortem from main fe7e34f3 (clone /home/vscode/clones/m5a-141355, own venv), two commits: renames only, then the rewiring.
- AC #1: postmortem/plugin.py registers draft through entrypoints/slack_draft.py; scribe/ deleted; pyproject entry point, base.toml and ci.toml keys, protected_modules and the test env line removed; test_incident_postmortem_plugin_registration.py reads the installed entry points (incident.scribe absent).
- AC #2: layers 'comms | postmortem | response', exhaustive; ignore_imports untouched (no scribe entry existed); lint-imports 20 kept.
- AC #3: the four moved suites (report_draft, report_conversation, report_entrypoint, report_default) pass with assertions unchanged; changes are imports, patch targets (providers), the summarizer= keyword renamed ai_writer= (comment of 2026-11-19), and the settings fixture. Legacy pins: the harness loads the postmortem plugin module instead of scribe, so the pinned command tree gains sre.incident.schedule (production already serves it); the harness fixture loads the harness plugins' catalogues, as startup does, because the moved views now take wording only from the catalogue (postmortem's no-sentence-literal rule); 364 legacy-surface tests pass.
- AC #4: draft_incident_document_from_conversation asks providers.ai_writer().is_available() first and returns AI_WRITING_UNAVAILABLE before any lookup; draft.result.unavailable EN/FR; plugin declares no AI requirement (tests: report_conversation TestAIWritingNotSetUp, report_entrypoint unavailable notice, report_requirements unset model boots, plugin_requirements no AI requirement, the lifespan integration test with postmortem enabled names no AI setting).
- AC #5: four [incident_postmortem] draft_* fields with bounds and a default<=max check, mirrored in base.toml; settings_load covers defaults and out-of-range values; .env.example drift test passes unchanged.
- AC #6: deviation from plan v2's 'nine deleted': deleting the five seams that stub the use case itself (the clock, the inner draft call, the handler and its service call, the pin's inline drafter) would rewrite the assertions AC #3 keeps, and testing.md's move rule re-keys a move's own entries. So the four that providers replace are deleted (strict get_incident_report x2, get_incident_transcript_reader; legacy reader fixture) and five are re-keyed (strict 7 -> 4, legacy 2 -> 1). The five make checks pass; ai_writing README consumers list names postmortem.
- Also: README moved to postmortem/README.md (draft reference kept, settings table renamed); umbrella README, INVENTORY row, ADR lines (incident-management tolerated line deleted, plugins, plugin-architecture, feature-packages, organisation-content, outbound-clients); doc-17 M5 rows.
- Gates: ruff clean, format clean; targeted 5582 passed; mypy 28 errors in 8 files (main's baseline, none touched).

2026-12-15 gates on the rebased tree (main 5bfd642f): full pytest 10827 passed, 8 skipped (the first run found the configuration summary masking draft_max_output_tokens by its name, pinned beside summary_max_output_tokens); mypy 28 errors in 8 files (baseline).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The report draft (/sre incident draft) is part of incident.postmortem: service/report.py and service/prompt.py, providers for the report, transcript reader and AI writer, [incident_postmortem] draft_* settings, draft.* catalogue keys; AI writing is optional (unavailable answer, no AI requirement); scribe and its entry point are deleted; four seam entries deleted, five re-keyed; ADRs and docs updated. Output unchanged where AI writing is configured.
<!-- SECTION:FINAL_SUMMARY:END -->
