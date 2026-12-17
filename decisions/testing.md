---
status: Accepted
date: 2026-07-06
applies: target
scope: Test layers, doubles, substitution, and gates.
---

# Testing

## Context

The suite lives at `app/tests/` (~320 files) with `unit/`, `integration/`, `smoke/` layers plus legacy trees; a second root-level `tests/architecture/` exists outside CI. The old record's core was strong; its unbuilt mechanisms (marker enforcement, provider clearing, coverage gate) made it aspirational.

## Decision

**One tree:** `app/tests/`. The root-level architecture test moves into it (import-linter supersedes most of it anyway — [toolchain.md](toolchain.md)).

**Three layers:**

- **Unit** (<50 ms): pure logic, Protocol fakes, no I/O. The bulk of the pyramid.
- **Integration** (<500 ms): components wired together with in-memory fakes for out-of-process deps ([cloud-portability.md](cloud-portability.md) fakes double here); HTTP via `httpx.AsyncClient` + `ASGITransport` against the real app with `dependency_overrides`. `moto` is the sanctioned in-process substitute for `boto3` calls that need real server-side semantics a stub can't reproduce (`ConditionExpression`, GSI queries, TTL); DynamoDB-Local remains permitted as a heavier alternative for store-semantics tests, marked `slow`. A hosting adapter on a network engine with no in-process substitute runs its conformance suite against the real engine as well as against the fake: CI starts the engine as a service container and the devcontainer as a compose service, and the suite reads its address from one environment name, skipping those cases where it is unset (the `RateLimiter` suite on Valkey, `RATE_LIMIT_STORE_TEST_URI`).
- **Smoke:** on-demand against real backends; never in the PR gate.

**Doubles, in preference order:** Protocol-conformant fake → stub → `MagicMock` (last resort, never for the subject under test). Mock at the Protocol seam, not the SDK — the SDK is reached only through the concrete adapter, unit-tested separately with `moto` (`boto3`) or `respx`/`pytest-httpx` (`httpx`) at that adapter's seam when a Protocol fake can't stand in.

**Substitution:** plugins get core services from the service registry, so tests register fakes against the same `contracts/` Protocols there ([plugin-architecture.md](plugin-architecture.md)). For registry-resolved services (records, coordination) the `service_registry` fixture builds a registry with the in-memory fakes (`tests/fixtures/service_registry.py`), and an HTTP-level test registers its fake after startup. Until the rest of the code resolves through the registry: routes → `app.dependency_overrides`; direct-call consumers of provider functions → the clear-all autouse fixture + monkeypatch ([dependency-injection.md](dependency-injection.md)). Global env comes from per-test `monkeypatch.setenv`, not a pyproject env block that silently configures everything.

**Seams during the legacy migration.** Two zones, both on the freeze-baseline ratchet ([migration.md](migration.md) rule 3). *Strict:* a test whose subject is under `features/` or `capabilities/` substitutes through a Protocol fake (service registry, `dependency_overrides`, or a provider function for its direct-call consumers) and never patches another target inside `features/`, `capabilities/` or `modules/`. *Legacy pins* (`tests/integration/legacy_surface/`): assertions follow the pin contract ([migration.md](migration.md) recipe step 2); fakes sit at external edges where reachable, and where the legacy code leaves no reachable edge a pin may patch an internal legacy function only through a named fixture in `legacy_surface/conftest.py` that names its owning rebuild task. Those patch targets form a seam baseline that only shrinks, except that a pin task adds the seam its approved plan names ([migration.md](migration.md) rule 3): the rebuild PR rewires the fixture to the target's fake and removes the entry. An ASGI pin builds the production app with `create_app()` without running the lifespan (TestClient not entered as a context manager; httpx `ASGITransport` is equivalent), mounts plugin routes through the plugin manager's `register_routes` as the edge route probe does, and sets the `app.state` it needs itself, each in a named harness step the cutover rewires; only tests whose subject is startup boot the lifespan (`app_with_lifespan`) ([FastAPI testing events](https://fastapi.tiangolo.com/advanced/testing-events/)). A tangle that blocks a seam is resolved by moving the pure logic out early ([migration.md](migration.md) rule 5), never by a deeper patch. Rationale: rules applied to the whole legacy tree at once only flag it; a shrinking baseline keeps new code strict and measures what is left ([fitness-function ratchets](https://developertoolkit.ai/en/workflows/test/fitness-functions/)).

**Scripts at a command-line boundary.** A shell script that calls a CLI (`aws`, `gh`, `curl`) is tested as an integration test under `app/tests/integration/bin/`: it runs for real with stub executables first on PATH that answer from scripted data and record their calls. Such a test may exceed the integration budget; it runs the script once per module where it can. A script whose output may reach a public log is tested with a canary value that must not appear in it.

**Determinism:** no real time (freezegun is the blessed tool), no network, no ordering dependence. A flaky test is a bug with a ticket, not a retry.

**No deployment's configuration in a test.** A test holds for any organisation's files ([cloud-portability.md](cloud-portability.md)): it reads no deployment's configuration file (`app/config/production.toml`; directly, through the loader, a glob or copy of `app/config`, or a boot with `ENVIRONMENT=production`) and pins no deployment's values (counts, ids, team or tenant ids, model names, channels, modes, table names a deployment chooses). A configuration rule is tested through the slice's keyword arguments, a file the test writes to `tmp_path`, or the repository's own development files (`base.toml`, `ci.toml`, `local.toml`); a tooling test that needs a deployment's file shape uses a fixture under `app/tests/`. A deployment's file is validated by the deploy configuration check ([plugins.md](plugins.md)) and by boot, never by a test; a change that only edits it carries no test change. Rationale: a test's result depends only on its declared inputs ([Bazel test encyclopedia](https://bazel.build/reference/test-encyclopedia)); deploy configuration is checked as its own pipeline step ([Django `check --deploy`](https://docs.djangoproject.com/en/6.0/topics/checks/)).

**Generated tests:** property-based (Hypothesis) and API fuzz (Schemathesis) tests carry the `generated` marker. In the PR suite they run derandomized under the `fuzz-ci` profile that `tests/conftest.py` loads, so every run draws the same cases and stays inside the CI budget. The weekly `fuzz_weekly.yml` job runs the same tests on `main` randomized under `fuzz-weekly`, with a deeper budget and no cloud credential; its failure opens an issue. The change that fixes a found case pins it as an explicit `@example`. Neither profile keeps an example database. Rationale: Hypothesis's own CI guidance is quick deterministic runs on every commit and a longer run on a schedule ([Hypothesis settings](https://hypothesis.readthedocs.io/en/latest/reference/api.html)); ClusterFuzzLite splits a short PR mode from a scheduled batch mode the same way ([ClusterFuzzLite](https://google.github.io/clusterfuzzlite/running-clusterfuzzlite/)).

**Gates:** `--strict-markers` with `unit/integration/smoke/slow/legacy/generated` registered; the generated tests run in the normal pytest job under the derandomized profile; coverage with `fail_under` at the current measured value, ratcheting up — never down; CI budget ten minutes; no soft-fail.

## Consequences

- The Protocol-fake investment pays twice (portability proof + fast tests).
- The `fail_under` ratchet makes 80% a floor that rises rather than a decorative target.

## Checks

- `pyproject`: `--strict-markers` in addopts; all markers registered; `fail_under` set.
- No root-level `tests/` tree outside `app/tests/`.
- The autouse provider-clearing fixture exists in the root `conftest.py`.
- Generated tests: the root `conftest.py` registers `fuzz-ci` (derandomized, loaded by default) and `fuzz-weekly`; `fuzz_weekly.yml` runs `make test-generated-weekly` on `main` and opens or updates an issue when it fails.
- The root `conftest.py` installs a session audit hook ([PEP 578](https://peps.python.org/pep-0578/)) that fails any test opening `app/config/production.toml`, as pytest-socket fails a socket ([pytest-socket](https://github.com/miketheman/pytest-socket)); a unit test proves it refuses that file and lets a `tmp_path` one through.
- `make check-test-seams` (TASK-187, blocking in CI): no net-new strict-zone patch of a `features/`, `capabilities/` or `modules/` internal (provider and settings getters excepted until the service registry replaces them; an unresolvable target fails closed); no such patch inline in a pin test or outside an owned conftest fixture; every seam entry carries its fixture's owner. Both baselines only shrink, except a pin task adding the seam its plan names ([migration.md](migration.md) rule 3). A move PR re-keys its own entries: same count, renamed paths, stated in the PR body (`python -m bin.check_test_seams --print-entries` shows the current keys).

## Migration

Ticket: toolchain convergence (gates land with [toolchain.md](toolchain.md)'s CI work). Tolerated until closed: the root-level `tests/architecture/` tree, unregistered `slow` marker, no `--strict-markers`, no `fail_under`, cache clearing for providers not yet on [dependency-injection.md](dependency-injection.md)'s registry, static AWS credentials (`static_aws_credentials`) for tests that boot the real lifespan until TASK-149, `respx`/`pytest-httpx` named above but not yet added as dependencies (the first adapter test that needs one adds it).

**Changes:**
- 2026-12-17: scripts at a command-line boundary are integration tests with stub executables on PATH, with a canary where output may reach a public log (TASK-164, human).
- 2026-09-24: tests substitute core services by registering fakes against `contracts/` Protocols in the service registry.
- 2026-10-14: the `service_registry` fixture registers the in-memory records and coordination fakes (TASK-109).
- 2026-11-06: seams during the legacy migration: strict zone for tests of `features/` and `capabilities/`, legacy pins patch internal seams only through named conftest fixtures on a shrinking baseline; guard in TASK-187 (TASK-36.1.2 OQ6, human).
- 2026-11-06: the test-seam guard's Checks line: blocking, fail-closed, owner-checked seams; a pin task adds its named seam (migration.md rule 3 exception); a move PR re-keys its own entries, same count, stated in the PR (TASK-187 OQ1, OQ2, human).
- 2026-11-20: ASGI pins build `create_app()` without the lifespan, mount plugin routes through `register_routes` and set `app.state` in named harness steps (TASK-36.2 OQ3, human).
- 2026-12-11: tests read no deployment's configuration file and pin no deployment's values ([cloud-portability.md](cloud-portability.md)); a session audit hook in the root conftest enforces it; the deployment's file is validated by `make check-deploy-configuration` (human).
- 2026-12-11: generated tests: derandomized in the PR suite, randomized weekly on `main` with an issue on failure, found cases pinned as `@example`; the `generated` marker (TASK-214, SEC.2 OQ3, human).
- 2026-12-11: a hosting adapter on a network engine runs its conformance suite against the real engine in CI and the devcontainer (service container) as well as against the fake; Valkey for `RateLimiter` first (TASK-31.2, SEC.2c OQ-B, human).
