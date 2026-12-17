---
id: TASK-83.5
title: >-
  Import Google Directory users as people with Google identities, using a
  scheduled, read-only job
status: To Do
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T17:53:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
  - TASK-119
  - TASK-64
references:
  - decisions/people-and-accounts.md
  - app/infrastructure/directory/provider.py
  - decisions/observability.md
  - https://github.com/cds-snc/sre-bot/issues/1629
parent_task_id: TASK-83
priority: medium
ordinal: 172000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Google is the trusted IdP today (decisions/people-and-accounts.md, Accepted 2026-09-25), so people are created from it. This job creates and refreshes a person for each Google identity, so later steps have people to link accounts to. The same job shape is reused for Entra when Entra becomes a trusted IdP (TASK-83.13).

It reads Google through the directory capability (app/capabilities/directory/api.py, moved by TASK-119) and writes only to the people table. The job is owned by the people capability. It registers through the register_background_jobs hookspec as a Tier-2 job with its schedule and lease TTL in the capability's settings slice, and takes its lease from the coordination contract (decisions/reliability.md).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each active Directory user becomes one person with a google identity keyed by (google, customer id, Directory user id), with idp provenance; the OIDC sub and the email are never used as the key
- [ ] #2 Re-running the job creates no duplicates; a renamed user (changed primaryEmail) keeps the same person and identity, with updated attributes
- [ ] #3 A suspended or deleted Directory user marks its person inactive without deleting it, and a later user given the same email becomes a new person
- [ ] #4 The job makes no writes to Google, runs behind a setting that defaults to off, and logs counts without personal data
- [ ] #5 The job registers through the register_background_jobs hookspec from app/capabilities/people/ as a Tier-2 job with a lease; its body is idempotent when run twice
- [ ] #6 Full test suite, ruff and mypy pass
- [ ] #7 The job runs hourly by default, with the interval set in the people capability's settings slice
- [ ] #8 Directory users in the organisational units configuration marks as non-human (shared mailboxes, the bot's delegated user) never become people, and the import reads only the profile attributes people-and-accounts.md names (display name, email, manager) (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25 human decision: the import runs hourly by default, and the interval is configurable in the capability's settings slice. A run costs users ÷ 500 Directory list calls. Suspensions still take effect through authorization.md's 15-minute re-check, not through the import. The on-demand trigger and the per-change import are TASK-83.15, so this foundation slice doesn't wait for the authorization policy.

2026-12-17 (TASK-83.4 plan v1, human-approved): 83.4 ships create_person(caller, identity, profile) (person item + identity claim + idp link, one atomic write), person_for_identity and get_person. This task adds deactivation (status inactive, inactive_since if 83.17 needs it), the profile refresh, the manager attribute (decide: the Directory value is another person's email; store it or resolve it to a person id), the per-tenant identity query (claim partition identity#<idp>#<tenant>) and the job's machine actor for AuditCaller(surface job).

2026-12-17 (TASK-119): app/infrastructure/directory/ moved to app/capabilities/directory/. Import DirectoryProvider, the domain types and get_directory_provider() from capabilities.directory.api; the settings class is capabilities.directory.settings ([directory] and DIRECTORY__ unchanged); the Google adapter is capabilities/directory/adapters/google.py and the fake adapters/in_memory.py (InMemoryDirectoryProvider).

TASK-64 is Done (TASK-64.1 and 64.2): register the import through register_background_jobs with a lease_ttl. The directory capability is in the bottom capability layer, so capabilities.people may import capabilities.directory.api (contract r); the user fields the import needs (customer id, org unit, archived, manager) are added to its domain types and Google mapping in this task.
<!-- SECTION:NOTES:END -->
