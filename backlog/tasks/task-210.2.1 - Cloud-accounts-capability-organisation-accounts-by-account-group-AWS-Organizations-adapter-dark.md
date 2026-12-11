---
id: TASK-210.2.1
title: >-
  Cloud accounts capability: organisation accounts by account group, AWS
  Organizations adapter (dark)
status: Done
assignee: []
created_date: '2026-12-11T14:33:00Z'
updated_date: '2026-12-11T15:19:00Z'
labels:
  - webhooks
  - security
  - aws
dependencies: []
parent_task_id: TASK-210.2
priority: medium
ordinal: 593000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0g.1 (TASK-210.2 plan v2, D1-D3). A new capability, capabilities/cloud_accounts, answers which ACTIVE accounts of the organisation sit under a set of account groups (AWS organisational units; an Azure management group or a GCP folder in another binding) and outside a set of excluded groups. Vendor-neutral api.py Protocol with an in-memory fake (cloud-portability.md contract 4); the AWS Organizations adapter inside the capability, through the organisations role; a no-op answering is_available() false when no organisations role is configured (plugin-architecture.md). Dark: no consumer until TASK-210.2.2.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 api.py exposes CloudAccounts (is_available, active_accounts(included, excluded)); the walk returns ACTIVE accounts under each included group and every group beneath it, an excluded group removes its whole subtree, and a read past the configured bound is an error, never a truncated success (tests)
- [x] #2 The AWS Organizations adapter lists groups and accounts by parent through the organisations role, paginated, with SDK errors classified into OperationResult (tests against a stub client)
- [x] #3 Without an organisations role the provider resolves to the unconfigured adapter: is_available() false and CLOUD_ACCOUNTS_UNAVAILABLE on every read (tests)
- [x] #4 The in-memory fake and the AWS adapter pass one conformance suite; make check-fake-coverage, check-import-contracts (the adapter is imported only inside the capability), check-package-shape and check-settings-key-ownership pass
- [x] #5 TASK-88 records that Organizations reads are promoted to this capability, and the capability has no consumer yet (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (TASK-210.2 plan v2, approved 2026-12-11).
1. Tests first: domain walk (recursion, excluded subtree wins, ACTIVE only, bounds), adapter against a stub client (pagination, ClientError classification), unconfigured adapter, provider selection by the organisations role, a conformance suite run by the fake and the adapter with an enrollment test.
2. capabilities/cloud_accounts/: api.py (Protocol CloudAccounts, get_cloud_accounts), domain.py (the walk as pure functions over two listers), settings.py ([cloud_accounts] max_groups, max_accounts), adapters/aws_organizations.py (types_boto3_organizations client through integrations.aws get_aws_client with the organisations role), adapters/unconfigured.py, adapters/in_memory.py, providers.py (lru singleton), plugin.py (register_requirements, none).
3. ErrorCode CLOUD_ACCOUNTS_UNAVAILABLE in contracts/operations/codes.py.
4. pyproject.toml: entry point, protected-plugins, a protected contract for the adapters module; base.toml [cloud_accounts] defaults.
5. Note on TASK-88. Dark; a sync API, called only from jobs (boto3 is blocking).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 implementation. AC1: api.py CloudAccounts and MemberAccount; domain.collect_active_accounts walks breadth first, reads a group once, an excluded subtree is never read, ACTIVE only, past max_groups or max_accounts CLOUD_ACCOUNTS_LIMIT_EXCEEDED, a lister failure returned with its status (test_cloud_accounts_group_walk_collect.py). AC2: AwsOrganizationsAccounts over the list_accounts_for_parent and list_organizational_units_for_parent paginators; denied UNAUTHORIZED, throttled TRANSIENT_ERROR, network TRANSIENT_ERROR, unclassified service error PERMANENT_ERROR, never raising (test_cloud_accounts_aws_organizations_read.py, botocore Stubber). AC3: no organisations role, or no AWS tenant at all, selects UnconfiguredCloudAccounts and builds no client (test_cloud_accounts_provider_select.py; the no-tenant case was a real bug mypy found). AC4: one conformance suite over the AWS adapter, the fake and the unconfigured source with the enrolment tests; import contract (t) cloud-accounts-adapters-inside, layer below webhooks in (r), internals forbidden in (s); make check-fake-coverage, check-import-contracts, check-package-shape (baseline entry capabilities/cloud_accounts:readme-consumers until TASK-210.2.2), check-settings-key-ownership, check-test-seams, check-task-references OK. AC5: note on TASK-88; no consumer. Other: [cloud_accounts] in base.toml, plugin enabled under [plugins.shared]; the lifespan plugin list and the audit shared-table test updated for the new shared key. Gates: ruff clean; mypy 28 errors in 8 untouched files (baseline); pytest: see the next note.

Full gates 2026-12-11: mypy . 28 errors in 8 untouched files (baseline; the first run's 29th was the no-tenant bug, fixed); pytest tests --ignore=tests/smoke 10247 passed. Done in the closing commands; no change notice (dark).

2026-12-11 Copilot review on #1986 (6 threads, all real, fixed on the branch): the settings test constructs the slice through its normal path; each lister is asked for at most one item more than the remaining budget, so paging stops once the bound is passed; transient errors keep the shared AWS retry hint; the client is built per read, so a refused or failed role assumption is a classified result and assumed credentials never outlive one read (a long-lived client would have expired after an hour); the host configuration phase validates [cloud_accounts] at boot (test_lifespan_vendor_slice_validation.py). Gates after the fixes: ruff clean, six make checks OK, mypy 28 errors in 8 untouched files, pytest 10253 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
New capability capabilities/cloud_accounts: active accounts under included account groups and outside excluded ones (AWS organisational units today), bounded reads that fail whole, AWS Organizations adapter through the organisations role, unconfigured no-op, in-memory fake and conformance suite; import contract (t); dark, no consumer until TASK-210.2.2. Gates: mypy baseline 28 in 8, pytest 10247 passed.
<!-- SECTION:FINAL_SUMMARY:END -->
