---
id: doc-19
title: Stack L2 handoff
type: guide
created_date: '2026-11-27T18:22:00Z'
updated_date: '2026-12-07T23:30:00Z'
---
## Stack

- Name: Stack L2, the remainder of Stack L (doc-16, finished at L6a on 2026-11-25): the declare cutover and its deletion layer, then timeline capture and the stale nudge, summarize, and the list sheet as a write-only projection. Trunk: `main`; `gh stack init` on main 3c196467 (#1897), 2026-11-27.
- doc-2 line: "Legacy rebuild by surface"; doc-11 rows 18.L9b, 18.L9b.1, 18.L10b-18.L10d.3, 18.L11, 18.L11b, then 18.L12 (config PRs from main, not stacked). Side rows, each a single PR from main and not a layer, are in their own table below.
- Program plan: TASK-145.7's plan (rules, PR table, domain gate) and the slice plans of 145.7.10, 145.9 and 145.12. Deletion-layer rule: decisions/migration.md step 5 (rides with 18.L9b).
- Branches: `stack-l2/<task-id>-<slug>`; side PRs `task-<id>-<slug>` from an up-to-date `main`.
- Planning: the agent plans each layer with the `implementation-planning` and `backlog-task-workflow` skills (directly or through the `task-planner` agent), writes it with `backlog task edit <id> --plan`, and stops for approval.
- Merges: squash, bottom-up, re-approval per layer after rebase; at least two stacked PRs open before any closes (stacked-pr-session skill); never merge the top layer while more layers are planned. Cutovers merge one at a time, each in a quiet window, each one git revert. The order across both lanes is doc-11, "Where things stand".
- Never stage: `backlog/docs/doc-11*`, `doc-15*`, `backlog/docs/stacks/doc-16*` (deleted locally once carried here), `backlog/archive/docs/doc-6*`, `doc-8*`, `doc-9*`, `CDS Incident Management Handbook.md`, `Incident Response Runbook.md`, `large-scale-incident-analysis.md`, `access-vs-team-analysis.md`, `coordinated-incidents-executive-briefing.md`, `task-168-*.md`.

## Layers

Bottom first. A layer is one task, one branch, one PR.

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| 18.L9b | TASK-145.7.10 declare cutover: /incident, the form, locale toggle, alert buttons, SEV0 | `stack-l2/task-145.7.10-declare-cutover` | #1900 | merged | 2026-11-30 14:29 UTC (abeff06e), deployed; task Done |
| 18.L9b.1 | TASK-145.7.10.1 delete the legacy declare, models/incidents.py, the L5r guard, dev add-incident/load-incidents | `stack-l2/task-145.7.10.1-delete-legacy-declare` | #1901 | merged | 2026-11-30 19:01 UTC (df36c1d7); the 7 days waived by the human; task Done, its task file ships with #1917 |
| 18.L10b | TASK-145.9.2 coordinator of 18.L10b.1 to 18.L10b.4 | - | - | merged | 2026-12-01; Done on main with #1913 |
| 18.L10b.1 | TASK-145.9.2.1 registrar event listeners (dark) | `stack-l2/task-145.9.2.1-slack-events` | #1908 | merged | 2026-11-30 19:16 UTC (8233799d); task Done |
| 18.L10b.2 | TASK-145.9.2.2 core ports (dark) | `stack-l2/task-145.9.2.2-capture-ports` | #1909 | merged | 2026-11-30 20:13 UTC (05f4a34f); task Done |
| 18.L10b.3 | TASK-145.9.2.3 timeline capture cutover | `stack-l2/task-145.9.2.3-capture-cutover` | #1912 | merged | 2026-11-30 22:34 UTC (74c042a7), deployed; task Done |
| 18.L10b.4 | TASK-145.9.2.4 nudge and ignore cutover | `stack-l2/task-145.9.2.4-nudge-cutover` | #1913 | merged | 2026-12-01 16:12 UTC (8d15ec2b); tasks 145.9.2.4 and 145.9.2 Done on main |
| 18.L10c | TASK-145.9.3 summarize moved into response (pure move, size exception) | `stack-l2/task-145.9.3-summarize-move` | #1920 | merged | 2026-12-01 (09614524), build and deploy run succeeded; task Done |
| 18.L10d | TASK-145.9.4 coordinator of 18.L10d.1 to 18.L10d.3 | - | - | merged | Done on main with #1924 |
| 18.L10d.1 | TASK-145.9.4.1 core security guard and transcript rendering (no behaviour change) | `stack-l2/task-145.9.4.1-guard-rendering` | #1921 | merged | 2026-12-01 (ea3cd4f0); task Done |
| 18.L10d.2 | TASK-145.9.4.2 summarize: command check, confirmation button, reply languages, confirmation event in the core guard | `stack-l2/task-145.9.4.2-summarize-check` | #1923 | merged | 2026-12-01 (0c771ef6), deployed; task Done |
| 18.L10d.3 | TASK-145.9.4.3 organisation switch for AI on security incidents | `stack-l2/task-145.9.4.3-security-ai-switch` | #1924 | merged | 2026-12-01 22:03 UTC (8a1f946a); task Done on main |
| 18.L11 | TASK-145.12.2 retire /sre incident list and stale (the list sheet is write-only) | `stack-l2/task-145.12.2-list-write-only` | #1929 | merged | ed9d1256 on main; task Done with the PR |
| 18.L11.1 | TASK-145.12.4 delete /sre dev incident and db_operations.py | `stack-l2/task-145.12.4-delete-dev-incident` | #1935 | merged | 2026-12-07 as 6f8551a8; task Done with the PR |
| 18.L11.2 | TASK-145.12.6 list columns F-J from the record, key in column K (production-changing) | `stack-l2/task-145.12.6-list-columns` | #1942 | in review | bottom layer (base main 801cad68), below #1940; implemented 2026-12-07 (f96cd30f), gates green (pytest 9307); opened by tmp/task-145.12.6/restack.zsh; 2026-12-08 Copilot's two threads fixed in a second commit (update_times writes F:J only on a keyed row; F:J number formats on every live write), delivered by tmp/task-145.12.6/review.zsh; merges alone; AC #7 (the next declare's row) keeps it In Progress after the deploy |
| 18.L11b | TASK-145.12.3 list rebuild job (dark), eleven columns | `stack-l2/task-145.12.3-list-rebuild` | #1940 | in review | above 18.L11.2, reworked (plan v3 delta): key K, an id in F moves to K, time formats in the swap; gates green (pytest 9369); rebuilt above #1942's review commit on 2026-12-08; AC #2 (human runs, Sheet1 protection) keeps it In Progress |
| 18.L11b.1 | TASK-145.12.5 delete the list's channel-id fallback | - | - | planned | after the first production apply of 18.L11b has filled column K; plan in full at pickup |

## Side rows (single PRs from main, not layers)

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| 18.L9b.0 | TASK-145.7.13 Notify management placement SSM name | - | #1897 | merged | 2026-11-27 |
| 18.L10a | TASK-145.9.1 report timeline in core | - | #1873 | merged | 2026-11-19; task In Progress on a human check |
| 18.L9d | TASK-199 offered severity levels | `task-199-offered-severities` | #1915 | merged | 2026-11-30 19:35 UTC (198f279f); task Done |
| 18.L9c | TASK-145.7.11 alert buttons post the new callback id | `task-145.7.11-alert-button-producer` | #1917 | merged 2026-11-30 (a72a7f7a) | 22.8 (Lane B) unblocked |
| 18.L9e | TASK-201 local DynamoDB tables match terraform | `task-201-local-dynamodb-tables` | #1919 | merged 2026-11-30 (156b9d87) | touches no file of an open Stack L2 layer; Done ships with the PR |
| 18.L12 | legacy upgrade job rerun in production (config PRs: dry_run, apply, off) | - | - | planned | human runs it once TASK-145.12.2 is deployed |

## Position

- 2026-12-07 (end): main 801cad68 (#1937); #1935 (18.L11.1) merged as 6f8551a8 and GitHub rebased #1940 onto it (04135129, same patch). The restack block put 18.L11.2 (#1942) on main 801cad68 and #1940 above it, as a new two-layer stack; on 2026-12-08 #1942 gained a review commit and #1940 was rebuilt above it. Stack M's M3b #1938 conflicts with #1935 (now on main): it needs a rebase delivered as a bundle.
- 18.L11b is dark: the job registers only when `[incident_response] list_rebuild_mode` is not `off`, and every environment resolves `off`. The human runs: local dry run then apply on the dev sheet, a production.toml PR to `dry_run`, read `incident_list_rebuild_report`, a PR to `apply` (left on, daily), then protect Sheet1 by hand (Restrict who can edit).
- Baselines: mypy 30/9 from 18.L11 up (the identical 30 at 28b14fb4 and at 18.L11b's head, checked in a throwaway clone); test seams 41 strict / 4 legacy; aws_platform seam 8 consumers (no incident entry from 18.L11.1 up).
- Attachment aliases: the archive_channel aliases are carried by incident.response.archive_attachment and incident.response.ignore_attachment (TASK-145.13 deletes both, and the alert-button alias).
- Order coupling seen only in a targeted run: tests/modules/webhooks/ before test_webhook_route_payload_surface.py fails 4 payload pins; passes in the full suite's order (Lane B's area).
- The upgrade job is off; no legacy writer is left. 18.L12 reruns it once TASK-205 (incident tables on-demand) is deployed (reports on TASK-145.13).
- Tooling: `gh stack sync` aborts a rebase on conflict; `gh stack rebase` refuses untracked files (core.excludesFile for that shell; never stash them). Before any push or PR command, `gh pr list --head <branch> --state all`. Check runs are not visible from the Codespace token (every PR reads 0); production's deployed merge is `GET https://sre-bot.cdssandbox.xyz/version`.
- Background agents: none.

## Next actions

1. **human**: run tmp/task-145.12.6/review.zsh (pushes #1942's review commit and #1940 rebuilt above it, replies to and resolves the two Copilot threads).
2. **human**: review and merge #1942 (18.L11.2) alone; after its deploy, check that the next declared incident's row has the id in K and F empty (AC #7). Then review #1940; it may merge once approved (dark).
3. **human**, after 18.L11b deploys: the runs named under Position, recording each `incident_list_rebuild_report` on TASK-145.12.3; the agent then checks AC #2 and closes the task.
4. **agent**: 18.L11b.1 (TASK-145.12.5) once the first production apply has filled column K. TASK-205 (incident tables on-demand) is a single PR from main that 18.L12 waits on.
5. **human**: ask the security officer whether the configured model is approved for security incidents; not approved: a one-line production.toml PR (`security_incident_ai = "off"`); #1924 is deployed.

## Open decisions

1. Type-check tests? `[tool.mypy] exclude = ["^tests/"]` hides missed awaits and stale test stubs (69 pre-existing test-only errors in 6 files, found at L3b). Whether to open a task is the human's call; not part of this stack.
2. 18.L10b.4 AC #2: a completed claim lives `[coordination] record_ttl_seconds` (an hour), so a second run over an hour later the same UTC day could post again. Accepted as documented (human, 2026-11-30).
3. 18.L11 (TASK-145.12.2): settled by the human on 2026-12-01: retired by usage, split, AC moves, 18.L12 waits on TASK-205.
6. 18.L11.2 (TASK-145.12.6), human 2026-12-07: the list's F to J are start-of-impact, detection, end-of-impact, TTR and TTD, projected from the record (nothing filled by hand); the key moves to a visible column K (developer metadata rejected: 30,000 characters per spreadsheet); lookup K, then an id in F, then channel.
5. 18.L11b (TASK-145.12.3), human 2026-12-07: the sheet is read-only to people (hand edits happened but are not supposed to); the rebuild is a standing daily job left at apply in production, keeps rows in position, leaves unkeyed rows and refuses to append while any remain; Sheet1 is protected by hand after the first apply; the channel-id fallback's deletion is TASK-145.12.5 (row 18.L11b.1).
4. 18.L10b.4 N12 (the Sentinel event follows a successful post) and N13 (a failed ignore tells the presser), both kind (a), added in the layer: approved (human, 2026-11-30).

## Planning queue

- Outline only, plan in full at pickup: 18.L11b.1 (TASK-145.12.5).
