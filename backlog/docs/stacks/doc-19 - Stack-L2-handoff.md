---
id: doc-19
title: Stack L2 handoff
type: guide
created_date: '2026-11-27T18:22:00Z'
updated_date: '2026-11-30T15:57:00Z'
---
## Stack

- Name: Stack L2, the remainder of Stack L (doc-16, finished at L6a on 2026-11-25): the declare cutover and its deletion layer, then timeline capture and the stale nudge, summarize, and the list sheet as a write-only projection. Trunk: `main`; `gh stack init` on main 3c196467 (#1897), 2026-11-27.
- doc-2 line: "Legacy rebuild by surface"; doc-11 rows 18.L9b, 18.L9b.1, 18.L10b-18.L10d, 18.L11, 18.L11b, then 18.L12 (config PRs from main, not stacked). Side rows from main: 18.L9c (TASK-145.7.11, after 18.L9b bakes), 18.L9d (TASK-199 offered severity levels as configuration, after 18.L9b merges).
- Program plan: TASK-145.7's plan (rules, PR table, domain gate) and the slice plans of 145.7.10, 145.9 and 145.12. Deletion-layer rule: decisions/migration.md step 5 (rides with 18.L9b).
- Branches: `stack-l2/<task-id>-<slug>`; side PRs `task-<id>-<slug>` from an up-to-date `main`.
- Planning: the agent plans each layer with the `implementation-planning` and `backlog-task-workflow` skills (directly or through the `task-planner` agent), writes it with `backlog task edit <id> --plan`, and stops for approval.
- Merges: squash, bottom-up, re-approval per layer after rebase; at least two stacked PRs open before any closes (stacked-pr-session skill); never merge the top layer while more layers are planned. Cutovers merge one at a time, each in a quiet window, each one git revert. 18.L9b.1 merges only after its exit criterion (7 days deployed, the post-deploy check recorded on TASK-145.7.10, no revert, one declare on the new path).
- Never stage: `backlog/docs/doc-11*`, `doc-15*`, `backlog/docs/stacks/doc-16*` (deleted locally once carried here), `backlog/archive/docs/doc-6*`, `doc-8*`, `doc-9*`, `CDS Incident Management Handbook.md`, `Incident Response Runbook.md`, `large-scale-incident-analysis.md`, `access-vs-team-analysis.md`, `coordinated-incidents-executive-briefing.md`, `task-168-*.md`.

## Layers

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| 18.L9b | TASK-145.7.10 declare cutover: /incident, the form, locale toggle, alert buttons, SEV0 (legacy left on disk for the revert; size exception) | `stack-l2/task-145.7.10-declare-cutover` | #1900 | merged | merged 2026-11-30 14:29 UTC (abeff06e), deployed 14:34 UTC; TASK-145.7.10 Done (human confirmed the deploy 2026-11-30). |
| 18.L9b.1 | TASK-145.7.10.1 delete the legacy declare, models/incidents.py, the L5r guard, dev add-incident/load-incidents (deletion only) | `stack-l2/task-145.7.10.1-delete-legacy-declare` | #1901 | in review | 2026-11-27 prepared (deletion only); rebased onto main after the #1900 squash, base main; gates green (mypy 32/10, pytest 8116 passed); ACs #1-#4 and #6 checked; #5 exit criterion open: earliest merge 2026-12-07 (deploy 2026-11-30 + 7 days), no revert, one declare (post-deploy check: the human's confirmation); never merged as the top layer. |
| 18.L10b | TASK-145.9.2 coordinator: capture and nudge | - | - | planned | plan approved 2026-11-30 (human), OQ1-OQ9 as recommended |
| 18.L10b.1 | TASK-145.9.2.1 registrar event listeners (dark) | `stack-l2/task-145.9.2.1-slack-events` | #1908 | in review | dark; gates green (mypy 32/10, pytest 8276 passed); ACs checked; Done ships with the PR |
| 18.L10b.2 | TASK-145.9.2.2 core ports (dark) | `stack-l2/task-145.9.2.2-capture-ports` | #1909 | in review | dark; gates green (mypy 32/10, pytest 8350 passed); ACs checked; Done ships with the PR |
| 18.L10b.3 | TASK-145.9.2.3 capture cutover | `stack-l2/task-145.9.2.3-capture-cutover` | #1912 | in review | production; record first, event_id claim, neutral lookup text; N10 fixed (kind a), N11 (no text: link) confirmed 2026-11-30; merges on its own day after 18.L9b.1 |
| 18.L10b.4 | TASK-145.9.2.4 nudge and ignore cutover | `stack-l2/task-145.9.2.4-nudge-cutover` | PR pending (human submits) | ready | production; gates green (mypy 32/10, pytest 8422 passed; 388 added production lines); ACs #1, #3, #4 checked; open: AC #2 (claim lifetime, Open decisions), Sentinel query check before merge; task stays In Progress; stays open until 18.L10c is submitted |
| 18.L10c | TASK-145.9.3 summarize moved into response (pure move, size exception) | `stack-l2/task-145.9.3-summarize-move` | - | planned (outline) | waits 145.9.2, 25.10.3 |
| 18.L10d | TASK-145.9.4 core security guard, transcript rendering, summarize command check | `stack-l2/task-145.9.4-guard-rendering` | - | planned (outline) | waits 145.9.3 |
| 18.L11 | TASK-145.12.2 list write-only; sheet import and dev incident commands deleted | `stack-l2/task-145.12.2-list-write-only` | - | planned (outline) | waits 145.7.10, 145.9.2; then 18.L12 (human reruns the job) |
| 18.L11b | TASK-145.12.3 list rebuild job; fills column F; deletes the channel-id fallback | `stack-l2/task-145.12.3-list-rebuild` | - | planned (outline) | waits 145.12.2; confirm nobody edits the sheet by hand |

## Position

- 18.L10b.4 is committed and submitted by the 2026-11-30 commands, above 18.L10b.3 (#1912), 18.L10b.2 (#1909), 18.L10b.1 (#1908) and 18.L9b.1 (#1901, base main). The stack then pauses for the side row 18.L9d (TASK-199, branch from main); its top PR stays open. Uncommitted: doc-17's citation edit (rides with Stack M).
- Fix due in 18.L9b.1 (#1901), never from a higher layer: its rebase duplicated two rows of tests/integration/legacy_surface/INVENTORY.md (`/sre` root and `/sre dev`). Keep the `/sre` root row naming TASK-37.6.2 and the `/sre dev` row that says load-incidents and add-incident are retired; delete the other two. 18.L10b.4 edits the kept `/sre dev` row.
- Attachment aliases: block and attachment actions share one id namespace, so the archive_channel aliases are carried by incident.response.archive_attachment and incident.response.ignore_attachment (TASK-145.13 deletes both).
- Baselines: after 18.L9b.1, 18.L10b.1 and 18.L10b.2 mypy 32/10. Import contracts 16 kept. Test seams 47 strict / 6 legacy after 18.L10b.4.
- Order coupling seen only in a targeted run: tests/modules/webhooks/ before test_webhook_route_payload_surface.py fails 4 payload pins; untouched by this stack, passes in the full suite's order (Lane B's area).
- Carried from doc-16: 18.L8 apply 2026-11-26 (upgraded 331, roles_mapped 17, pending 0; throttled at 2 WCU, raised to 100 for the last two runs, restored); the upgrade job is off (#1895). 18.L12 reruns it once TASK-145.12.2 is deployed (dry_run, apply, off; reports on TASK-145.13), with write capacity raised first or the on-demand billing task. With 18.L9b.1 merged no legacy writer is left.
- Tooling: `gh stack sync` aborts a rebase on conflict; use `gh stack rebase`, resolve, `gh stack rebase --continue`. Stash untracked files first, pop after. Before any push or PR command, `gh pr list --head <branch> --state all`.
- Background agents: none.

## Next actions

1. **human**: commit and submit 18.L10b.4 (the session's commands); answer Open decision 2.
2. **human** (2026-12-07 or later, no revert, one declare): after the INVENTORY.md fix in its layer, merge 18.L9b.1, then 18.L10b.1 and 18.L10b.2, each deployed.
3. **human**: merge 18.L10b.3 on its own day in a quiet window; 18.L10b.4 on another day, well away from 16:00 UTC, once 18.L10c is submitted above it and the Sentinel query check is done.
4. **agent**: after 18.L9d, plan 18.L10c (TASK-145.9.3) in full, or the row doc-11 names.

## Open decisions

1. Type-check tests? `[tool.mypy] exclude = ["^tests/"]` hides missed awaits and stale test stubs (69 pre-existing test-only errors in 6 files, found at L3b). Whether to open a task is the human's call; not part of this stack.
2. 18.L10b.4 AC #2: a completed claim lives `[coordination] record_ttl_seconds` (an hour), so a second run over an hour later the same UTC day could post again. Accept as documented (recommended; replicas run within seconds), or add a per-key lifetime as a follow-up under TASK-99.
3. 18.L10b.4 N12 (the Sentinel event follows a successful post) and N13 (a failed ignore tells the presser), both kind (a), added in the layer: approved (human, 2026-11-30).

## Planning queue

- Approved: 18.L9b (TASK-145.7.10, 2026-11-26), 18.L9b.1 (TASK-145.7.10.1, with it).
- Approved: 18.L10b (TASK-145.9.2, four layers, 2026-11-30).
- Outline only, plan in full at pickup: 18.L10c-18.L10d (TASK-145.9.3-145.9.4), 18.L11 (TASK-145.12.2), 18.L11b (TASK-145.12.3). Side: 18.L9c (TASK-145.7.11) after 18.L9b bakes; 18.L9d (TASK-199, created 2026-11-27 by the human's severity ruling) after 18.L9b merges.
