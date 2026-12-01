---
id: doc-19
title: Stack L2 handoff
type: guide
created_date: '2026-11-27T18:22:00Z'
updated_date: '2026-12-01T17:00:00Z'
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
| 18.L10b | TASK-145.9.2 coordinator of 18.L10b.1 to 18.L10b.4 | - | - | in review | plan approved 2026-11-30; Done ships with #1913; #1912 merged |
| 18.L10b.1 | TASK-145.9.2.1 registrar event listeners (dark) | `stack-l2/task-145.9.2.1-slack-events` | #1908 | merged | 2026-11-30 19:16 UTC (8233799d); task Done |
| 18.L10b.2 | TASK-145.9.2.2 core ports (dark) | `stack-l2/task-145.9.2.2-capture-ports` | #1909 | merged | 2026-11-30 20:13 UTC (05f4a34f); task Done |
| 18.L10b.3 | TASK-145.9.2.3 timeline capture cutover | `stack-l2/task-145.9.2.3-capture-cutover` | #1912 | merged | 2026-11-30 22:34 UTC (74c042a7), deployed; task Done |
| 18.L10b.4 | TASK-145.9.2.4 nudge and ignore cutover | `stack-l2/task-145.9.2.4-nudge-cutover` | #1913 | in review | bottom open layer, base main, 867b54d8; its Copilot thread is resolved; needs an approval; merges on its own day, away from 16:00 UTC; Done ships with the PR |
| 18.L10c | TASK-145.9.3 summarize moved into response (pure move, size exception) | `stack-l2/task-145.9.3-summarize-move` | #1920 | in review | 7d455744; checks green; its Copilot threads are resolved; merges after #1913; Done ships with the PR |
| 18.L10d | TASK-145.9.4 coordinator of 18.L10d.1 to 18.L10d.3 | - | - | in progress | plan and two layers approved 2026-12-01; OQ1 (a), the button; ruling comment on the task |
| 18.L10d.1 | TASK-145.9.4.1 core security guard and transcript rendering (no behaviour change) | `stack-l2/task-145.9.4.1-guard-rendering` | #1921 | in review | 6bcd3420, above #1920; checks green, no review thread; merges after #1920 and once 18.L10d.2 is submitted; Done ships with the PR |
| 18.L10d.2 | TASK-145.9.4.2 summarize: command check, confirmation button, reply languages, confirmation event in the core guard | `stack-l2/task-145.9.4.2-summarize-check` | - | ready | implemented 2026-12-01, gates green; not submitted yet; production cutover, its own quiet day; top layer until 18.L10d.3 is submitted; user announcement and change notice in the PR body; Done ships with the PR |
| 18.L10d.3 | TASK-145.9.4.3 organisation switch for AI on security incidents | - | - | planned (outline) | after 18.L10d.2, before TASK-145.11; default confirm; straight after 18.L10d.2 and set to off if the security officer says not approved |
| 18.L11 | TASK-145.12.2 list write-only; sheet import and dev incident commands deleted | `stack-l2/task-145.12.2-list-write-only` | - | planned (outline) | after 18.L10d in the stack |
| 18.L11b | TASK-145.12.3 list rebuild job; fills column F; deletes the channel-id fallback | `stack-l2/task-145.12.3-list-rebuild` | - | planned (outline) | after 18.L11; confirm nobody edits the sheet by hand |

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

- 2026-12-01, main 74c042a7: the open layers are #1913 (base main, 867b54d8), #1920 (7d455744) and #1921 (6bcd3420); all three and 18.L10d.2's tree trial-merge clean on main. #1888 conflicts with the 18.L10d.2 tree in 11 files, the same as before.
- After a layer merges GitHub rebases the stack itself, leaving local branches stale with the same trees. `gh stack rebase` then stops with 'could not determine the previous base', so the rebase is plain git in two steps, pushed with `gh stack push`.
- /workspace is on `stack-l2/task-145.9.4.2-summarize-check`, above 6bcd3420 (#1921). This doc and doc-17 are uncommitted: this one ships with the 18.L10d.2 commit, doc-17 with the next Stack M commit.
- The working copy of this doc starts from #1913's version, not main's. To move to a Stack L2 branch: copy it aside, `git restore` it, `git switch`, copy it back.
- 2026-11-30: INVENTORY.md was repaired in the layers that broke it; no duplicated rows after the rebase onto 198f279f.
- Attachment aliases: block and attachment actions share one id namespace, so the archive_channel aliases are carried by incident.response.archive_attachment and incident.response.ignore_attachment (TASK-145.13 deletes both, and the alert-button alias).
- Baselines: mypy 32/10; import contracts 16 kept; test seams 41 strict / 4 legacy from 18.L10d.1 up (5 legacy in 18.L10c) (47 / 6 below).
- Order coupling seen only in a targeted run: tests/modules/webhooks/ before test_webhook_route_payload_surface.py fails 4 payload pins; passes in the full suite's order (Lane B's area).
- The upgrade job is off (#1895); no legacy writer is left. 18.L12 reruns it, with write capacity raised first or the on-demand billing task (reports on TASK-145.13).
- Tooling: `gh stack sync` aborts a rebase on conflict; use `gh stack rebase`, resolve, `gh stack rebase --continue`. It refuses untracked files: exclude them through core.excludesFile for that shell, never stash them. Before any push or PR command, `gh pr list --head <branch> --state all`.
- Background agents: none.

## Next actions

1. **human**: commit and submit 18.L10d.2 (the block of 2026-12-01); then `gh stack add stack-l2/task-145.9.4.3-security-ai-switch`.
2. **human**: review of #1913, #1920, #1921, then 18.L10d.2. Merge #1913 on its own day, away from 16:00 UTC; #1920 after it; #1921 after that, once 18.L10d.2 is submitted. 18.L10d.2 waits for 18.L10d.3 above it, then its own quiet day.
3. **human**: ask the security officer whether the configured model is approved for security incidents (18.L10d.3).
4. **agent**: plan 18.L10d.3 (TASK-145.9.4.3) in full and stop for approval.

## Open decisions

1. Type-check tests? `[tool.mypy] exclude = ["^tests/"]` hides missed awaits and stale test stubs (69 pre-existing test-only errors in 6 files, found at L3b). Whether to open a task is the human's call; not part of this stack.
2. 18.L10b.4 AC #2: a completed claim lives `[coordination] record_ttl_seconds` (an hour), so a second run over an hour later the same UTC day could post again. Accepted as documented (human, 2026-11-30).
3. 18.L10b.4 N12 (the Sentinel event follows a successful post) and N13 (a failed ignore tells the presser), both kind (a), added in the layer: approved (human, 2026-11-30).

## Planning queue

- 18.L10d.3 is an outline, plan in full at pickup.
- Outline only, plan in full at pickup: 18.L11 (TASK-145.12.2), 18.L11b (TASK-145.12.3).
