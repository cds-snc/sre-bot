---
id: TASK-145.11.2
title: >-
  Draft rules leave core's Google Docs adapter: a neutral block body and a
  template profile
status: Done
assignee: []
created_date: '2026-12-15T14:14:00Z'
updated_date: '2026-12-15T18:24:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.11.1
parent_task_id: TASK-145.11
priority: medium
type: task
ordinal: 610000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice M5b of TASK-145.11 (plan v2, approved 2026-12-15). The draft rules in core/adapters/google_docs.py move to postmortem/domain.py: model text to blocks (_render_body_lines, _is_subheading, _strip_markdown, line kinds), PR-reference linking, the banner text and the ' - AI draft' title suffix, the doubled-value fix (_doubled_value_repairs, _halve_if_doubled) and the template profile (_REMOVE_WHEN_EMPTY_LABELS, _REGULAR_TEXT_LABELS, _METADATA_LABELS, _ENSURED_GUIDANCE) as DEFAULT_REPORT_PROFILE. core/domain.py gains the block body and ReportTemplateProfile types, exported by core/api.py; IncidentReport.write_draft_copy takes the bodies, fields and the profile. The adapter keeps Docs mechanics only. Behaviour unchanged.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 core/adapters/google_docs.py holds none of the moved rule names: body rendering, PR linking, banner and title text, the doubled-value fix and the template profile live in postmortem/domain.py
- [x] #2 IncidentReport.write_draft_copy takes a neutral block body and a ReportTemplateProfile; the in-memory fake and the parity suite follow
- [x] #3 Every expected request list in the section-writer tests is unchanged: the draft copy's content does not change
- [x] #4 make check-package-shape passes with no new baseline entry; ruff, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15: implemented above #2010 (M5a, 39c73195) in clone /home/vscode/clones/m5b-151420. core/domain.py gains TextRun, HeadingBlock, ParagraphBlock, BulletBlock (DraftBlock), DraftSectionBody(heading, blocks, is_drafted, as_list) and ReportTemplateProfile, exported by core/api.py. postmortem/domain.py holds the rules: draft_body, render_blocks, link_runs, single_value_if_doubled and DEFAULT_REPORT_PROFILE. IncidentReport.write_draft_copy(report, bodies, fields, profile); the adapter keeps Docs mechanics and applies the profile.
Deviations from the plan, all forced by core not importing postmortem: DraftSectionBody carries is_drafted and as_list instead of a banner (the banner is one line on the document, not per section; is_drafted keeps the copy made when no section is answered; as_list drives the table fill). ReportTemplateProfile adds banner_prefix, banner_suffix (the adapter adds the time and finds old banners by the prefix) and collapse_repeated_value (the doubled-value check runs on the copied document's text). IncidentReport.read_sections takes the profile too: it tells template labels from section headings with the metadata and regular-text labels.
Tests: the 101 section-writer tests stay in test_incident_core_google_docs_sections.py, fed by postmortem's real draft_body and DEFAULT_REPORT_PROFILE; rendering and profile rules get direct tests in test_incident_postmortem_report_rendering.py (42). The draft test's link-harvest case now cites the PR it expects linked (links come from the runs).
AC #1: rg of the moved names in core/adapters/google_docs.py finds nothing. AC #2: Protocol, fake (DraftCopy records bodies and profile), parity suite follow. AC #3: an AST comparison of the sections file before and after: 91 expected request lists, same names, no literal changed; 101 passed. Gates: ruff; check-import-contracts 20 kept; check-settings-key-ownership, check-package-shape (2 baselined), check-test-seams (35 and 3), check-task-references OK, no baseline changed; mypy 28 errors in 8 files (baseline, none in a touched file).

Full pytest tests --ignore=tests/smoke: 10869 passed, 8 skipped (M5a's 10827 plus the 42 rendering tests).

2026-12-15 (#2013 review): Copilot's finding fixed: the adapter's known-label set includes the profile's remove-when-empty labels, so a label a profile only drops when empty is never read as a section (the default profile is unchanged: its set is within the regular-text labels). Test test_a_label_the_profile_only_drops_when_empty_is_not_a_section. mypy 28/8; pytest 10870 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The report draft's rules (body rendering, PR-reference linking, banner and title wording, doubled-value check, template label sets) live in postmortem/domain.py; core's Google Docs adapter writes a neutral block body under a ReportTemplateProfile passed by the caller (write_draft_copy and read_sections take it). The draft copy's Docs requests are unchanged.
<!-- SECTION:FINAL_SUMMARY:END -->
