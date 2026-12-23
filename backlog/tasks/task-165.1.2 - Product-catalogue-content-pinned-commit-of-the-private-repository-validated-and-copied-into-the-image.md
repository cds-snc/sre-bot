---
id: TASK-165.1.2
title: >-
  Product catalogue content: pinned commit of the private repository validated
  and copied into the image
status: To Do
assignee: []
created_date: '2026-12-23T15:19:00Z'
updated_date: '2026-12-23T15:49:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.1.1
parent_task_id: TASK-165.1
type: feature
ordinal: 666000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The main build checks out cds-snc/sre-bot-content at the commit named by a pin file in this repository, validates it and copies the product-catalog folder into the image's content root. A content change is a pull request there, then a one-line pin change here, so review, image tag, deploy and rollback stay as they are.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The main build uses exactly the pinned commit; an invalid file or an unreadable repository fails the build before an image is pushed
- [ ] #2 Pull-request builds hold no credential for the content repository and use the examples
- [ ] #3 The image tag format and the rollback are unchanged; reverting the pin restores the previous catalogue
- [ ] #4 The content repository's CI runs the app's validator at a pinned commit and is a required check there
- [ ] #5 toolchain.md records the read-only deploy key, its owner and its yearly rotation
- [ ] #6 The first real entities are reviewed and deployed, with no consumer
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Needs human steps: the content repository's ruleset and the deploy key. The pin is raised by hand at first, because a Renovate pull request in this public repository could quote private commit text. Validator errors name files and this repository's logs are public, so file names in the content repository must not be sensitive. Where CI can read a repository's own catalog-info file, it compares the copy with it, so references stay valid when Backstage takes over.

2026-12-23 (human, scope ruling): the first content is the few on-call products only. The comparison with repositories' own catalog-info files is dropped. The content repository's CI runs the validator command, which also applies Backstage's schemas.
<!-- SECTION:NOTES:END -->
