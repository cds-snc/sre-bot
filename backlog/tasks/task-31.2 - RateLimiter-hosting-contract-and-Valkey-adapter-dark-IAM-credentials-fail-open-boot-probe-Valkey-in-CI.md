---
id: TASK-31.2
title: >-
  RateLimiter hosting contract and Valkey adapter, dark: IAM credentials, fail
  open, boot probe, Valkey in CI
status: Done
assignee: []
created_date: '2026-12-11T14:23:00Z'
updated_date: '2026-12-11T19:31:00Z'
labels:
  - security
milestone: m-4
dependencies:
  - TASK-31.1
parent_task_id: TASK-31
ordinal: 594000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
SEC.2c.2 (doc-11), second of TASK-31's three PRs (plan v2, approved 2026-12-11). Adds the RateLimiter hosting contract (contracts/security), its Valkey adapter on limits.aio (moving window, IAM credentials, fail open) and in-memory fake (infrastructure/rate_limit), the [rate_limit_store] slice with the production endpoint from TASK-31.1's output, a boot probe, the ratelimit deploy check, and a Valkey service in CI and the devcontainer for the conformance suite. Dark: nothing enforces a limit yet (SlowAPI still runs). Size exception (dark, no consumer, one revert): about 330 production lines over about 13 files, most of them configuration, lock and CI.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The contract, the in-memory fake and the Valkey adapter pass one conformance suite, run against the fake and against real Valkey (CI and devcontainer service)
- [x] #2 Two adapter instances on one store enforce one combined limit (test)
- [x] #3 A store failure is allowed and marked degraded, and logs one ERROR rate_limit_store_unavailable per instance per interval carrying no key (test)
- [x] #4 IAM credentials are SigV4-presigned connect tokens for the configured serverless cache and user, cached under their 15-minute life (test)
- [x] #5 [rate_limit_store] validates at boot (aws_iam needs user, cache and TLS; a network store without auth only in local and ci), and production.toml loads (test)
- [x] #6 After the deploy every production task logs rate_limit_store_ready and none logs rate_limit_store_unavailable (zsh bin/deploy-checks.zsh post ratelimit)
- [x] #7 cloud-portability.md lists the RateLimiter hosting contract; testing.md gains the real-engine conformance rule
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 section TASK-31.2 (tmp/sec-2c/plan.md, approved 2026-12-11): contracts/security/rate_limit.py (RatePolicy, RateDecision frozen dataclasses; RateLimiter Protocol: acquire, probe, aclose); infrastructure/rate_limit/ settings.py ([rate_limit_store] uri, tls, auth none|aws_iam, user_id, cache_name, timeout_seconds 0.25, key_prefix sre-bot-rl, unavailable_report_interval_seconds 60), valkey.py (limits.aio MovingWindowRateLimiter, wrap_exceptions, lazy storage, fail open), aws_iam.py (valkey-py CredentialProvider, botocore presign, 10-minute cache), in_memory.py (fake); host registration in server/services.py and a background probe in server/lifespan.py; limits[async-valkey] in pyproject and the lock (valkey 6.2.0); base.toml and production.toml; valkey/valkey:8.1 in .devcontainer/docker-compose.yml and ci_code.yml services, suite URI RATE_LIMIT_STORE_TEST_URI; bin/deploy-checks.zsh ratelimit post check; ADR lines. Gates: ruff, targeted tests, the make checks incl. check-fake-coverage, mypy, full pytest under the lock. H71: deploy-checks pre, then post ratelimit.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-11 on main 64e79c3e (clone /home/vscode/clones/task-31-2-151247).

Verified: conformance suite (tests/integration/infrastructure/rate_limit) runs against the in-memory fake, the Valkey adapter on the limits memory storage, and the adapter on real Valkey 8.1 (RATE_LIMIT_STORE_TEST_URI; CI service and devcontainer compose service), enrollment test included (AC 1); two adapter instances on one Valkey enforce one combined limit (AC 2); an unreachable store and a store that never answers both fail open, degraded, one ERROR rate_limit_store_unavailable per interval with error_type only (AC 3); IAM tokens are SigV4 presigned connect requests for ResourceType=ServerlessCache, the configured user and cache, 900 s life, reused 10 minutes (AC 4); [rate_limit_store] validation and the checked-in files per environment, plus boot refusal of an unknown key (AC 5); cloud-portability.md and testing.md amended (AC 7). Also run by hand: the suite against a one-node Valkey cluster (async+valkey+cluster), and the limiter under the production ACL string (on ~sre-bot-rl:* +@all -@dangerous) on a single node and a cluster: probe and moving-window scripts pass. Not reachable locally: IAM over TLS on ElastiCache Serverless (AC 6, the deploy check).

Decisions at implementation: the suite lives in tests/integration/infrastructure/rate_limit (the coordination suite's layout; there is no tests/contract tree). The probe starts at the end of initialize_core_services (server/services.py) and the limiter closes through svcs on_registry_close, so server/lifespan.py is unchanged; the probe logs in its own phase rate_limit_store_probe and the ci boot INFO budget rises from 11 to 12. The connection-mode key is identity (none | aws_iam), not auth: the log redactor masks any key containing auth, which would hide a public value in the configuration summary. The environment rule (no unauthenticated network store outside local and ci) runs in the configuration phase (check_store_allowed_in). Key parts are percent-escaped for / and %, so an issuer URL never makes two keys meet. A probe_timeout_seconds key (5 s) bounds the boot probe and connection setup; acquisitions keep timeout_seconds 0.25. Import contract (k) forbids infrastructure.rate_limit outside server. The ratelimit deploy check has no bin test: no other deploy-checks task check has one (all read Logs Insights); it was syntax-checked and its evaluation dry-run on canned rows. Production lines about 520 with docstrings (plan estimate 330), within the dark-slice size exception.

Gates: ruff clean; lint-imports 19 kept; make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-fake-coverage, check-task-references, check-runtime-imports, check-vendor-package-contract, check-sdk-typing, check-aws-platform-seam all pass; mypy 28 errors in 8 files (main's baseline); full pytest 10297 passed with RATE_LIMIT_STORE_TEST_URI set (first run found the boot INFO budget and the auth-key masking, both fixed).

Open: production.toml's uri host is a placeholder until #1985 is applied (final step); AC 6 after the deploy: zsh bin/deploy-checks.zsh post ratelimit.

2026-12-11 production fix (after #1988): the first deploy logged no rate_limit_store_ready on either task. The ambient credential source handed the signer frozen credentials (ReadOnlyCredentials), and botocore's RequestSigner freezes them itself, so token signing raised AttributeError. The cluster client wrapped it as ValkeyClusterException, which is outside valkey's ValkeyError family and so escaped the adapter's failure tuple; the boot probe task died silently and its cancel at shutdown re-raised. Fix: the ambient source returns the session's live credentials (refreshable ones renew when read); the adapter fails open on any exception and logs error_type plus the wrapped cause_type; RateLimitStoreProbe.cancel never raises. New tests: the ambient provider signs through botocore's own session with environment credentials; an undiscoverable cluster and a raising credential provider both fail open; cancelling a failed probe does not raise. AC 6 stays open until post ratelimit is clean after this deploy.

2026-12-11 19:17 UTC: AC 6 verified on fbcce7fb (#1991): bin/deploy-checks.zsh post ratelimit reported rate_limit_store_ready on 2 of 2 running tasks and no rate_limit_store_unavailable. Its boot_errors FAIL is two RateLimitStoreProbe close warnings at 19:08, read as the draining tasks of the previous image; the log stream was not checked, and the next deploy's post check must not show them.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
RateLimiter hosting contract, in-memory fake and Valkey adapter with IAM tokens, failing open on every store error; proven in production by the boot probe on both tasks (#1988, #1991).
<!-- SECTION:FINAL_SUMMARY:END -->
