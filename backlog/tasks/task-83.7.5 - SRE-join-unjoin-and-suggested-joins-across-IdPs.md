---
id: TASK-83.7.5
title: SRE join, unjoin and suggested joins across IdPs
status: To Do
assignee: []
created_date: '2026-12-18T18:49:00Z'
labels:
  - identity
dependencies:
  - TASK-83.7.3
  - TASK-83.13
references:
  - decisions/people-and-accounts.md
  - decisions/cloud-portability.md
parent_task_id: TASK-83.7
priority: low
ordinal: 658000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-83.7 plan v1 P10 (approved 2026-12-18): deferred until a second IdP is trusted (TASK-83.13). With one IdP no cross-IdP suggestion can arise, and a human's second Google account is usually a privileged admin account that must not merge (roles are the union). Delivers TASK-83.7 AC #2 (suggestions from shared attributes, listed for review, never a join) and AC #7's join half (SRE join with reason, merged_into tombstone, unjoin moving back exactly what the join recorded in one atomic write, both verdicts discarded). Decides how a join is bounded against the records contract's 100 writes per atomic write (cloud-portability.md).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Suggested joins come from shared attributes across IdPs, are listed for review and never create a join (tests)
- [ ] #2 An SRE join records a reason, admin provenance and one audit event, leaves the absorbed person as a tombstone and moves its identities, accounts and homes in one atomic write within the write limit (tests)
- [ ] #3 Unjoin moves back exactly what the join recorded, restores the person and changes both people's verdict keys (tests)
<!-- AC:END -->
