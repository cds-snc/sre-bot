---
id: TASK-145.11
title: Move the report draft into incident/postmortem and delete scribe
status: To Do
assignee: []
created_date: 2026-10-09 16:43
updated_date: '2026-12-01T16:46:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-134
  - TASK-145.9
  - TASK-145.10
  - TASK-145.10.6
  - TASK-145.9.4.3
references:
  - https://github.com/cds-snc/sre-bot/issues/1689
parent_task_id: TASK-145
priority: medium
type: task
ordinal: 361000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Layer D2 of TASK-145. Move: /sre incident draft becomes a postmortem use case and features/incident/scribe is deleted. The draft rules that TASK-145.6.1 moved unchanged into core's Google Docs adapter come back to postmortem in the same layer. The draft output does not change.

THIS SLICE
- scribe/service.py's draft path becomes postmortem/service/report.py (fill the report for review) with postmortem/service/prompt.py (section prompts and metadata rules), the drafted-section rendering and the template profile in postmortem/domain.py (pure rules over postmortem types; layout table of 2026-11-06, feature-packages.md), the draft settings slice, the incident_draft catalogue and the IncidentDocumentStore use through core's IncidentReport. The command registers under incident.postmortem. It calls the text-generation capability's structured fill (TASK-25.10, TASK-134) as scribe does before the move.
- The draft rules leave core/adapters/google_docs.py and move to postmortem (decided 2026-11-05, human; incident-management.md log). core keeps only what two or more subdomains use, and an adapter only translates.
  - postmortem renders the drafted sections into a neutral block body: headings, paragraphs, bullets and links. Rendering covers the model-text-to-lines step (_render_body_lines, _is_subheading, _strip_markdown), PR-reference linking (_PR_REFERENCE_PATTERN), the AI-draft banner text and the " - AI draft" title suffix, and the fix for values the model writes twice (_doubled_value_repairs, _halve_if_doubled).
  - The template facts become a template profile that postmortem passes as data: groups dropped when empty, labels styled as body text, metadata labels, and the guidance restored under named headings (_ENSURED_GUIDANCE). The profile is a postmortem constant until TASK-165's per-type document templates supply it.
  - IncidentReport.write_draft_copy takes the block body and the profile. The Google adapter keeps only Docs mechanics: spans, indexes, named ranges, tables, styles, batchUpdate requests and the Drive copy.
  - _SRE_BOT_GENERATED_TIMELINE stays with the report's timeline (TASK-145.9).
- Tests renamed test_incident_postmortem_report_*; mock patch strings rewritten.
- features/incident/scribe/ is deleted: entry point "incident.scribe" removed from pyproject, any import-linter ignore entry naming scribe renamed to the module that now imports it (never added), the umbrella layers contract lists response | comms | postmortem above core above common, the umbrella README loses the scribe section.
- The report draft is also offered when the status reaches Ready to be Reviewed: response raises the transition through an extension point in common/ and postmortem registers the reaction at startup; no subdomain imports the other. Omit this bullet if it pushes the slice over the size gate and open a follow-up.
- The draft calls the core security guard (TASK-145.9) before the structured fill; a security incident needs the responder's confirmation (incident-management.md 2026-11-06).
- Organisation wording leaves the prompt: the metadata options scribe hardcodes ("CDS Staff", "Other government department(s)", scribe/service.py:142) become data of the template profile, which TASK-165's per-type templates later supply (organisation-content.md, tolerated until this rebuild).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 /sre incident draft is handled by postmortem/report.py; features/incident/scribe no longer exists and incident.scribe is not an entry point
- [ ] #2 The umbrella layers contract is response | comms | postmortem above core above common with exhaustive = true
- [ ] #3 The import-linter ignore list has not grown; every renamed entry maps to an existing module
- [ ] #4 The draft command's behaviour and output are unchanged (existing tests pass under their new names), except the security confirmation of AC #8
- [ ] #5 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [ ] #6 core/adapters/google_docs.py holds no draft rules: body rendering, PR linking, banner and title text, the doubled-value fix and the template profile live in postmortem. IncidentReport.write_draft_copy takes a neutral block body and a template profile, and the draft output is unchanged
- [ ] #7 The draft lives in postmortem/service/report.py and postmortem/service/prompt.py, rendering and the template profile in postmortem/domain.py; make check-package-shape passes with no new baseline entry
- [ ] #8 /sre incident draft is refused for a security incident, or one whose flag cannot be read, until the responder confirms, through the core security guard
- [ ] #9 No organisation wording remains in the postmortem prompt: the metadata options are template-profile data
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Outline plan grounded at main d2d973ae (2026-10-09); re-ground at pickup (after TASK-145.10 and TASK-145.9). Behaviour-preserving move plus the draft-rule extraction (step 3a; human 2026-11-05): the transition reaction (report draft offered at Ready to be Reviewed) is behaviour and is NOT in this layer; it becomes a follow-up task when the extension point exists.

## Discovered state
- Draft path after TASK-145.6 and TASK-145.9: scribe/service.py (draft functions, _DRAFT_INSTRUCTIONS at 338, section rendering 488+, about 700 lines), scribe/domain.py draft types, scribe/settings.py IncidentDraftSettings, scribe/providers.py, scribe/entrypoints (draft command, draft responses, render_error, to_slack_mrkdwn), locales incident_draft.*, tests test_incident_scribe_draft_*.py, test_incident_scribe_conversation_draft.py, test_incident_scribe_providers_document_store.py; legacy_surface conftest.py:27-38 and test_slack_command_registration_surface.py:22-24 import scribe service and domain.
- pyproject: entry point incident.scribe; ignore entry scribe.service -> integrations.openai; umbrella layers line.

## Steps
1. `git mv` scribe/service.py -> postmortem/report.py (the prompt constants and section rendering may be split into postmortem/prompt.py in the same move), scribe/domain.py -> merged into postmortem/domain.py, settings class into postmortem/settings.py, providers into postmortem/providers.py, entrypoints draft command and views into postmortem/entrypoints (shared helpers render_error and to_slack_mrkdwn: to core/api if comms or response also use them, else move), locales incident_draft.* into postmortem/locales.
2. Tests renamed test_incident_postmortem_report_*; patch strings rewritten; legacy_surface imports repointed.
3a. Draft rules out of core (human, 2026-11-05). In core/adapters/google_docs.py's section writer (from TASK-145.6.1), move the draft rules to postmortem (postmortem/report.py, or postmortem/draft_rendering.py if report.py grows too large):
  - the body rendering: _render_body_lines, _is_subheading, _strip_markdown, the line kinds;
  - PR-reference linking: _PR_REFERENCE_PATTERN and the link detection behind _pr_link_requests;
  - the banner text and the title suffix;
  - the doubled-value fix: _doubled_value_repairs and _halve_if_doubled, as rules over the drafted values;
  - the template profile as a frozen dataclass: _REMOVE_WHEN_EMPTY_LABELS, _REGULAR_TEXT_LABELS, _METADATA_LABELS, _ENSURED_GUIDANCE.

  The neutral block body (a heading, paragraph, bullet or link run) and the template profile are frozen dataclasses in core/domain.py, exported by core/api.py, because they form the IncidentReport port's signature. IncidentReport.write_draft_copy takes them. The adapter turns blocks into Docs requests and applies the profile to the template's structure, and keeps _RequestBuilder, span, index and table helpers, named ranges, styles, the copy and _SRE_BOT_GENERATED_TIMELINE (TASK-145.9). The moved section-writer tests are split: rendering and profile cases go to test_incident_postmortem_report_*; Docs request cases stay in test_incident_core_google_docs_sections.py with blocks as input. The expected documents do not change.
3. Delete features/incident/scribe/; pyproject: remove the incident.scribe entry point, rename the openai ignore entry to postmortem.report (not added), umbrella layers "response | comms | postmortem" above core above common, exhaustive; umbrella README drops scribe; INVENTORY row for draft repointed.
4. TASK-134 later moves the generic answer parsing from postmortem/report.py to the text-generation capability.

## AC traceability
AC1: steps 1, 3 -> registration test under incident.postmortem; `ls features/incident` has no scribe. AC2: step 3 -> lint-imports with the final layers contract. AC3: step 3 -> ignore list count unchanged. AC4: steps 2, 3a -> draft tests green under new names, unchanged expected documents. AC5: gates. AC6: step 3a -> rg in core/adapters/google_docs.py finds none of the moved names; the adapter test feeds blocks and a profile.

## Test matrix
No new behaviour: the moved suite is the proof; plugin loading test lists response, comms and postmortem.

## Assumptions and doubts
- render_error and to_slack_mrkdwn may be used by response (summarize) too; then they belong in core/api as shared presentation helpers (two consumers), decided at pickup.

## Size
A move of about 1,000 lines, plus the draft-rule extraction: about 250 moved lines and about 60 new (block and profile types, the adapter's block-to-request step); pyproject and README edits. Re-check the size gate at pickup; the human expects it to fit.

## Blast radius and rollback
A missed import breaks the draft command at boot; the lifespan test catches it. Single `git revert`.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-10-13 re-ground: the draft move keeps today's behaviour (fills the report document). Under the TASK-147 flag the draft writes proposals to the record instead (TASK-147.7), so the moved draft keeps its fill step behind a seam that slice can redirect.

2026-11-06 (TASK-36.1.2 OQ1/OQ6, human-approved): legacy pin and cutover rules apply: decisions/migration.md recipe steps 2 and 4, decisions/transport-slack.md (legacy ids), decisions/testing.md (seams during the legacy migration); checklist in the implementation-planning skill (Legacy Surfaces). Rebuild/cutover task: pins pass with assertions unchanged; fixtures rewired to the target Protocol fakes and their seam-baseline entries removed; legacy_only_* tests for behaviour it ends deleted; modal-internal ids take the plugin prefix, ids on posted messages stay as legacy aliases; new tests in the strict zone (make check-test-seams, TASK-187).

2026-11-06 (human, TASK-186 review): the plan's module names (postmortem/report.py, draft_rendering.py, prompt.py) are superseded by the 2026-11-06 layout table: postmortem/service/report.py, postmortem/service/prompt.py, rendering and the template profile in postmortem/domain.py. Scope gains the core security guard call and the organisation wording moving into the template profile (description and ACs updated); re-approve the plan at Stack M's pickup.

2026-11-09 (TASK-25.10 plan, open for this task's re-plan): incident.scribe declares Requirement('openai.tenant') (TASK-172; TASK-25.10.3 adds 'text_generation.model'), so scribe aborts boot without a model gateway. When this task moves scribe's draft path into incident.postmortem, the requirement must not move with it unchanged. Requiring text generation in postmortem would abort the whole postmortem plugin, its records included, in any environment without a gateway, and ci.toml would switch it off, dropping its CI boot coverage (plugins.md). Recommendation: the moved use becomes optional, like comms' drafting. It asks the capability's is_available() (TASK-25.10.2) and answers with an unavailable message otherwise, and the plugin declares no text-generation requirement. This narrows TASK-172's 'scribe requires it' to the dissolved package. It needs a human ruling at this re-plan, recorded in plugin-architecture.md and plugins.md.

2026-11-09 (human): ruled. The moved text-generation use is optional: it asks is_available() (TASK-25.10.2) and answers with an unavailable message otherwise. The plugin it moves into declares no text-generation requirement. TASK-172's 'scribe requires it' holds only while scribe exists. Record it in plugin-architecture.md and plugins.md with this task's PR.

2026-11-19 (human, #1877 review of TASK-25.10.2): the text-generation capability is named ai_writing: capabilities/ai_writing, Protocol AIWriter with is_available() and write(source, *, instructions, max_output_tokens=None), get_ai_writer(), error code AI_WRITING_UNAVAILABLE, log events openai_write_*. Its purpose is AI-written text only; any other AI use is a separate capability named for its purpose (plugin-architecture.md). Read 'text generation', TextGenerator and generate in this task as AI writing, AIWriter and write.

2026-11-30 (human, TASK-145.9.3 approval): the draft settings (INCIDENT_DRAFT__*) become [incident_postmortem] keys, and the draft's zone is [incident_core] time_zone (configuration.md), checked at boot, so the UTC fallback goes.

2026-12-01 (human, TASK-145.9.4 assessment): the confirmation is the button on the private refusal that summarize gets in TASK-145.9.4.2, reused; AC #4 reworded (it contradicted AC #8); the core renderer already replaced draft's copy (TASK-145.9.4.1); the organisation switch TASK-145.9.4.3 lands first.

2026-12-01 (human, TASK-145.9.4.3): scribe draft already refuses a security incident or an unreadable flag when [incident_core] security_incident_ai is off (scribe/service.py _switched_off_refusal, TODO(TASK-145.11)). This task makes the guard call unconditional, adds the button of AC #8 (offered only when the check is not switched_off) and keeps user_id; delete the line in incident-management.md's tolerated list.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-05T15:54:00Z

---

2026-11-05 (human, raised in the TASK-145.6.1 review): scope grows. The draft rules that TASK-145.6.1 moved unchanged into core/adapters/google_docs.py return to postmortem in this layer: body rendering, PR-reference linking, banner and title, the doubled-value fix, and the template profile (empty-group drops, body-text labels, metadata labels, restored guidance). write_draft_copy takes a neutral block body and the profile; the adapter keeps only Docs mechanics. Plan step 3a, AC #6. The human expects no size-gate split; re-check at pickup.

---

created: 2026-11-16T15:51:00Z

---

2026-11-16 (human, TASK-145.8.4 OQ4): decisions/migration.md step 4 amended (rides with L6b): a cutover changes behaviour only as a named change of kind (a) legacy bug no pin asserts, (b) behaviour an accepted end-state ADR replaces, (c) expired deprecated form after a usage check, (d) retired surface; additions only by an explicit plan ruling. At planning, classify each behaviour change of this task by kind, pin it (test_legacy_only_* or edited pin citing the ruling) and list it in the PR body.

---

created: 2026-11-19T14:28:00Z

---

2026-11-19 (TASK-25.10.2 Q4, human): scribe keeps its summarizer= keyword (typed against the text-generation capability's TextGenerator) through 25.10.2 to avoid churning ~52 test sites; when this task moves the function, name the parameter for its role (text_generator=).

---
<!-- COMMENTS:END -->
