---
status: Accepted
date: 2026-07-06
applies: target
scope: Packaging, Python version, lint/format/types, import enforcement, CI gates.
---

# Toolchain

## Context

Current state: Python 3.11 in CI, 3.12 in the venv, **3.14 in the Docker image**; the Dockerfile ignores `uv.lock`; the formatter is black while ruff lints three rule families; mypy soft-fails through `|| true`; dev deps sit in the construct the metadata rules ban; stale references to a deleted `core` package linger in hatch and Makefile config. Every gap below is config, not code.

## Decision

**Python:** one version — **3.14** — pinned in `.python-version`, CI, and the Docker base image. The image already runs 3.14 in production, every runtime dep (FastAPI, pydantic v2, slack-bolt, boto3) officially supports it, and 3.13 leaves its bugfix phase in Oct 2026 — so converging CI/venv *up* to 3.14 is the change that touches nothing shipped. `requires-python = ">=3.13"` (no upper bound). Nothing tests on a different interpreter than production runs.

**Packaging:** `uv` end to end. Loose constraints in `[project] dependencies` (exactness lives in `uv.lock`); dev tools in PEP 735 `[dependency-groups]`; `uv lock --check` and `uv sync --locked` in CI; the Dockerfile is multi-stage and installs with `uv sync --locked --no-dev`. The repo keeps its **flat import layout** (the layer names of [plugin-architecture.md](plugin-architecture.md) — `server`, `contracts`, `features`, `capabilities`, `infrastructure`, `integrations` — as top-level names with `app/` as the working root) — an installed `app.`-rooted package is deliberately deferred; the cost (generic top-level names) is accepted and revisited only if the app ever ships as a library. `awscli` leaves runtime dependencies; stale `core` references are deleted.

**Dependency cooldown:** dependency resolution considers only Python releases at least 7 days old: `[tool.uv] exclude-newer = "7 days"` in `app/pyproject.toml`, and the same `minimumReleaseAge` for PyPI in `renovate.json`, so Renovate proposes nothing uv would refuse to lock ([uv](https://docs.astral.sh/uv/guides/integration/renovate/)). A week outlasts most known attacks: 8 of 10 sampled had a window under a week ([source](https://blog.yossarian.net/2025/11/21/We-should-all-be-using-dependency-cooldowns)). `required-version` is the lowest uv that applies the cooldown as this record relies on. Only a security fix is exempt: its package gets a dated `exclude-newer-package` entry (never `false`, which has no end), set just after the fix's upload, with a comment giving the advisory, the reason and the date to remove it. The lowest fixed version is chosen. The entry is removed once the locked version is 7 days old, because it also holds back later releases ([runbook](../docs/runbooks/lock-a-security-fix-inside-the-cooldown.md)). uv itself is pinned in the image build and in CI, verified by digest or hash ([OWASP CI/CD](https://cheatsheetseries.owasp.org/cheatsheets/CI_CD_Security_Cheat_Sheet.html)), and moves by a Renovate PR under the same cooldown.

**Format & lint:** ruff for both (black removed). Rule families: `E,F,W,I,B,UP,C4,SIM` + `S` (bandit-via-ruff — no separate bandit gate; one tool, one suppression syntax). Line length 100–130 per current code; `I` makes import order enforced for the first time.

**Types:** mypy with a **ratchet, not a strict default**: loose global baseline (`check_untyped_defs = true`), plus a growing per-package strict list starting with `packages/` and `infrastructure/` — new code is strict, legacy earns strictness as it's touched. The strict list only grows. (Re-evaluate Astral's `ty` when it reaches 1.0; the ratchet config transfers.)

**Import contracts:** import-linter (`lint-imports`) in CI with the contracts from [plugin-architecture.md](plugin-architecture.md) and [feature-packages.md](feature-packages.md), written against the flat names via `root_packages`: a `layers` contract over the six layers, `forbidden` contracts (features and capabilities never import `infrastructure` or `server`; `contracts` imports nothing from the app; only `server` imports provider modules), and `independence` across the packages in `features/`. They land before any package moves; layers that don't exist yet are marked optional. The ratchet mechanism: existing violations are enumerated in per-contract `ignore_imports` with `unmatched_ignore_imports_alerting = error`, so the list only shrinks and stale entries are flagged. A deprecated-import guardrail (a freeze baseline that only ratchets down) plus a client-usage-matrix report guard the client-layer migration, and are retired once their baselines empty.

**CI gates:** every quality command is blocking — `|| true` is banned as a pattern. pre-commit (or `prek`, its config-compatible Rust successor) runs the same hooks locally; CI runs the hooks over all files + the test job. The test workflow runs on every path its tests read, inside `app/` or not, so the PR that breaks a check is the one that shows it.

**Project metadata:** `[project]` carries name, static version, description, readme, `license`/`license-files` (SPDX), requires-python, dependencies, `[project.urls]`. Runtime revision identity is `GIT_SHA` env, not version bumps.

## Consequences

- Reproducibility becomes real at the one boundary that matters (the shipped image).
- The ratchet direction (loose → strict per package) fits a codebase with a large legacy tree; a strict default with a giant exemption list would have been the same policy with worse ergonomics.
- Dropping black/bandit-standalone removes two tool configs; ruff's equivalents are close enough.

## Checks

- CI: `uv lock --check`, `uv sync --locked`, `pre-commit run --all-files`, import-linter, mypy (blocking), pytest.
- Review: a test that reads a repository path outside `app/` has that path in `ci_code.yml`'s `paths`.
- grep: no `|| true` in Makefile/workflows; no `black` in dependencies; single Python version string across `.python-version`/CI/Dockerfile.
- Dockerfile: multi-stage, `--locked --no-dev`, non-editable install.
- Review: `exclude-newer` and the PyPI `minimumReleaseAge` are equal; every `exclude-newer-package` entry is dated, carries an advisory and is not past its removal date.

## Migration

Tickets: toolchain convergence (Phase 2); import-linter contracts (TASK-18); pinned uv (TASK-202). Tolerated until closed: black formatting, soft-fail mypy, 3.11 CI / 3.12 venv lagging the 3.14 image, optional-dependencies dev group; no import-linter configuration yet; the Dockerfile and CI install the newest uv.

**Changes:**
- 2026-09-24: import-linter contracts follow the six layers of plugin-architecture.md and land before any move.
- 2026-11-30: a 7-day dependency cooldown with dated security exemptions, a uv version floor, and uv itself pinned (TASK-196, TASK-202).
- 2026-11-30: the test workflow triggers on every path its tests read; 11 of 22 terraform commits since September matched no trigger and ran no test (TASK-201, human).
