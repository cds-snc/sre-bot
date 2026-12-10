---
id: TASK-203
title: >-
  Content ownership: agree owners per content directory with the teams, then
  CODEOWNERS and its check
status: To Do
assignee: []
created_date: '2026-11-30T17:15:00Z'
updated_date: '2026-12-10T16:10:00Z'
labels:
  - governance
  - content
dependencies: []
references:
  - decisions/provisioned-content.md
  - decisions/organisation-content.md
priority: medium
ordinal: 561000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Owners of content directories are not defined yet and other teams must be consulted (human, 2026-11-30; moved from TASK-37.3 AC #7). decisions/provisioned-content.md asks for a CODEOWNERS entry per content directory, and no record says who agrees it. CODEOWNERS only requests a review unless the repository ruleset requires code owner review, so the agreement also decides which. Content moves to the deployment repository with TASK-170, and CODEOWNERS names this organisation's teams, so it moves with it. Single PR, not queued; before TASK-165.8, the first kind with team folders.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The owner of each folder under app/content/ is agreed with the teams concerned and recorded (review)
- [ ] #2 The agreement says whether code owner review is requested or required, and the ruleset matches (review)
- [ ] #3 A CODEOWNERS entry exists for each app/content/<owner>/ folder, and a check fails when a folder has none (check)
- [ ] #4 decisions/provisioned-content.md's tolerance for the missing CODEOWNERS is removed (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 (TASK-212): .github/CODEOWNERS exists with the CI entries (.github/, terraform/, bin/, Dockerfile, @cds-snc/internal-sre); this task adds the app/content entries and decides required vs requested review for them.
<!-- SECTION:NOTES:END -->
