---
id: TASK-131.2.1
title: >-
  Directory membership adapter, verdict lifetime, active status and IdP-outage
  grace (dark)
status: Done
assignee: []
created_date: '2026-12-09T20:11:00Z'
updated_date: '2026-12-09T21:16:00Z'
labels:
  - security
  - authorization
  - phase-4
dependencies:
  - TASK-131.1
parent_task_id: TASK-131.2
priority: high
ordinal: 584000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.6g.1 (TASK-131.2 plan v2, human-approved 2026-12-09, Q1-Q7 and Q4b). Dark: production configures no role with groups, so the adapter is never built there.

Scope:
- server/security/directory_membership.py: the Google Directory adapter behind the GroupMembership port. The identity is the IdP-asserted email (interim until TASK-83); an inactive or unknown identity is not a member; groups tried in order, stopping at the first yes (members.hasMember by the group's unique id).
- HostAuthorizer keeps verdicts per (identity, role) in memory, bounded: a yes for decision_lifetime_seconds, a no for denied_lifetime_seconds; a privileged permission always re-checks; once a verdict lapses and the IdP fails, writes and privileged permissions answer 503 and a read permission keeps a cached yes for outage_grace_seconds (source grace), with one ERROR alert per role per window.
- [authorization] settings in seconds: decision_lifetime_seconds, denied_lifetime_seconds, outage_grace_seconds, verdict_cache_max_entries.
- Boot: the adapter is built only when a role lists groups; such a group must name the Google tenant by its primary domain (the delegated user's domain) or boot stops naming the role.
- ADRs: authorization.md (tenant = primary domain, group_id = unique id, per-task bounded cache, denied lifetime, grace source, active status, the 8 h ceiling on bearer routes, tolerated email identity) and configuration.md (the Google customer id stays non-public; "the id or address of a group").
Production: none (dark). Revert: one revert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A permission check asks the Directory only for the groups of the role that permission needs, stops at the first yes, and reuses the (identity, role) answer within its lifetime (tests with a fake Directory)
- [x] #2 A privileged permission always re-checks; with the Directory failing after a lapse, writes and privileged permissions are refused (503) and a read keeps a cached yes only within the grace, logged with source grace and one ERROR alert per role per window (tests)
- [x] #3 An identity without an email, unknown to the Directory or suspended is not a member; a Google group whose tenant is not the configured tenant's domain stops boot (tests)
- [x] #4 The interim email identity is recorded as tolerated in authorization.md until TASK-83, with the ADR amendments of the approved plan (review)
- [x] #5 ruff, mypy, pytest and the make checks pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-09 (TASK-131.2 plan v2, Q1-Q7 and Q4b as recommended).

1. Tests first (fail, then pass):
   - tests/unit/server/security/test_server_security_directory_membership_check.py: a fake DirectoryProvider (get_user, check_membership). No email -> False with no call; unknown (NOT_FOUND) or suspended identity -> False with no hasMember; first group yes stops; a group NOT_FOUND counts as no; a transient read -> TRANSIENT_ERROR; an unexpected exception -> an error, never a grant.
   - tests/unit/server/security/test_server_security_authorizer_lifetime.py: InMemoryGroupMembership + a movable clock. Yes reused within decision_lifetime_seconds (source cached, expires_at = decided_at + lifetime), asked again after; no reused for denied_lifetime_seconds only; privileged always asks; only the needed role's groups asked; outage after a lapse: write 503, read within grace granted (source grace), past grace 503; one ERROR authorization_membership_unavailable per role per grace window; bound evicts the oldest.
   - tests/unit/server/security/test_server_security_permissions_initialize.py: no role with groups -> no adapter; a Google group whose tenant is not the delegated user's domain, or no Google tenant entry, stops boot naming the role.
   - settings test: the four keys, defaults and bounds.
2. server/security/directory_membership.py: DirectoryGroupMembership(provider, tenant_domain) over infrastructure.directory DirectoryProvider (get_user then check_membership by group_id), calls through asyncio.to_thread.
3. server/security/authorizer.py: DecisionLifetime (frozen dataclass from the settings) and a bounded VerdictCache (OrderedDict) per (identity, role); action and privileged read; source checked | cached | grace with real expires_at; the alert.
4. server/security/settings.py + config/base.toml: decision_lifetime_seconds 900 (300-3600), denied_lifetime_seconds 60 (1-300), outage_grace_seconds 900 (0-900), verdict_cache_max_entries 10000 (>=1).
5. server/security/permissions.py: builds the adapter only when a role lists groups; tenant check; the TODO(TASK-131.2) goes.
6. ADRs: authorization.md and configuration.md per the approved plan; Changes lines.
Size: ~250 production LOC, 5 production files + 2 ADRs; one subsystem (server/security). Dark.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09 implemented (TDD, plan as approved):
- server/security/directory_membership.py: DirectoryGroupMembership (get_user, then check_membership by group id, in worker threads; no email, NOT_FOUND or suspended -> not a member; a group NOT_FOUND counts as no; any failed or unexpected read -> TRANSIENT_ERROR) and directory_membership_for (built only when a role lists groups; a Google group whose tenant is not the delegated user's domain, or no Google tenant, raises TenantMismatchError naming the role).
- server/security/authorizer.py: DecisionLifetime; verdicts per (actor identity, role) in a bounded OrderedDict; yes for granted_seconds, no for denied_seconds; privileged always asks; after a lapse a failed read refuses writes and privileged permissions (503) and keeps a cached yes for a read permission until expires_at + grace (source grace); one ERROR authorization_membership_unavailable per role per grace window; decisions log source checked|cached|grace and the real expires_at.
- server/security/settings.py + config/base.toml: decision_lifetime_seconds 900 (300-3600), denied_lifetime_seconds 60 (1-300), outage_grace_seconds 900 (0-900), verdict_cache_max_entries 10000; GroupEntry tenant/group_id descriptions.
- server/security/permissions.py: builds the membership and the lifetime from the slice; the TODO(TASK-131.2) is gone; authorization_membership_configured logged at DEBUG (the boot INFO budget).
- decisions/authorization.md and configuration.md amended (Changes 2026-12-09).
Tests: test_server_security_directory_membership_check.py (new), test_server_security_authorizer_lifetime.py (new), settings and require tests extended, the permissions collect test builds real settings.
Gates (cd app, flock, sequential): ruff check and format clean; make check-import-contracts (19 kept), check-settings-key-ownership, check-package-shape (2 baselined), check-test-seams, check-task-references OK. mypy first run 30 errors: 2 new in directory_membership.py (_unreadable argument type), fixed with a type parameter; rerun 28 errors in 8 untouched files (the baseline). pytest first run 1 failed (boot INFO budget: the new INFO event), moved to DEBUG; rerun 9797 passed.
Production: none (no role with groups in production). No change notice (dark).

2026-12-09 Copilot review of #1963, three fail-closed fixes (TDD, failing first): an identity whose active status the Directory does not state is unreadable (transient error, no group asked), and the Google provider maps a non-boolean suspended to unknown; a hasMember answer without a boolean isMember is DIRECTORY_MEMBERSHIP_PAYLOAD_INVALID, not a coerced yes or no; a denial from role verdicts keeps their source and the earliest expiry in the authorization_decision event (one existing test had asserted the old expiry of now). authorization.md records both rules. Targeted tests: 371 passed.

2026-12-09 gates after the Copilot fixes: ruff clean; check-import-contracts, settings-key-ownership, package-shape, test-seams and task-references OK; mypy Found 28 errors in 8 files (baseline, untouched legacy files); pytest 9805 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Directory membership adapter (active identity, hasMember by group id), per-(caller, role) verdict lifetimes, privileged re-check, IdP-outage grace with an alert, boot tenant check; dark (no role with groups in production).
<!-- SECTION:FINAL_SUMMARY:END -->
