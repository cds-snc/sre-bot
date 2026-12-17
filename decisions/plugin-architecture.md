---
status: Accepted
date: 2026-09-24
applies: target
scope: The app's layers (host, contracts, features, capabilities, infrastructure, integrations), what each holds and what each may import.
---

# Plugin Architecture

## Context

The former three-tier model (`packages/`, `infrastructure/`, `integrations/`) sorted code by one question: how close is it to a vendor? That put three different kinds of code in `app/infrastructure/`:
- hosting adapters: `records`, `coordination`, logging setup;
- framework services that features plug into: `plugins`, `i18n`, `security`, `events`, `audit`, and the planned `approvals` engine ([approvals.md](approvals.md));
- workplace systems: `directory`, `drive`, `spreadsheets` ([workplace-systems.md](workplace-systems.md)).

A draft capability-packages record added a shared business layer inside `packages/`, but its tests required organization policy, which excluded a generic engine such as approvals. So a domain-agnostic engine that features extend had no home.

The app is a platform: other teams add features to it, today in this repository. They need a small, stable surface to build on. Hosting has to become portable across clouds, and features must not see which cloud they run on.

Established practice separates these concerns:
- Backstage's backend has a plugin API package (interfaces and extension points, no implementations), default implementations that only the deployment wires in, and plugins that never import each other's implementations. Its shared engines (permissions, notifications, scaffolder) are plugins that take strategies through extension points ([architecture](https://backstage.io/docs/backend-system/architecture/index), [extension points](https://backstage.io/docs/backend-system/architecture/extension-points)).
- An interface shared by many consumers belongs in a neutral package that both the consumer and the implementation depend on ([Separated Interface](https://martinfowler.com/eaaCatalog/separatedInterface.html)).

Current state:
- Features import `infrastructure` Protocols and provider functions directly ([dependency-injection.md](dependency-injection.md)). `contracts.operations` (`OperationResult`, `OperationStatus`, `ErrorCode`) is the only shared kernel so far.
- Plugins are declared by `pyproject.toml` entry points and loaded at startup ([plugins.md](plugins.md)). No module path or class name is stored as data, so moving a package changes imports only.
- Legacy `modules/`, `jobs/` and `api/` import `packages/`, mostly `packages/aws_platform`.
- [feature-packages.md](feature-packages.md) defines a package shape, but nothing enforces it, and the legacy modules predate it. `modules/sre/` and `modules/aws/` became grab-bags, and `modules/incident/` is built around Google Workspace resources rather than around the incident itself.

## Decision

**Six layers under `app/`. Each may import only what its row allows.**

| Layer | Holds | May import |
| --- | --- | --- |
| `server/` | The host: composition root, lifespan, plugin manager, transport runtimes (Bolt), and the framework services' implementations (i18n, auth, logging setup) | everything except a plugin's own modules: the host reaches a plugin only through its entry point and the hookspecs, so a disabled plugin is never imported ([plugins.md](plugins.md)) |
| `features/` | Business feature plugins | `contracts`, capabilities' `api.py`; its `adapters/` may import `integrations` |
| `capabilities/` | Engines and shared business capabilities (approvals, notifications, audit trail, people and accounts, workplace systems, AI writing, on-call) | `contracts`, lower capabilities' `api.py`; its `adapters/` may import `integrations` |
| `infrastructure/` | Hosting implementations of `contracts` Protocols | `contracts`, `integrations` |
| `integrations/` | Vendor clients ([outbound-clients.md](outbound-clients.md), unchanged) | `contracts` (shared types only) |
| `contracts/` | The public plugin API | the standard library, `typing`, `pluggy` markers, the third-party types a hookspec parameter names (FastAPI, structlog), and `pydantic-settings` for the settings-slice base only |

**Capabilities and `contracts/` are the platform; features are the extension surface.** This project maintains the platform: the host, `contracts/` and the capabilities. Features are what an adopter writes, in this tree or in a distribution of its own registered through the same entry-point group ([plugins.md](plugins.md), [product-scope.md](product-scope.md)). A capability's `api.py` is public plugin API beside `contracts/`: a breaking change to it follows [hookspec-deprecation.md](hookspec-deprecation.md) from the first release an adopter consumes.

**A capability is always present.** Its provider always resolves. A capability whose backing is optional (a vendor that may not be configured) resolves to a no-op that answers `is_available()` false on its Protocol; a consumer offering an optional action asks `is_available()` first, and one that requires the capability declares the vendor's requirement and aborts boot without it. Absence is never a `None` every consumer must narrow, as OpenTelemetry's API ships a no-op default implementation rather than nothing ([OTEP 0005](https://github.com/open-telemetry/oteps/blob/main/text/0005-global-init.md)).

**`contracts/` is the public plugin API.** It holds:
- hookspecs, including the host's extension points;
- the core-service Protocols: records, queue, coordination, secrets, scheduler, translator and current user;
- the service-scope Protocols (`contracts/services`: `ServiceScopeOpener` and `ServiceResolver`), which let a non-HTTP entry point resolve contracts without importing the container library; `contracts/` imports no svcs;
- shared types: `OperationResult`, `OperationStatus`, identifiers and an actor reference.
- the host facts `HostInfo` (environment, git SHA, public base URL), built and installed by the host at startup, so no layer below `server/` reads a host settings slice ([configuration.md](configuration.md)).

It contains no implementation of a hosting or framework service and imports nothing else from the app, so it could ship as a separate distribution without moving. It may hold a small concrete helper over its own Protocols, such as a facade or a default policy (as .NET's `*.Abstractions` packages and client-go's `resourcelock` do), when all of these hold:
- it does no I/O of its own and reaches the outside world only through a `contracts` Protocol passed to it;
- it imports only the standard library, `typing` and other `contracts` modules, and reads no settings or environment;
- it encodes semantics every consumer must share, so leaving it out would make plugins reimplement them;
- it is tested against the in-memory fake and the conformance suite of the Protocol it wraps;
- it is `@final` and versioned as public API.

Runtime orchestration (loops, schedulers, error boundaries) stays in `server/`. Changes to it follow [hookspec-deprecation.md](hookspec-deprecation.md)'s lifecycle.

**Features and capabilities never import `infrastructure/` or `server/`.** The host constructs the core services and hands them to plugins.

**Features never import each other.** A need two features share becomes a capability. A need two subdomains of one feature share stays in that feature, in its `core/` ([feature-packages.md](feature-packages.md)).

**AI writing is a capability.** A language model writing text from source material and instructions (a summary, a draft, a template filled section by section) is a domain-agnostic engine with a feature-free vocabulary: `capabilities/ai_writing/`, Protocol `AIWriter` with `write()` (text from a source) and `fill_template()` (one answer per requested section and field, and whether the answer was cut off). The capability owns reading the model's JSON answer (fences, prose, key drift, salvage of a cut-off answer) and exports the strict first-object extractor for a caller that refuses any partial answer. Output shaped as a list of records (for example proposed action items) is extracting, not writing: a separate capability, never a widened `fill_template()`. That is its only purpose, named for what it does rather than for the technology: any other AI use (classifying, extracting, searching) is a separate capability named for its purpose, sharing the vendor integration, and joins import-linter contract (o)'s allowed importers by review. Features supply the source text, the instructions or template, and any feature-specific post-processing; the model vendor sits behind the capability's adapter. The capability reports unavailable when its vendor is not configured, never an error: unconfigured, its `AIWriter` answers `is_available()` false and `AI_WRITING_UNAVAILABLE` on every call. Each consumer decides whether that is fatal: comms' AI drafting and response's `summarize` are designed optional uses, scribe requires it for `draft` ([plugins.md](plugins.md)). The capability's own slice holds the default model; features pass their output budget, and a temperature when one needs it, on each call; the vendor slice holds only the connection ([configuration.md](configuration.md)).

**Plugins get core services from a registry, keyed by contract.** At startup the host registers a factory for each `contracts` Protocol in a type-keyed registry ([svcs](https://svcs.hynek.me/)). Entry points (HTTP routes, Slack and Teams handlers, jobs) take what they need from a container scoped to that call; FastAPI routes do this through the registry's FastAPI integration. Services receive their dependencies through their constructor and never look them up mid-method. Tests register fakes against the same Protocols.

**There is no in-process event bus.** The app runs as two or more replicas, so an in-process event reaches only the replica that raised it. A plugin reacts to something another plugin does through an extension point that the capability where it happens owns. That call is explicit, typed and visible at startup. For example, the incoming-webhook pipeline is a capability, and the incident feature registers the alert actions it handles. A reaction that must reach every replica, or survive a crash or a restart, goes through a queue or publish-subscribe contract in `contracts/`, implemented in `infrastructure/` with a transactional outbox. The queue contract is built (`contracts.queue`, TASK-34): point-to-point commands, each message type handled by exactly one plugin through the `register_queue_handlers` hookspec ([reliability.md](reliability.md), Queuing). The publish-subscribe contract is built when a second independent consumer of one event appears.

**Extension points collect strategies once, at startup.** The host calls each capability's hookspecs during startup to collect strategy objects (an `ApprovalPolicy`, an alert-action handler). At runtime the capability awaits those objects' async methods. pluggy hooks are synchronous and are never called per request.

**Every core-service contract assumes several replicas.** No plugin keeps shared state in memory. A scheduled job runs once across replicas by taking a lease from the coordination contract.

**Plugins are declared in `pyproject.toml` and enabled per environment in configuration.** These are three separate concerns:
- *Which plugins exist* is an entry point in `pyproject.toml`: static, reviewed, and the same in every image.
- *Which plugins run, and their settings,* live in typed configuration files checked into the repo: a base file plus one per environment, selected by `ENVIRONMENT` and validated at boot with pydantic-settings' TOML source. This is Backstage's `app-config.yaml` plus `app-config.production.yaml` pattern. The host skips a disabled plugin before registering it. Environment variables carry only secrets and deployment identity. The same image is promoted through every environment.
- *Runtime flags* (gradual rollout, a kill switch without a deploy) use [OpenFeature](https://openfeature.dev/), with the self-hosted flagd provider, and are added only when a feature needs them.

**One package shape, enforced by tooling.** Every feature, capability and subdomain follows the [feature-packages.md](feature-packages.md) layout. A generator creates new packages in that shape, and a CI check rejects top-level names outside the layout table.

**Legacy modules are rebuilt by surface, not moved.** Each user-facing surface of `modules/` (slash command, interaction, webhook route, scheduled job) is assigned to a target feature or capability and rebuilt there in the standard shape, behind smoke tests that pin its external behaviour. Vendor-specific concepts leave a feature's domain on the way: the domain works with documents and a conversation through Protocols it owns or capability contracts, and vendor code sits in adapters ([workplace-systems.md](workplace-systems.md) rule 2). A legacy module is deleted when its last surface has moved. Features already in `packages/` move to `features/` one per PR, with every importer rewritten, legacy ones included.

**A capability** qualifies only when all three hold:
1. at least one feature needs it now, or its first consumer is a queued task; until that consumer merges, the capability is a baseline entry of the shape check naming that task (an expand step, never an open-ended one);
2. it is a domain-agnostic engine, or it carries organization policy across external systems;
3. its vocabulary is feature-free.

Whether it is generic or supporting is recorded in its README, not by its directory.

**A capability's public surface** is `api.py` (Protocol, domain types, provider function) plus its own hookspecs module once a hook has a consumer (pluggy refuses a spec class with no hook). Everything else in it is private.
- An extension point belongs to one capability. Features register into it at startup, before that capability initializes.
- A capability may import a lower capability's `api.py`, in a declared order, with no cycles. The declared order is its extension point's `depends_on` ([plugins.md](plugins.md)); the first task in which one capability imports another adds an import-linter layers contract enforcing it.

**Engines take strategies and hold no feature logic.** The approvals engine exposes `start`, `submit_decision`, `get_state` and `cancel`. Features supply a pure, deterministic `ApprovalPolicy` and an idempotent `EffectHandler` keyed by request id. A durable-execution engine can then replace the in-house state machine without changing any feature.

**`infrastructure/` is hosting only:** code that talks to the hosting environment and is swapped per deployment. Its contracts expose no provider concept (DynamoDB keys and indexes, stream records), so a second cloud's implementation can be added. Which store is the portability target is a separate decision.

**Framework services are host code.** The plugin manager, transport runtimes, i18n, auth and logging setup are implemented in `server/`, with their contracts in `contracts/`. Configuration loading is one of them: `contracts/configuration.py` holds the settings-slice base class every owner's slice derives from and the Protocol that supplies the configuration files, and `server/configuration/` implements it, so a slice in any layer, `integrations/` included, needs only `contracts/` ([configuration.md](configuration.md)). i18n is built in: every user-facing feature string goes through the translator contract, whose implementation uses a maintained library (a separate decision).

**Enforcement comes before any move.** Import-linter contracts for this table land first. Existing violations are listed as `ignore_imports` entries, which may only be removed (`unmatched_ignore_imports_alerting = error`). Layers that don't exist yet are marked optional.

This record replaces the former three-tier layers record, the capability-packages draft and the events record. Path B adapters are unchanged ([outbound-clients.md](outbound-clients.md)).

## Consequences

- Contributors learn one rule: import `contracts`, capabilities' `api.py` and your own package.
- Hosting can change per cloud without any feature changing.
- An engine can move to a managed workflow product behind the same `api.py`.
- Cost: most of `infrastructure/` moves, and the host takes on the wiring that features do themselves today.
- Risk: `contracts/` becomes a grab-bag. Mitigation: it only holds hookspecs, Protocols, types used across layers and pure facades over its own Protocols that meet the criteria above, and every change is reviewed as public API.
- Risk: `server/` becomes a god package. Mitigation: each framework service is its own subpackage with a contract.

## Checks

- import-linter `layers` contract over `app/` matching the table; its ignore list only shrinks.
- import-linter `forbidden`: `features` and `capabilities` never import `infrastructure` or `server`; `contracts` imports nothing from the app.
- import-linter `independence` across the packages in `features/`.
- Review: every concrete helper in `contracts/` meets the facade criteria in the Decision.
- CI shape check (`bin/check_package_shape.py`): each capability's README has a `## Classification` section (`generic` or `supporting`) and a `## Feature consumers` section of `- features.<feature>[.<subdomain>]` bullets, or `- capabilities.<name>` for another capability that imports its `api.py`, at least one, each naming an existing package. Review: features import a capability only through `api.py`.
- Boot test: every plugin loads, and every extension point is filled before its capability initializes.
- CI shape check (`bin/check_package_shape.py`): every package under `features/` and `capabilities/` uses only names from the layout table.
- Boot test: every entry point has an enablement key in the base configuration file, and a disabled plugin is never registered.
- Review: no feature or capability reads an environment variable; configuration arrives through its settings slice.
- import-linter `forbidden`: nothing outside `server/` imports provider modules; plugins resolve core services through the registry.
- import-linter `protected` (o): `integrations.openai` is imported only by `capabilities.ai_writing.adapters.openai`, besides the host (`server`), so a new model vendor is one adapter inside the capability.
- import-linter `protected`: each entry point's module is imported only from inside itself, by no host, legacy or sibling code; a boot test fails when the protected list and the entry points differ.

## Migration

Tickets to create:
- update `CLAUDE.md`'s architecture and import-boundary sections, and the skills that restate them;
- rescope TASK-18 to these contracts;
- hold TASK-60 and rescope it to `capabilities/approvals/`;
- build the package generator and the shape check;
- move, one package at a time: `contracts/`, workplace systems to `capabilities/`, audit (done, TASK-122) and notifications to `capabilities/`, framework services to `server/`, existing features to `features/`;
- inventory every legacy surface with its target feature or capability, then rebuild them surface by surface.

Tolerated until then:
- features importing `infrastructure` providers;
- framework and workplace code in `infrastructure/`;
- the blinker-backed event dispatcher, used only by `access/request` and `access/sync`, which are rebuilt anyway;
- feature switches and settings read from environment variables;
- legacy `modules/` surfaces not yet rebuilt;
- the in-house i18n implementation.

**Changes:**
- 2026-09-24: accepted; the layers, capability-packages and events records are deleted and the related records rewritten to match.
- 2026-09-28: TASK-106 created `app/contracts/` with `contracts/operations/` and import-linter contract (c); `OperationResult` is no longer a tolerated divergence.
- 2026-10-01: text generation is a capability; needs shared by one feature's subdomains go to that feature's `core/`, per feature-packages.md.
- 2026-10-01: `contracts/` may import the third-party types a hookspec parameter names (FastAPI, structlog); pluggy evaluates hookspec annotations at registration, so they cannot be deferred (TASK-107).
- 2026-10-09: on-call is a capability ([oncall.md](oncall.md), TASK-146).
- 2026-10-13: the storage contract is the records contract (`RecordStore`, TASK-27.4).
- 2026-10-13: wording aligned with workplace-systems.md rule 2: vendor concepts leave a feature's domain, vendor code sits in adapters.
- 2026-10-14: `contracts/` may hold pure, I/O-free facades over its own Protocols, under the criteria in the Decision; the first are the coordination contract's `LeaseStore` and `IdempotencyStore` (TASK-58.2). Lease enforcement (`run_if_leased`) is orchestration and stays out of `contracts/`.
- 2026-10-15: `contracts/services` holds `ServiceScopeOpener` and `ServiceResolver`, the per-invocation scope a Slack handler or job opens; import-linter contract (l) keeps svcs out of `contracts/` (TASK-145.5.2).
- 2026-10-20: `contracts/` may import pydantic-settings for the settings-slice base; the configuration loader is host code in `server/configuration/` (TASK-111).
- 2026-10-22: `contracts/configuration.py` holds `HostInfo`, the host facts every layer may read; the identity and server slices are host code in `server/configuration/` (TASK-111.7).
- 2026-10-26: the host may import everything except a plugin's own modules, enforced by an import-linter `protected` contract over the entry-point modules (TASK-112.2).
- 2026-10-27: text generation reports unavailable when its vendor is not configured; a consumer that requires it states so and aborts boot without it (TASK-172, TASK-25.10).
- 2026-10-27: the text-generation capability's slice holds the default model; features pass their generation parameters per call; the vendor slice holds the connection only (TASK-25.10).
- 2026-11-06: a capability may land ahead of its first consumer when that consumer is a queued task, held as a named baseline entry until it merges (TASK-83.4's expand step); the README check moves from review to the shape check (TASK-114 planning, human).
- 2026-11-06: the generator's first capability adds `capabilities` to import-linter's root packages, the wheel packages and the source modules of every contract that lists `features` ((b), (e), (g), (k)), and lets its `entrypoints/slack.py` import `slack_bolt` (j), so the rules on features hold for capabilities from that capability on (TASK-114.2).
- 2026-11-19: TASK-25.10.2 (human, 2026-11-19): capabilities and `contracts/` are the platform this project maintains, features the extension surface (in-tree or an adopter's own distribution); a capability is always present (its provider always resolves; optional backing answers `is_available()` false); a capability's `api.py` is public plugin API under hookspec-deprecation.md from the first adopter release; AI writing is `capabilities/ai_writing/`, and contract (o) keeps `integrations.openai` behind its OpenAI adapter.
- 2026-11-19: TASK-25.10.3: the AI writing capability's `[ai_writing]` slice holds the model (unset means unavailable, logged as `ai_writing_model_unset`; a required consumer declares `Requirement("ai_writing.model")`); `AIWriter.write` requires `max_output_tokens` and takes an optional `temperature`; the OpenAI slice holds the connection only.
- 2026-11-19: TASK-134 (human, plan review): `AIWriter.fill_template()` with the same budget and temperature rules as `write()`; sections and fields both carry optional instructions; the result holds answers and `truncated` only, never diagnostics or model text; an unusable answer is `AI_WRITING_UNPARSEABLE`; list-of-records output is a separate extracting capability.
- 2026-11-19: TASK-25.10.2 (human, 2026-11-19, review of #1877): the text-generation capability is named `ai_writing` (`AIWriter.write`, `AI_WRITING_UNAVAILABLE`) so readers see it is a language model writing text; its purpose is AI-written text only, and any other AI use is its own capability named for its purpose, not a wider `language_model` capability.
- 2026-11-26: TASK-113 (human, plan review): a capability's declared order is its extension point's `depends_on`; an import-linter layers contract comes with the first capability-to-capability import.
- 2026-11-30: `summarize` moved to response as a designed optional use of AI writing (TASK-145.9.3).
- 2026-12-14: the README check accepts another capability as a consumer; cloud accounts is consumed by webhooks alone (TASK-210.2.2).
- 2026-12-15: the report draft moved to `postmortem` as a designed optional use of AI writing (TASK-145.11.1); no incident plugin requires the capability's model.
- 2026-12-17: a capability's hookspecs module lands with its first hook's consumer; the stale current-state line on plugin discovery now names entry points (TASK-83.4 plan D9, D14, human).
