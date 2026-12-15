---
id: TASK-145.11.2
title: >-
  Draft rules leave core's Google Docs adapter: a neutral block body and a
  template profile
status: To Do
assignee: []
created_date: '2026-12-15T14:14:00Z'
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
- [ ] #1 core/adapters/google_docs.py holds none of the moved rule names: body rendering, PR linking, banner and title text, the doubled-value fix and the template profile live in postmortem/domain.py
- [ ] #2 IncidentReport.write_draft_copy takes a neutral block body and a ReportTemplateProfile; the in-memory fake and the parity suite follow
- [ ] #3 Every expected request list in the section-writer tests is unchanged: the draft copy's content does not change
- [ ] #4 make check-package-shape passes with no new baseline entry; ruff, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->
