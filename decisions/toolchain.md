---
status: Accepted
date: 2026-07-06
applies: target
scope: Packaging, Python version, lint/format/types, import enforcement, CI gates, CI credentials.
---

# Toolchain

## Context

Current state: Python 3.11 in CI, 3.12 in the venv, **3.14 in the Docker image**; the Dockerfile ignores `uv.lock`; the formatter is black while ruff lints three rule families; mypy soft-fails through `|| true`; dev deps sit in the construct the metadata rules ban; stale references to a deleted `core` package linger in hatch and Makefile config. Every gap below is config, not code.

## Decision

**Python:** one version — **3.14** — pinned in `.python-version`, CI, and the Docker base image. The image already runs 3.14 in production, every runtime dep (FastAPI, pydantic v2, slack-bolt, boto3) officially supports it, and 3.13 leaves its bugfix phase in Oct 2026 — so converging CI/venv *up* to 3.14 is the change that touches nothing shipped. `requires-python = ">=3.13"` (no upper bound). Nothing tests on a different interpreter than production runs.

**Packaging:** `uv` end to end. Loose constraints in `[project] dependencies` (exactness lives in `uv.lock`); dev tools in PEP 735 `[dependency-groups]`; `uv lock --check` and `uv sync --locked` in CI; the Dockerfile is multi-stage and installs with `uv sync --locked --no-dev`. The repo keeps its **flat import layout** (the layer names of [plugin-architecture.md](plugin-architecture.md) — `server`, `contracts`, `features`, `capabilities`, `infrastructure`, `integrations` — as top-level names with `app/` as the working root) — an installed `app.`-rooted package is deliberately deferred; the cost (generic top-level names) is accepted and revisited only if the app ever ships as a library. `awscli` leaves runtime dependencies; stale `core` references are deleted.

**Dependency cooldown:** dependency resolution considers only Python releases at least 7 days old: `[tool.uv] exclude-newer = "7 days"` in `app/pyproject.toml`, and the same `minimumReleaseAge` for PyPI in `renovate.json`, so Renovate proposes nothing uv would refuse to lock ([uv](https://docs.astral.sh/uv/guides/integration/renovate/)). A week outlasts most known attacks: 8 of 10 sampled had a window under a week ([source](https://blog.yossarian.net/2025/11/21/We-should-all-be-using-dependency-cooldowns)). `required-version` is the lowest uv that applies the cooldown as this record relies on. Only a security fix is exempt: its package gets a dated `exclude-newer-package` entry (never `false`, which has no end), set just after the fix's upload, with a comment giving the advisory, the reason and the date to remove it. The lowest fixed version is chosen. The entry is removed once the locked version is 7 days old, because it also holds back later releases ([runbook](../docs/runbooks/lock-a-security-fix-inside-the-cooldown.md)). uv itself is pinned in the image build and in CI, verified by digest or hash ([OWASP CI/CD](https://cheatsheetseries.owasp.org/cheatsheets/CI_CD_Security_Cheat_Sheet.html)), and moves by a Renovate PR under the same cooldown: the builder copies it from `docker.io/astral/uv:<version>@sha256:<digest>`, the same image as uv's documented `ghcr.io/astral-sh/uv` ([uv](https://docs.astral.sh/uv/guides/integration/docker/#installing-uv)), because Renovate reads release dates only from Docker Hub and by default holds an update it cannot date ([Renovate](https://docs.renovatebot.com/key-concepts/minimum-release-age/)); CI installs the same version with `astral-sh/setup-uv`, which checks the download's SHA-256 ([uv](https://docs.astral.sh/uv/guides/integration/github/)); one Renovate group moves both. The runtime image holds no pip: the app runs from its uv-built venv and installs nothing. A uv script carries its own `[tool.uv] exclude-newer` in its inline metadata.

**Base image:** the Dockerfile's `python:3.14-slim` is pinned by digest in both stages. Its patch and digest updates (a new CPython patch, or a rebuild for OS fixes) move through Renovate's "python runtime" group together with `.python-version` and CI's `setup-python`, under the 7-day release age and without dashboard approval, so production runs the patch CI tests; a minor or major upgrade has its own group, "python runtime upgrade", created only on dashboard approval. The age is counted from the tag's last push ([Renovate Docker](https://docs.renovatebot.com/docker/)). A base image whose pinned digest has a critical OS finding with a fix available may move to the current digest before the 7 days, as a dated security exemption recorded in Changes. Every pull request that builds the image scans it with Trivy and fails on a critical vulnerability that has a fix, in the OS or the Python packages; Trivy is installed from its release tarball at a pinned version, checked against the SHA-256 in its sigstore-signed checksums file, never through `aquasecurity/trivy-action` or `setup-trivy`, whose tags were force-pushed with malicious code in March 2026 ([GHSA-69fq-xp46-6x23](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23)). A finding that cannot be fixed at once gets a dated `.trivyignore` entry with its reason.

**Format & lint:** ruff for both (black removed). Rule families: `E,F,W,I,B,UP,C4,SIM` + `S` (bandit-via-ruff — no separate bandit gate; one tool, one suppression syntax). Line length 100–130 per current code; `I` makes import order enforced for the first time.

**Types:** mypy with a **ratchet, not a strict default**: loose global baseline (`check_untyped_defs = true`), plus a growing per-package strict list starting with `packages/` and `infrastructure/` — new code is strict, legacy earns strictness as it's touched. The strict list only grows. (Re-evaluate Astral's `ty` when it reaches 1.0; the ratchet config transfers.)

**Import contracts:** import-linter (`lint-imports`) in CI with the contracts from [plugin-architecture.md](plugin-architecture.md) and [feature-packages.md](feature-packages.md), written against the flat names via `root_packages`: a `layers` contract over the six layers, `forbidden` contracts (features and capabilities never import `infrastructure` or `server`; `contracts` imports nothing from the app; only `server` imports provider modules), and `independence` across the packages in `features/`. They land before any package moves; layers that don't exist yet are marked optional. The ratchet mechanism: existing violations are enumerated in per-contract `ignore_imports` with `unmatched_ignore_imports_alerting = error`, so the list only shrinks and stale entries are flagged. A deprecated-import guardrail (a freeze baseline that only ratchets down) plus a client-usage-matrix report guard the client-layer migration, and are retired once their baselines empty.

**CI gates:** every quality command is blocking — `|| true` is banned as a pattern. pre-commit (or `prek`, its config-compatible Rust successor) runs the same hooks locally; CI runs the hooks over all files + the test job. The test workflow runs on every path its tests read, inside `app/` or not, so the PR that breaks a check is the one that shows it.

**CI credentials:** a workflow gets a cloud role only through GitHub OIDC, and each role serves one purpose ([OWASP CICD-SEC-6](https://owasp.github.io/www-project-top-10-ci-cd-security-risks/CICD-SEC-06-Insufficient-Credential-Hygiene)). A job that runs pull-request code holds no cloud role and no write token, since the code under review runs inside it ([OWASP CICD-SEC-4](https://owasp.github.io/www-project-top-10-ci-cd-security-risks/CICD-SEC-04-Poisoned-Pipeline-Execution)); the one exception is the terraform plan. Accepted secret: the organisation's DNS audit step (`cds-snc/dns-proxy-action`) holds the Log Analytics workspace key in pull-request jobs, so a build's network lookups reach Sentinel, which is where a poisoned dependency shows itself; the key only writes logs, a same-repository branch could read it, and fork pull requests get no secrets. Its role trusts only this repository's `pull_request` subject, never `repo:<org>/<repo>:*` ([AWS](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_create_for-idp_oidc.html)), and reads resource metadata, the state and what the plan's refresh needs, never secret values or data. Accepted risk: anyone who can open a pull request from a branch can read the terraform state, since a plan runs arbitrary code ([HashiCorp](https://developer.hashicorp.com/terraform/cloud-docs/architectural-details/security-model)). `sre-bot-plan` and `sre-bot-apply` are organisation-wide roles that the AWS Account Factory for Terraform (AFT) global customizations create in every account, so their trust is the organisation's template and changes to them are requested there; `sre-bot-apply` trusts only `main`'s subject. Deploys move to a role this repository owns in `terraform/oidc_roles.tf`, with only the deploy's permissions, trusting only the `production` environment subject; the environment deploys only from `main` and has no required reviewers ([GitHub](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)) (SEC.3).

| Workflow | Role | Trust subject | Needs |
| --- | --- | --- | --- |
| `tf_plan.yml` | `sre-bot-plan` | `pull_request` | metadata reads, state bucket and lock table, plan refresh reads |
| `tf_apply.yml` | `sre-bot-apply` (AFT) | `ref:refs/heads/main` | terraform apply |
| `build_and_deploy.yml` | `sre-bot-apply` (AFT), then a deploy role in `terraform/oidc_roles.tf` (SEC.3) | `ref:refs/heads/main`, then `environment:production` | ECR push, ECS deploy, SBOM |
| `refresh_geodb.yml` | `geodb_refresh_role` (this repo's terraform) | `ref:refs/heads/main` | the GeoLite object |
| `build_and_deploy.yml` and `tf_apply.yml` post-deploy checks, `env_checks.yml` | `sre-bot-checks` (this repo's terraform) | `ref:refs/heads/main` | ECS service and task definition describes, ECR image describes, Logs Insights queries on the app's log group, SSM parameter names (never a value) |

Every workflow declares its token permissions, actions are pinned by full commit SHA with a version comment naming the release, and zizmor audits `.github/` on every change, failing on findings ([zizmor](https://docs.zizmor.sh/audits/)). An ignore in `.github/zizmor.yml` gives its reason. CODEOWNERS names the owners of `.github/`, `terraform/`, `bin/` and the Dockerfile, and the `main` ruleset requires their review: a pull request can edit the workflow or the zizmor config that audits it, so the gate holds only because a change to `.github/` needs an owner's approval.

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
- CI: zizmor on `.github/**`, blocking. Review: a new cloud role or trust subject matches the CI credentials table; the PR container build has no AWS step; production workflows set permissions per job and their checkouts persist no credentials.
- Review: the uv version in the Dockerfile's `COPY --from` equals the setup-uv `version` of `ci_code.yml` and `fuzz_weekly.yml`; the runtime stage uninstalls pip.
- CI: `ci_container.yml` scans the built image with Trivy (critical, fixable), blocking. Review: a Trivy version bump records the new SHA-256 from the release's checksums file after `cosign verify-blob` on that file; no version from 0.69.4 to 0.69.6.
- Review: the base image digest is the same in both Dockerfile stages; no Renovate rule puts the base image's patch or digest updates behind dashboard approval.
- Review: `exclude-newer` and the PyPI `minimumReleaseAge` are equal; every `exclude-newer-package` entry is dated, carries an advisory and is not past its removal date.

## Migration

Tickets: toolchain convergence (Phase 2); import-linter contracts (TASK-18). Tolerated until closed: black formatting, soft-fail mypy, 3.11 CI / 3.12 venv lagging the 3.14 image, optional-dependencies dev group; no import-linter configuration yet; `sre-bot-plan` trusting every ref with ReadOnlyAccess and `sre-bot-apply` holding AdministratorAccess (change requests to the role repository); deploys on the organisation-wide `sre-bot-apply` until the repository's deploy role trusting the `production` environment replaces it (SEC.3); the synced workflows' findings, fixed in the site-reliability-engineering file sync.

**Changes:**
- 2026-12-17: CI credentials: `sre-bot-checks`, a read-only role this repository defines, trusting `main`, for the post-deploy checks and the environment-name audit (TASK-164, human).
- 2026-09-24: import-linter contracts follow the six layers of plugin-architecture.md and land before any move.
- 2026-11-30: a 7-day dependency cooldown with dated security exemptions, a uv version floor, and uv itself pinned (TASK-196, TASK-202).
- 2026-11-30: the test workflow triggers on every path its tests read; 11 of 22 terraform commits since September matched no trigger and ran no test (TASK-201, human).
- 2026-12-10: CI credentials: no cloud credential in pull-request builds, plan role trusts `pull_request` only, production roles through the `production` environment, roles defined in the organisation's role repository, zizmor and CODEOWNERS (TASK-212, human).
- 2026-12-10: uv pinned by version and digest from Docker Hub's astral/uv (Renovate dates only Docker Hub tags) and by version in CI through setup-uv, one Renovate group; pip removed from the runtime image (Dependabot alert, GHSA-qwm4-qh6w-59xr in the base image's pip) (TASK-202, human).
- 2026-12-10: base image: patch and digest updates without approval (they were grouped behind the Python 3.15 approval since 2026-11-20); security exemption: python:3.14-slim moved from cea0e604 (Python 3.14.6, Debian 13.6, 3 critical and 56 high OS findings with a fix) to 38252129 (3.14.11, Debian 13.8, pushed 2026-12-09) (TASK-211, human).
- 2026-12-10: pull requests that build the image fail on a critical vulnerability with a fix (Trivy 0.69.3 by version and SHA-256, no Trivy action) (TASK-213, human).
- 2026-12-10: production workflows: per-job permissions, no persisted checkout credentials, versioned pins; `docker_vulnerability_scan.yml` removed for a weekly credential-free `ci_container.yml` run; the CI roles are organisation-wide (AFT global customizations), so the `production` environment's trust moves to a deploy role this repository owns (SEC.3) (TASK-160, human).
