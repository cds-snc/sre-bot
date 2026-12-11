---
status: Accepted
date: 2026-07-29
applies: target
scope: Ownership and enforcement level of the dependency-vulnerability quality gate.
---

# Dependency Scanning

## Context

Renovate (`renovate.json`, extends `cds-snc/renovate-config`) opens dependency-update PRs automatically — that is the update *mechanism*, and it already works. The open question this record answers is separate: does a known-vulnerable dependency block CI, and who triages a finding? Today the answer is nothing and nobody. `.github/workflows/docker_vulnerability_scan.yml` (Trivy) exists but triggers only on `workflow_dispatch` — its schedule is disabled in-file ("Disabling schedule until the Trivy action supports specifying the Docker image architecture") — so it never runs automatically and gates nothing. `.github/workflows/ossf-scorecard.yml` runs on push-to-`main` and a weekly schedule and forwards results to Sentinel — a supply-chain health signal for observability, not a PR gate. No tool scans Python (`uv`) dependencies for known CVEs anywhere in CI. A vulnerable dependency can merge and ship today with no automated signal at merge time.

## Decision

**A blocking CI gate, scoped to severity and directness.** A new step in `ci_code.yml`, run on every PR, scans Python dependencies against `uv.lock` for known vulnerabilities (the scanner must read `uv.lock` and report severity; `pip-audit` and `uv audit` do not do both, so TASK-66 chooses the tool). A **Critical or High** severity finding on a **direct** dependency fails the build — no `|| true` ([toolchain.md](toolchain.md)'s rule). A Medium/Low finding, or a finding confined to a transitive dependency, is logged but does not fail the build — blocking on transitive noise the team often cannot fix same-day would make the gate something people route around, not respect.

**Triage owner is a role, not a person.** The PR author triages first (same as any other failing check); unresolved after 2 business days escalates to the repo maintainer / on-call SRE. A team of one-to-few makes a named individual owner brittle ([governance.md](governance.md)'s "smallest system that works" ethos) — the role is stable even as people rotate.

**Renovate's proposals are unaffected.** This record governs whether an *already-merged* vulnerable dependency blocks CI, not how updates are proposed; Renovate PRs continue to open and are reviewed like any other PR, now with this new check running over them too. A fix younger than the dependency cooldown ([toolchain.md](toolchain.md)) does not lock until its PR adds a dated exemption ([runbook](../docs/runbooks/lock-a-security-fix-inside-the-cooldown.md)).

**The Docker/Trivy scan and the OSSF scorecard stay observability, not gates.** The shipped image is scanned weekly on `main` by `image_scan_weekly.yml`, which calls the same `ci_container.yml` build the pull requests run, with no cloud credential, failing on a critical vulnerability that has a fix ([toolchain.md](toolchain.md), Base image), and uploads every finding, of any severity and fixed or not, to code scanning as SARIF from its own job that runs no repository code (a pull-request run of `ci_container.yml` then has one job and no skipped one, which the failed-run comment would report as a failure); it replaces `docker_vulnerability_scan.yml`, which needed the deploy role to pull from ECR. It scans the shipped image, a different asset than the dependency graph this record covers.

## Consequences

- A new CI step and a newly-recorded triage responsibility where none existed.
- Direct-dependency-only blocking scope keeps the gate actionable; transitive/Medium/Low findings stay visible without becoming a merge blocker the team can't act on same-day.
- `ossf-scorecard.yml` and the Docker scan remain periodic health signals, reviewed on their own cadence, not per-PR gates.

## Checks

- `ci_code.yml` runs a Python dependency-vulnerability scan on every PR; a Critical/High finding on a direct dependency fails the job.
- No `|| true` around the new step.
- This record's Checks do not yet pass on `main` — honest `applies: target`.

## Migration

Ticket: TASK-66. Tolerated until closed: no automated dependency-vulnerability gate exists; Renovate PRs are reviewed with no extra scanning.

**Changes:**
- 2026-09-24: Migration names epic tickets only; the backlog owns the breakdown.
- 2026-11-30: the scanner is chosen by requirement instead of named, and a fix inside the dependency cooldown needs an exemption (TASK-196).
- 2026-12-10: the shipped image is scanned by a weekly credential-free `ci_container.yml` run instead of `docker_vulnerability_scan.yml`, with every finding uploaded to code scanning (TASK-160, human).
- 2026-12-10: the weekly schedule and the code-scanning upload move to `image_scan_weekly.yml`, which calls `ci_container.yml`; a skipped upload job on every pull request read as a failure in the failed-run comment (TASK-160 follow-up, human).
