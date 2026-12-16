---
id: TASK-178.3
title: >-
  Provisioned content loader, schema export and the OpenFeature kill switch for
  managed kinds (the rest of TASK-178)
status: To Do
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-16T17:27:00Z'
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
<!-- SECTION:NOTES:END -->
