---
id: TASK-214
title: >-
  API and parser fuzzing in CI: Schemathesis over every mounted operation,
  Hypothesis over untrusted-text parsers
status: Done
assignee: []
created_date: '2026-12-10T22:25:00Z'
updated_date: '2026-12-14T18:51:00Z'
labels:
  - security
  - testing
milestone: m-4
dependencies: []
references:
  - decisions/testing.md
  - decisions/security.md
priority: high
ordinal: 590000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row SEC.2b (doc-11). No generated tests exist today (no hypothesis or schemathesis in the dev group); hand-written adversarial tests cover only the webhook parsers and TASK-190's regexes. Add an in-process Schemathesis suite over every mounted operation (not_a_server_error, negative_data_rejection, ignored_auth) and Hypothesis property tests over the untrusted-text parsers (Slack command parsing, the five private_metadata decoders), derandomized in the PR job with a weekly randomized run on main that reports a failure as an issue (testing.md 'Generated tests' rule). Bound every string in the access request and sync schemas (OWASP API4:2023). Fix what the suites find when local and small; anything needing a design decision becomes a task. Starts after TASK-28.6 merges: its not_a_server_error check would otherwise fail on the known deep-nesting 500.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The Schemathesis suite runs every mounted operation in CI with no 5xx, no ignored_auth finding and no accepted negative input; its exclusions are listed with reasons
- [x] #2 Each listed parser has a Hypothesis property test that raises only its documented error
- [x] #3 Access request and sync schemas bound every string (test)
- [x] #4 The suites fit the CI budget; the run time is recorded in the notes
- [x] #5 testing.md and security.md are updated; interaction-toolkits.md lists the five decoders under Open before acceptance
- [x] #6 A weekly randomized run on main exists and reports a failure as an issue
- [x] #7 ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-10 (human, H68; SEC.2 plan, OQ3 (a), OQ4 (a) later, OQ5 (a)). Row SEC.2b; starts after TASK-28.6 merges.

**Title:** API and parser fuzzing in CI: Schemathesis over every mounted operation, Hypothesis over untrusted-text parsers

**Changes.**

1. **`app/pyproject.toml` dev group.** Add `schemathesis` and `hypothesis`, then run `uv lock`. Releases are at least 7 days old (TASK-196), and the dev group is not in the image (`Dockerfile` `--no-dev`).
2. **`tests/integration/server/test_server_api_fuzz_operations.py`.**
   - It builds the app the way the edge test does: every entry point loaded, with the fake service registry and the static authenticator.
   - It loads `from_asgi("/openapi.json", app)`.
   - Checks:
     - `not_a_server_error`, on every operation;
     - `negative_data_rejection`;
     - `ignored_auth`, on `/api/v1` operations other than the public-by-decision ingress.
   - Authenticated operations get `FAKE_USER_TOKEN` through `@schema.auth()`.
   - Excluded:
     - the webhook ingress, whose raw-body verification answers 403 for generated bodies; its own adversarial tests cover it;
     - operations that call real outbound clients; the fakes stand in for those.
   - Budget: `max_examples` comes from a registered Hypothesis profile, `fuzz-ci` (OQ3). The suite must stay inside testing.md's ten-minute CI budget, and the run time is measured at implementation.
3. **Hypothesis property tests, one file per parser**, `tests/unit/...` named by domain:
   - `integrations/slack/parser.parse` and `commands.parse_command`/`parse_flags`: any text up to Slack's 4,000-character command cap returns a result or raises `ArgumentParsingError`, and nothing else.
   - The incident `_parse_metadata` decoders (`features/incident/comms/entrypoints/slack.py:609`, `response/entrypoints/slack_roles.py:245`, `slack_show.py`/`slack_declare.py` `_parse`, `postmortem/entrypoints/slack_views.py` `read_metadata` (called at `postmortem/entrypoints/slack.py:616`)): any string up to 3,000 characters returns a dict or the documented empty value. No consolidation in this task (OQ5).
   - `GeolocateRequest` and `/geolocate/{ip}` path values: Schemathesis covers these through the API suite.
4. **Fixes for what the suites find**, in this PR when each is local and small. A finding that needs a design decision becomes a task, and the suite stays green only by fixing it, never by excluding it silently. Any exclusion is listed in the test with a reason and a task id comment, and is reviewed.
5. **Access schemas** (`packages/access/request/schemas.py`, `sync/schemas.py`): `max_length` on every string. The values are typed settings only where policy, otherwise fixed by the data's own limits (an email is at most 254). Dormant in production (OWASP API4).
6. **decisions/testing.md.** Gates: the fuzz suites run in the normal pytest job with the derandomized CI profile.
7. **decisions/security.md Checks.** Every mounted operation is fuzzed in-process with no 5xx; every untrusted-text parser has a property test.

**Size.** Mostly tests. Production LOC are the schema bounds plus small fixes, under 150. About 8-10 files, plus `uv.lock`. A dark slice, with no production behaviour change except the dormant schemas.

**ACs.**
1. The Schemathesis suite runs every mounted operation in CI with no 5xx, no `ignored_auth` finding, and no accepted negative input. Its exclusions are listed with reasons.
2. Each listed parser has a Hypothesis property test that raises only its documented error.
3. Access request and sync schemas bound every string (test).
4. The suites fit the CI budget; the run time is recorded in the notes.
5. testing.md and security.md are updated.
6. Gates pass.

---

### OQ3. Fuzz budget and cadence

- **ADR.** testing.md says "Determinism: … no ordering dependence. A flaky test is a bug with a ticket, not a retry", "CI budget ten minutes; no soft-fail".
  - **Gap:** nothing on property-based or generated tests, their seed, or a longer run.
- **Prior decisions.** dependency-scanning.md and TASK-160 (2026-12-10) set up a weekly credential-free scheduled `ci_container.yml` run on `main` as observability, not a gate. That is the precedent for a scheduled run outside the PR gate.
- **Upcoming.** None.
- **Practice.**
  - Hypothesis's built-in `ci` profile (active when `CI` is set) sets `derandomize=True` and `database=None`. Its docs suggest "quick deterministic tests on every commit" plus a longer nightly run ([Hypothesis](https://hypothesis.readthedocs.io/en/latest/reference/api.html)).
  - Schemathesis's pytest plugin follows that profile; its CLI needs `--generation-deterministic` or `--seed` ([Schemathesis CI](https://schemathesis.readthedocs.io/en/stable/guides/cicd/)).
  - ClusterFuzzLite runs a short `code-change` mode on PRs (default 600 s) and a scheduled `batch` mode ([ClusterFuzzLite](https://google.github.io/clusterfuzzlite/running-clusterfuzzlite/)).
- **Proposed ADR fix.** testing.md gains a "Generated tests" rule:
  - property-based and API fuzz tests run derandomized in the PR suite inside the budget;
  - a scheduled randomized deeper run on `main` with no credential reports a failure as an issue;
  - each found case is pinned as an explicit `@example` regression test in the fixing PR.
- **Recommendation: (a) unchanged.** The weekly run goes on the existing schedule's day, as a job in the new test workflow, not in the synced workflows.

### OQ5. The five `private_metadata` decoders

- **ADR.** interaction-toolkits.md lists "typed state in `private_metadata`", but it is **Draft**, with tickets created only on acceptance.
  - **Gap:** nothing upcoming owns the consolidation.
- **Prior decisions.** The "delete dead code in the task touching those files" rule covers dead code only; these decoders are live duplicates.
- **Practice.** No Slack page read says `private_metadata` is untrusted. Slack stores it and returns it as the app set it, so this is robustness work, not authenticity.
- **Recommendation: (a), with one addition.** SEC.2b fuzzes the five decoders as they are and adds one line to interaction-toolkits.md's "Open before acceptance": the five decoders the toolkit's typed state replaces. Refactoring in SEC.2b would break the size gate's no-refactor-with-behaviour rule.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 implementation (clone sec2b-000426, branch task-214-fuzz-suites on main 6b5fc085).
Dependencies: schemathesis 4.34.4 and hypothesis 6.170.28 in the dev group (the newest past the 7-day window; the plan's 4.35.x is newer). The lock adds 8 packages and changes no existing pin.
API suite (tests/integration/server/test_server_api_fuzz_operations.py): the app is built as the edge route probe builds it (create_app plus every entry point's register_routes). A test lifespan serves a fresh fake registry on each start (svcs closes the registry when a lifespan ends): StaticAuthenticator, a StaticAuthorizer granting the fake user webhooks.admin, and an empty InMemoryContentCatalogue. The dev bypass accepts FAKE_USER_TOKEN for get_current_user routes. Checks: not_a_server_error, negative_data_rejection, ignored_auth. 22 of 25 operations run, ingress /hook and /api/v1/hook included (no 403: unknown ids answer 404 and bad bodies 422, so no exclusion is needed). Access (off everywhere) runs in negative mode only, because its handlers build real AWS and Google clients. Excluded, listed in the test with TODO(TASK-166): GET /api/v1/access/catalog, /catalog/{platform}, /requests/{request_id}; their inputs leave no negative case.
Finding fixed: POST /api/v1/access/sync-runs accepted dry_run 0 (Pydantic lax mode) and reached the handler. The access request and sync bodies are now strict, and every string has max_length: email 254 (RFC 5321), key/slug 64, code 32, reference 128, free text 3000, inline Field values as in the webhooks schemas (dormant; OWASP API4).
Property tests (marker generated): CommandArgumentParser.parse (dict or ArgumentParsingError), parse_command/parse_flags (declared shapes; no character the input lacks), the five private_metadata decoders (four return a dict; read_metadata raises only KeyError/TypeError/ValueError, which its caller catches). A mutation check confirms the decoder test catches a dropped ValueError. Balanced JSON nesting overflows only far past Slack's 3,000-character metadata cap, so no RecursionError is reachable.
Profiles in tests/conftest.py: fuzz-ci (derandomized, 100 examples, no database; loaded by default) and fuzz-weekly (randomized, 1000). make test-generated-weekly; .github/workflows/fuzz_weekly.yml Monday 10:47 UTC on main, no cloud credential; report-failure (issues: write only) opens or comments on 'Weekly fuzz run failed'.
AC #4 budget: generated tests under fuzz-ci take about 33 s locally (API suite 29 s, property tests 3 s); full pytest tests --ignore=tests/smoke took 6 min 7 s locally (10248 passed). The weekly profile took 5 min 27 s locally, green.
Gates: ruff check . clean; mypy 28 errors in 8 files (main's baseline; tests/ is excluded from mypy; touched schemas clean); make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references, check-fake-coverage, check-runtime-imports ok; full pytest 10248 passed. zizmor not run locally (it runs on the PR).
AC #6 open: the workflow exists; its first run on main (H69, after merge: Actions > Weekly fuzz run > Run workflow) proves the run and the issue path. The task stays In Progress until the human confirms H69.

2026-12-11 CI fix (#1982 run 48685165573): POST /hook/{webhook_id} answered 503 in CI. The ingress looks ids up in DynamoDB through the legacy webhook store, which no fake replaces. Locally the devcontainer's AWS_ENDPOINT_URL_DYNAMODB (dynamodb-local) answered 404 and hid the call. Both ingress operations are now excluded, as the plan specified, with TODO(TASK-37.4). The fixture unsets AWS_ENDPOINT_URL_DYNAMODB and points AWS_ENDPOINT_URL at 127.0.0.1:9 with one attempt, so any AWS call fails the same way locally and in CI. With that pin, only the two ingress operations failed. Now 20 of 25 operations run, green with and without the devcontainer endpoint.

AC 6 verified 2026-12-11: Weekly fuzz run dispatched on main 64e79c3e (run 48818221403, job fuzz) concluded success, the randomized generated-tests step included; no 'Weekly fuzz run failed' issue exists. Closed in TASK-31.2's PR (the task file had no PR of its own after #1982).

2026-12-14 follow-up: schemathesis 4.35.0 (with pytest-env 1.9.0, the same lock as Renovate's #1998) adds a coverage probe that sends 'Accept: ;' with an otherwise valid body and counts it as negative. Nothing rejects that header before the handler, so six access write operations reached get_access_runtime_config and failed with RuntimeError. The fuzz test drops cases carrying an Accept header for ^/api/v1/access/ only, through the public filter_case hook; every other operation keeps the probe. Access operations still run their negative cases (400, 401, 405, 422 answers counted per operation). TASK-166 removes the hook with the negative mode.

Gates for the follow-up, 2026-12-14: ruff clean; mypy 28 errors in 8 files (main's baseline); pytest tests --ignore=tests/smoke 10527 passed, 8 skipped; the generated suite under fuzz-weekly 8 passed in 3 min 5 s.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Schemathesis fuzzes every mounted API operation and Hypothesis property tests cover the untrusted-text parsers, derandomized in the PR suite (fuzz-ci profile) and randomized weekly on main by fuzz_weekly.yml, which opens or updates an issue on failure. Access request and sync bodies are strict with bounded strings. testing.md, security.md and interaction-toolkits.md record the rules. Shipped in #1982 (11e9ad96); the first weekly run on main was green.
<!-- SECTION:FINAL_SUMMARY:END -->
