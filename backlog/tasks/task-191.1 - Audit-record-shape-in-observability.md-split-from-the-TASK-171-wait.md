---
id: TASK-191.1
title: Audit record shape in observability.md (split from the TASK-171 wait)
status: To Do
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-07T21:17:00Z'
labels:
  - audit
  - observability
dependencies:
  - TASK-28.3
  - TASK-116.1
parent_task_id: TASK-191
priority: high
ordinal: 571000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-191 on 2026-12-07 (TASK-37.6.1 plan v2 R1/R12, human-approved), row 22.6d, one PR with TASK-122. The 2026-11-20 ruling on TASK-122 makes its AuditEvent follow TASK-191's shape; the shape does not depend on TASK-171's transport decision, the emitter catalogue does (TASK-191 remainder).

Shape (NIST SP 800-53 AU-3 what, when, where, source, outcome, identity; OCSF API Activity as a cross-check; managed-content.md adds the reason):
- actor (the actor reference from TASK-116.1; interim issuer and subject until TASK-83), action, target (kind, id, revision), outcome (applied, refused with a code, failed), occurred_at, request_id, surface, source address, optional reason (neutralised, capped by a setting).
- Never a secret, a token or a payload.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 observability.md records the audit record shape with its AU-3 mapping and the reason field (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-116.1 plan, human-approved): the actor is TASK-116.1's ActorReference, the people-and-accounts.md platform-account key (V8). OCSF mapping to record: kind user -> actor.user.type_id 1, machine -> 4 (System); issuer -> idp; subject -> uid. Decide whether display_email enters audit records (it is display only, never a key).
<!-- SECTION:NOTES:END -->
