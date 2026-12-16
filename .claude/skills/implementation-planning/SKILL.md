---
name: implementation-planning
description: Review-ready implementation plans grounded in real code, with the mandatory single-PR size gate. Use when writing a backlog task plan, or whenever judging whether a change is too large for one reviewable PR and must be decomposed.
---

# Implementation Planning

Use this skill when writing the implementation plan for a backlog task (checkpoint #2 for human review). A plan is a contract: reviewable in minutes, executable without re-research, and sized for a single reviewable PR.

For new or changed domain models, apply the [domain-model-evolution](../domain-model-evolution/SKILL.md) gate before plan approval, even when planning starts without an architecture-stage handoff.

## Ground the Plan in Real Code

1. Never plan from memory or from the task description alone. Run the searches (`rg`, `grep -rn`), read the files, and enumerate exact call sites (`path:line`) the change will touch.
2. Read every file listed under the task's `references:` frontmatter (decision records, linked issues) before writing a line of plan.
3. If the description says "find every place that does X", the plan must contain the found list, not repeat the instruction.

## Program-scope Assessment (before any decision)

A plan is drafted against the whole scope of work from its first version, never planned on
the task alone and challenged afterwards. Survey first, then write options and
recommendations from what the survey found:

1. **Sources, all of them.** Every current ADR in `decisions/`; every open
   `backlog/docs/` document (delivery maps, stack handoffs) and `backlog/drafts/`, except
   doc-1 and doc-2, which are out of date; prior tasks (any status) and upcoming tasks
   in every checkout that holds task files. Run the surveys in parallel subagents
   (`codebase-researcher`) so file dumps stay out of the main context.
2. **Per decision**, record four answers: which ADR decides it (`file:line`) or whether
   it is a **gap** or a **conflict** (two sources disagree, or a source disagrees with
   the code or a human ruling); which prior task settled something similar; which
   upcoming task or row addresses it or would revert it; and, for a gap or conflict,
   current industry and framework practice researched online, with cited sources.
3. **Then** propose: the option and why, the ADR fix for a gap or conflict, and the
   scope changes (cascade) to affected tasks. Treat older ADRs and task text as
   possibly outdated: when one prescribes an antipattern, propose the correction.
4. **The human decides.** The list handed over carries each decision's assessment
   and recommendation; nothing is approved until the human says so.

This applies equally to the implementation decisions listed before TDD, not only to plan
open questions. A list that has options and recommendations without the four answers
is not finished.

## Required Plan Contents

0. **Program-scope assessment** — the per-decision record above, with sources.
1. **Ordered steps** — each step names exact files and what changes in them.
2. **AC traceability** — every acceptance criterion maps to at least one step and one named test; every step maps back to an AC or is justified as enabling work.
3. **Test matrix** — happy path, boundary, failure, and (where relevant) authorization/idempotency cases, with intended test file names per `testing-standards`.
4. **Assumptions and doubts** — everything the plan takes on faith, each with how to verify it (for example: "assumes all environment branching reads the typed `ENVIRONMENT` and that `PREFIX` is read only by frozen `app/modules/` command registration — verify with repo-wide grep including terraform/ and scripts/").
5. **Blast radius and rollback** — what breaks if this ships wrong, whether a single `git revert` restores service, and any ordering constraints (for example: env vars must exist in manifests before code requiring them merges).
6. **Domain-model evolution** — include the [gate's](../domain-model-evolution/SKILL.md) scenario/cardinality matrix, edge-case evidence, decisions and compatibility/cascade plan for human review; otherwise state why it is not applicable. Keep this evidence in the approved task plan, not only a delivery map.

## Single-PR Size Gate (MANDATORY)

Estimate the diff before finalizing any plan: production files touched, production LOC changed (tests excluded), subsystems crossed. Then apply the gate.

The task MUST be decomposed into smaller tasks when ANY of these hold:

1. Estimated production diff exceeds ~400 changed LOC or ~10 files.
2. The change crosses more than two subsystems in one PR (for example app code + terraform + CI pipeline).
3. It mixes a mechanical refactor (rename, move, signature change) with a behavior change. These are separate PRs: mechanical diffs are reviewed for completeness, behavior diffs for correctness — mixing them makes both unreviewable.
4. It can be staged with expand/contract (add new path → migrate consumers → remove old path) but is planned as one big-bang change.
5. A single `git revert` of the PR would not safely restore the previous behavior.

This gate is non-negotiable: oversized PRs cannot be properly reviewed by the dev team, and unreviewable changes are a delivery risk regardless of code quality.

**Counting a move.** A line moved verbatim from one module to another counts once, not as a deletion plus an insertion; state the moved and the new lines separately. Adding a port method that no production path calls yet is not a behaviour change for item 3, so a verbatim move plus a dark port method may share one PR under a rule-1 exception when it is reviewable as two commits (move, then the new API) (TASK-25.10.2, TASK-145.9.1 precedents).

**Splitting by production impact** (human ruling, 2026-11-16). When the gate trips, split by what production runs, not by layer. The slices that have no caller yet (dark: ports, services, settings with a default, catalogue keys) go together in one PR, under a rule-1 exception when needed. The slice that changes what production runs (the entry point, the wiring, the first caller) is its own PR, small enough to revert alone. A dark slice ships with tests that exercise its new API, so the PR still shows how the API is used. Precedents: TASK-145.10.4.1/.2 (M3a/M3b), TASK-145.10.6.2.1/.2 (M4b.2a/M4b.2b).

## How to Decompose

1. Slice by the expand/contract pattern, not by layer: each slice must be independently shippable, deployable, and revertible with main staying green after each merge.
   - Slice 1 (expand): add the new capability alongside the old, unused or behind a flag/default that preserves behavior.
   - Slice 2..n (migrate): move consumers over in small groups; each slice keeps both paths working.
   - Final slice (contract): remove the old path and its guards.
2. Order slices so environment/config prerequisites land first (CI variables, terraform, compose examples) when later slices fail without them.
3. Create the subtasks via CLI, wiring dependencies so ordering is explicit:

```bash
backlog task create "Slice title" \
  -d "Scoped description" \
  --ac "Independently verifiable criterion" \
  --dep TASK-1 --parent TASK-1 \
  --ref decisions/<record>.md \
  -l <labels> -m <milestone> --priority <p>
```

4. Repoint the original task: either narrow it to slice 1, or keep it as the coordinator whose ACs become "all subtasks done".
5. Present the proposed breakdown (slice titles, scope, dependency order, estimated size per slice) to the human for approval BEFORE creating tasks. Task breakdown is a human checkpoint.

## Right-sizing Heuristics

- Target per-slice diff: reviewable in under ~30 minutes (roughly ≤400 production LOC, ≤10 files).
- Each slice's ACs must be verifiable without the later slices existing.
- If a slice cannot be described in one sentence without "and", split it again.
- Config/manifest-only slices (CI, terraform, env examples) are cheap to review — prefer isolating them.

## Legacy Surfaces: Pin and Cutover Checklist

A plan that pins or rebuilds a legacy surface (`modules/`, legacy jobs or routes) carries these steps. The rules live in `decisions/migration.md` (recipe steps 2 and 4), `decisions/transport-slack.md` (legacy ids) and `decisions/testing.md` (seams during the legacy migration).

- **Pin task:** enter only through durable entry points (command names, ids on posted messages, event types); read modal ids from the opened view; assert Slack-visible output and outcomes at faked external edges; put an internal legacy seam only in a named `legacy_surface/conftest.py` fixture whose docstring says `Owning rebuild task: TASK-<id>`, and add its `<fixture>::<target>  # TASK-<id>` entry to `bin/baselines/test_seams_legacy.txt` in this task's own PR, naming each seam in the plan (the named expand-step exception, `decisions/migration.md` rule 3); pin behaviour the rebuild ends as `test_legacy_only_*` tests.
- **Rebuild (cutover) task:** the pins pass with assertions unchanged; their fixtures are rewired to the target's Protocol fakes and the matching seam-baseline entries removed; the `test_legacy_only_*` tests for behaviour it ends are deleted; modal-internal ids take the plugin prefix; ids on posted messages stay registered as legacy aliases; new tests for the target code follow the strict zone (`make check-test-seams`, TASK-187).
- **Contract task:** removes the legacy aliases and any remaining `test_legacy_only_*` tests and seam entries for the module it deletes.

## Anti-patterns

- A plan that restates the task description instead of enumerating discovered call sites.
- "Big-bang" migration PRs that add the new path, migrate all consumers, and delete the old path at once.
- Slices that only compile together (not independently shippable).
- Decomposing by architectural layer (one PR of models, one of services, one of routes) — slices must each deliver verifiable behavior.
- Creating subtasks without `--dep`/`--parent` wiring, losing execution order.
