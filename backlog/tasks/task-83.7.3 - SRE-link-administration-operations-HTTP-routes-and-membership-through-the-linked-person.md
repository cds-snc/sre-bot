---
id: TASK-83.7.3
title: >-
  SRE link administration: operations, HTTP routes and membership through the
  linked person
status: To Do
assignee: []
created_date: '2026-12-18T18:49:00Z'
updated_date: '2026-12-18T19:38:00Z'
labels:
  - identity
dependencies:
  - TASK-83.7.2
references:
  - decisions/people-and-accounts.md
  - decisions/authorization.md
  - decisions/errors-and-http.md
parent_task_id: TASK-83.7
priority: medium
ordinal: 656000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-83.7 plan v1 P6-P9, P11 (approved 2026-12-18), dark. People service operations: list flags, list unlinked accounts, admin link of an account (outside SSO, such as a Slack guest) to a person named by a linked Slack account or the IdP primary email (exact email_key match on one active identity) with a required reason, admin unlink, resolve a flag by keep (records the current evidence pair, clears the flag, audited people.link.keep) or remove (admin unlink). A claimed account is refused naming the holder. HTTP routes under /api/v1/people/ behind permission people.link.manage (write, privileged), errors per errors-and-http.md. The Google group-membership adapter asks by the person's active identity subjects when the actor's person is linked and not flagged, by display email otherwise; the authorizer's verdict key gains the person link, so an unlink or join changes the key on every task (AC #7 of TASK-83.7, unlink half). Audit actor is the request's actor with its person link. decisions/authorization.md records membership through the linked person and the key.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Only callers granted people.link.manage reach the routes; others get 403 and nothing is written (tests)
- [ ] #2 An admin link records admin provenance, the reason and one people.link.create audit event naming the actor; a claimed account is refused naming the holder, with nothing written (tests)
- [ ] #3 Resolving a flag keeps it (evidence pair recorded, flag cleared, people.link.keep audited) or removes it, leaving the account unlinked with a due notice (tests)
- [ ] #4 Membership for an actor linked to an active, unflagged person is asked by the person's identity subjects; after an unlink no cached verdict grants the account (tests)
- [ ] #5 decisions/authorization.md records membership through the linked person and the verdict key
- [ ] #6 Ruff, targeted tests and the make checks pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
<!-- AC:END -->
