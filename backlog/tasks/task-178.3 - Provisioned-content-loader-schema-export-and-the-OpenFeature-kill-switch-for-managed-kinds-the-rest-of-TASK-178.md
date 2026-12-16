---
id: TASK-178.3
title: >-
  Provisioned content loader, schema export and the OpenFeature kill switch for
  managed kinds (the rest of TASK-178)
status: To Do
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-16T19:50:00Z'
labels:
  - content
milestone: m-7
dependencies:
  - TASK-145
  - TASK-165.4
  - TASK-167
  - TASK-178.2
references:
  - decisions/provisioned-content.md
  - decisions/organisation-content.md
parent_task_id: TASK-178
priority: medium
ordinal: 624000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. TASK-178's provisioned half: one loader for provisioned content from the agreed content root, validated at boot, with the supported schemas exported and checked in CI. Keeps TASK-178's original dependencies; the managed write path moved to TASK-178.2 (split 2026-12-16, human).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Provisioned content is loaded from the agreed content root and validated at boot; the supported schemas are exported and checked in CI
- [ ] #2 Managed export (TASK-178.2) and the provisioned loader read each other's format, with compatibility tests covering both paths
- [ ] #3 OpenFeature with the flagd provider switches each managed kind's managed source off at runtime, as managed-content.md requires; the rotation kinds' typed [oncall] managed_overrides setting becomes their flag's default and the managed-content.md tolerance is removed
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16: the runtime kill switch moved here from TASK-178's scope (human, TASK-221.4 plan v1 D2). If a later managed kind (TASK-37.8, TASK-165.9) lands first, that kind's task takes this AC instead.

2026-12-16 (TASK-178.2 decisions F2, F8, F14, human): managed kinds register through the existing register_content_kinds registrar (one registry with provisioned kinds; widen decisions/plugins.md:18's sentence), which the per-kind kill switch and a whole-kind export enumerate. TASK-178.2's export returns provisioned-content YAML files <owner>/<kind>/<scope>/<id>.yaml with kind and version, latest live items only, no server fields, for named scopes; AC #2's round-trip reads that shape. Whole-kind export across unknown scopes is this task's (capped read). OpenFeature: TASK-37.4.2.2 (doc-11 row 22.7, Lane B) also plans the first OpenFeature; whichever is planned first builds it (F12).

2026-12-16 (#2029 review): a provisioned-content loader and ContentDocument (kind, version, id) already exist on main (contracts/content/kinds.py, infrastructure/content/loader.py, register_content_kinds in server/lifespan.py); reassess AC #1 at this task's planning. TASK-178.2's export now emits that header and follows its id pattern.
<!-- SECTION:NOTES:END -->
