---
id: TASK-145.11
title: Move the report draft into incident/postmortem and delete scribe
status: Done
assignee: []
created_date: 2026-10-09 16:43
updated_date: '2026-12-15T18:54:00Z'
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
- [x] #1 /sre incident draft is handled by postmortem/report.py; features/incident/scribe no longer exists and incident.scribe is not an entry point
- [x] #2 The umbrella layers contract is response | comms | postmortem above core above common with exhaustive = true
- [x] #3 The import-linter ignore list has not grown; every renamed entry maps to an existing module
- [x] #4 The draft command's behaviour and output are unchanged (existing tests pass under their new names), except the security confirmation of AC #8
- [x] #5 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [x] #6 core/adapters/google_docs.py holds no draft rules: body rendering, PR linking, banner and title text, the doubled-value fix and the template profile live in postmortem. IncidentReport.write_draft_copy takes a neutral block body and a template profile, and the draft output is unchanged
- [x] #7 The draft lives in postmortem/service/report.py and postmortem/service/prompt.py, rendering and the template profile in postmortem/domain.py; make check-package-shape passes with no new baseline entry
- [x] #8 /sre incident draft is refused for a security incident, or one whose flag cannot be read, until the responder confirms, through the core security guard
- [x] #9 No organisation wording remains in the postmortem prompt: the metadata options are template-profile data
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Grounded on main fe7e34f3 (2026-12-15, after #2001), clone /home/vscode/clones/plan145-11-140209. Replaces the 2026-10-09 outline on the task. Inputs: the task (description, ACs #1-#9, notes and comments to 2026-12-01), doc-17, decisions/incident-management.md, plugins.md, plugin-architecture.md, migration.md (recipe steps 2 and 4, rule 7), the seam baselines.

## Discovered state (main fe7e34f3)

- **scribe/** is about 1,060 production lines in 8 modules. `service.py` (690): the orchestration `draft_incident_document_from_conversation` :225-303 and `draft_incident_document` :335-462 (`summarizer: AIWriter | None` :340, `fill_template` :387); the prompt `_DRAFT_INSTRUCTIONS` :70-166 with organisation wording at :140 ("CDS Staff", "Other government department(s)", "Other"), the model field labels :167-174; answer parsing and PR helpers :180-214, :463-690; the security refusal `_switched_off_refusal` :305-332 (`TODO(TASK-145.11)` :310), refusing only under `security_incident_ai = "off"`. `entrypoints/slack.py` (158) and `slack_views.py` (136; `render_error` is used only here); `domain.py` (35: `AI_AUTHOR`, `DraftedDocument`); `settings.py` (40: `IncidentDraftSettings`, env-alias-only `INCIDENT_DRAFT__*`, no TOML table, none set by terraform or any environment file); `__init__.py` (64: requirements `openai.tenant`, `ai_writing.model`, `slack.tenant`, `google_workspace.tenant`, `incident_core.folder_id`, `incident_core.report_template_id`; catalogue domain `incident_scribe`, keys `incident_draft.*`).
- No production module outside scribe imports it. Registrations: pyproject entry point :49; base.toml :451 `"incident.scribe" = true`, ci.toml :21 false; pyproject :149-151 test env; import-linter umbrella layers :406 `comms | postmortem | response | scribe`, protected_modules :468. No ignore_imports entry names scribe.
- Tests: 105 functions in 8 files under tests/unit/features/incident/scribe/; legacy_surface conftest (fixture `legacy_scribe_transcript_reader_seam`, owner TASK-145.11) and two `incident draft` pins in test_slack_command_registration_surface.py :393, :416; several server/plugin tests name `incident.scribe`. Seam baselines: test_seams_legacy.txt :9, :11 and test_seams_strict.txt :40-46 (nine scribe entries).
- **postmortem/** is scheduling only (domain.py 283, providers.py 61, plugin.py 48 requiring slack, google_workspace, calendar_id, canada_holidays); no AI import. It is off in ci.toml, like scribe.
- **core/adapters/google_docs.py** is 2,243 lines. Draft rules are interleaved with Docs mechanics: constants :668-758 (title suffix, banner prefix, PR pattern, line kinds, `_ENSURED_GUIDANCE`, the three label sets), `_doubled_value_repairs`/`_halve_if_doubled` :1786-1845, `_render_body_lines`/`_is_subheading`/`_strip_markdown` :2003-2058, `_pr_link_requests` :2071-2098, and rule decisions inside `_fill_section_requests` :1175-1312, `_placements_for` :1313-1385, `_empty_label_spans`, `_ensured_guidance_operations`, `_regular_label_requests`. `IncidentReport.write_draft_copy(report, drafts, fields, links)` at core/api.py:508; fake at core/adapters/in_memory.py:569; 91 section-writer tests plus a 16-test parity suite.
- **The guard** is `check_security_confirmation` (core/api.py:996). `summarize` shows the pattern for this task: a private refusal with a confirm button (`incident.response.summarize_confirm`, response/entrypoints/slack_summary_views.py:14), the request carried in the button value, the press re-running with `security_confirmed=True` (slack_summary.py:170-191).
- **Optional AI** pattern: summary.py:105 returns `AI_WRITING_UNAVAILABLE` before any lookup; comms hides its button (form.py:188).

## Size gate

About 1,060 moved scribe lines, about 450 rule lines moved out of the adapter, about 300 new lines, roughly 40 files across two subsystems (core's report adapter and postmortem), and a mix of mechanical move and behaviour change. That is far past the gate, so the task becomes a coordinator over three single PRs from main, merged in order. Each one is a production slice; none is dark (precedent: M1 TASK-145.10.1 was a verbatim move of its own).

| Slice | Task | What | Behaviour | Size (prod) |
| --- | --- | --- | --- | --- |
| M5a | TASK-145.11.1 | Move and cutover: scribe's draft into postmortem, scribe deleted, settings to `[incident_postmortem]`, ports through postmortem/providers.py, AI optional | unchanged where AI is configured (production); where it is not, postmortem boots and draft answers "unavailable" (ruling 2026-11-09) | ~1,060 moved (git mv, renames detected), ~120 new, ~22 files |
| M5b | TASK-145.11.2 | Draft rules out of core's Google Docs adapter: a neutral block body and a template profile; `write_draft_copy` takes them | unchanged: the section writer's expected requests are byte-for-byte the same | ~450 moved, ~150 new, ~8 files |
| M5c | TASK-145.11.3 | Security confirmation under `confirm` (AC #8), organisation wording into the profile (AC #9), tolerated lines closed | responders confirm before drafting a security incident | ~160 new, ~9 files |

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

## M5b TASK-145.11.2: draft rules out of the adapter

1. core/domain.py, exported by core/api.py (they form the port's signature): `DraftBlock` = `HeadingBlock | ParagraphBlock | BulletBlock`, each a frozen dataclass of `TextRun`s (text, optional link url); `DraftSectionBody(heading, blocks, banner)`; `ReportTemplateProfile` (frozen: `remove_when_empty_labels`, `regular_text_labels`, `metadata_labels`, `ensured_guidance`, `title_suffix`).
2. postmortem/domain.py (layout table of 2026-11-06) takes the rules as pure functions: model text to blocks (`_render_body_lines`, `_is_subheading`, `_strip_markdown`, line kinds), PR-reference linking (the pattern makes link runs; the adapter only styles a run that carries a url), banner text, the doubled-value fix over drafted values, and `DEFAULT_REPORT_PROFILE`, a postmortem constant until TASK-165's per-type templates supply it.
3. `IncidentReport.write_draft_copy(report, bodies, fields, profile)` replaces `(drafts, fields, links)`. The adapter keeps spans, indexes, named ranges (`incident_draft::` unchanged), tables, styles, batchUpdate and the Drive copy, and `_SRE_BOT_GENERATED_TIMELINE`; it applies the profile's sets mechanically. The fake and the parity suite take the new signature.
4. Tests split: rendering and profile cases move to test_incident_postmortem_report_rendering.py; Docs request cases stay in test_incident_core_google_docs_sections.py, fed blocks and the default profile. **Proof of AC #6:** every expected request list in the 91 section tests is unchanged; rg finds none of the moved names in the adapter.
5. Risk: postmortem/domain.py grows from 283 to about 700 lines. If the package-shape check or the layout table allows it, a `domain/` package split comes later, not here.

No notice, no announcement.

## M5c TASK-145.11.3: security confirmation and organisation wording

1. report.py calls `check_security_confirmation` under either rule with `confirmed` and `user_id` (TODO :310 removed). Under `confirm`, a security incident or an unreadable flag gets the private refusal with a Confirm button, `incident.postmortem.draft_confirm`; the button value carries the request (since, limit); the press re-runs with `confirmed=True`, logged once by the guard. Under `off` no button is offered (unchanged). EN/FR keys `draft.confirm.security`, `draft.confirm.unreadable`.
2. AC #9: the metadata options ("CDS Staff", "Other government department(s)", "Other") become `ReportTemplateProfile.metadata_options`; prompt.py builds the instructions from the profile. A test asserts the built prompt equals today's text for the default profile, so the model sees no change.
3. ADRs: incident-management.md tolerated line :141 deleted, log line; the test bullet at :133 now true for draft.
4. Named change NC3 kind (b): under `confirm`, draft asks the responder before a model call on a security incident (incident-management.md 2026-11-06 rule).

User announcement (responders, EN/FR): drafting a security incident's report now asks you to confirm first, as the summary does. Screenshot: the private refusal with Confirm. Change notice: none beyond the user announcement.

## Out of scope, with owners

- The draft offered at Ready to be Reviewed (description bullet): not in this task. Proposed follow-up task (created on approval): response shows a "Draft the report" control on the status change only when `EnabledPlugins` holds `incident.postmortem`, and postmortem answers its action id. That is the M3 nudge's pattern, which needs no `common/` extension point, so it does not wait on the plugins.md :47 amendment that TASK-147.7 owns.
- Draft writes proposals to the record: TASK-147.7, behind the flag; `write_draft_copy` is the seam it redirects.
- Step 4 of the old outline (TASK-134 moves parsing): done by #1880, dropped.

## Acceptance criteria mapping

AC #1, #2, #3: M5a (#3: ignore count unchanged, no scribe entry exists today). AC #4: M5a and M5b (renamed tests green, expected requests unchanged), M5c's NC3. AC #5: each slice. AC #6, #7: M5b (#7's report.py and prompt.py land in M5a). AC #8: M5c. AC #9: M5c. Each subtask gets its own ACs from this mapping; the coordinator closes when all three are Done.

## Open questions (recommendation first)

- OQ1 Slicing: (a) three PRs as above, recommended (move, refactor and behaviour apart; each one revert); (b) M5a+M5b in one PR with a size exception (~1,800 lines in one review, two subsystems). 
- OQ2 Report requirements on postmortem: (a) postmortem declares `incident_core.folder_id` and `report_template_id`, recommended (production has both; an environment without them already fails boot with scribe on); (b) check them at call time, so scheduling runs without report folders. (b) matters only to an organisation that schedules retros but has no report template, which no ADR names yet.
- OQ3 Catalogue keys: (a) `incident_draft.*` becomes `incident_postmortem` `draft.*`, recommended (one catalogue per plugin); (b) keep a separate `incident_draft` domain owned by postmortem.

## Gates and rollout

Each slice: ruff and targeted tests during, then make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references; full mypy (baseline 28 in 8) then full pytest under the shared lock. Blast radius: M5a, a missed registration breaks `/sre incident draft` or postmortem's boot (the lifespan and registration tests cover both); M5b, a wrong request list garbles a draft copy, never the source report (the draft writes a copy); M5c, the security path only. Each is one `git revert`. Order: M5a, M5b, M5c, each merged alone after the previous is deployed; none needs a quiet window.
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

2026-12-15 (human, H115): plan v2 approved, all as recommended: OQ1 three slices, TASK-145.11.1 (M5a move and cutover), TASK-145.11.2 (M5b draft rules out of core's adapter), TASK-145.11.3 (M5c security confirmation and organisation wording), each a single PR from main merged in order; OQ2 postmortem declares incident_core.folder_id and report_template_id; OQ3 the incident_draft texts join the incident_postmortem catalogue as draft.*. The Ready to be Reviewed offer is TASK-219. This task is the coordinator: Done when the three subtasks are.

2026-12-15: M5a TASK-145.11.1 (#2010) and M5b TASK-145.11.2 (#2013) merged and deployed; M5c TASK-145.11.3 closes AC #8 and #9 in its PR. AC #5 held in each slice (mypy 28/8, full pytest green). Follow-up TASK-219 (draft offered at Ready to be Reviewed) stays open.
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

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The report draft lives in incident/postmortem and scribe is deleted (M5a); the draft rules left core's Google Docs adapter for a neutral block body and a template profile (M5b); the draft asks for the security confirmation under confirm and the organisation's group labels are profile data (M5c).
<!-- SECTION:FINAL_SUMMARY:END -->
