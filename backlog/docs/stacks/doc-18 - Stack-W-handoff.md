---
id: doc-18
title: Stack W handoff
type: guide
created_date: '2026-11-25T20:23:00Z'
updated_date: '2026-11-30T19:42:00Z'
---
## Stack

- Name: Stack W, webhooks dark chain (Lane B): the provisioned-content loader and the decisions/webhooks.md rewrite (TASK-37.1, merged), the event model and engines (TASK-37.2.1), the event-consumer extension point and the Slack poster (TASK-37.2.3), async ingest and the inbox (TASK-37.2.2), then sender kinds as content, the Notify handler and the incident alert consumer (TASK-37.3). Every layer is dark; production-changing slices are single PRs from `origin/main` (doc-11 rows 22.3a, 22.3b, 22.5 onward, 22.12a, 22.12b).
- doc-2 line: Wave 5, "Webhooks" (Stack W). doc-11 rows 22.1-22.4 and 22.2b, unit "Stack W"; side PRs 22.1a (TASK-25.8, before W4), 22.1d (TASK-196), 22.3a (TASK-37.2.4 inbox table, before 22.7), 22.3b (TASK-198 body cap, before 22.7), 22.12a and 22.12b (TASK-197.1 and 197.2 field encryption, before 22.13).
- Program plan: decisions/webhooks.md and the re-cut tasks; background in the TASK-168 research packet (untracked, `/workspace/task-168-webhooks-research-packet.md`). Content layout: `<root>/<owner>/<kind>/[<folder>/]<id>.yaml`, self-describing files, schemas at `app/content/schemas/<owner>/<kind>.json`, validator `python -m bin.check_content_schemas --root`.
- Trunk `main`. Worktree `/home/vscode/worktrees/sre-bot-webhooks` (Lane B; Lane A runs in `/workspace`, whose checked-out `main` is never touched; base on `origin/main`). Branches: stacked layers `stack-w/<task-id>-<slug>`; Lane B side PRs `task-<id>-<slug>` from `origin/main`.
- Planning: the agent plans each layer (plan-task skill), writes it with `backlog task edit <id> --plan`, and stops for approval.
- Merges: squash, bottom-up, re-approval per layer after rebase; never merge the top layer while more layers are planned. Every layer is dark: one git revert each.
- Task status: a layer is set Done once its PR is merged, every AC is checked and no human post-deploy step is open.
- Task files for side rows: tasks created at a layer's planning are committed in that layer's plan commit. A side-row session from `origin/main` brings its task file onto its branch with `git checkout <layer branch> -- "<task file>"` so the file ships with that PR; when the layer later rebases onto main, keep main's copy of that file.
- Never stage: `backlog/docs/doc-11*`, `doc-15*`, `doc-16*`, `task-168-webhooks-research-packet.md`, `task-168-webhooks-architecture-review.md` (all untracked in `/workspace` only; never copied here).

## Shared-machine rules (agreed with Lane A, 2026-11-25)

- Lane A runs in another VS Code window on this Codespace (`/workspace`). Every full mypy and full pytest runs under the shared lock, which waits while the other lane holds it:
  - `cd app && flock /tmp/sre-bot-heavy-gates.lock uv run mypy . --exclude '(?:^|/)\.venv(?:/|$)'`
  - `cd app && flock /tmp/sre-bot-heavy-gates.lock uv run pytest tests --ignore=tests/smoke` (in the background; wait for its notification)
  - Ruff, targeted tests and the make checks stay unlocked.
- Every git command block given to the human starts with a guard: `cd /home/vscode/worktrees/sre-bot-webhooks` and a check that the current branch is the expected one, stopping otherwise. (On 2026-11-25 a Lane A block ran in this worktree by mistake; it was undone.)
- decisions/migration.md coexistence rule 7 (Lane A PR #1888): a task id appears in a `.py` file only as `TODO(TASK-<id>)`, naming the task that removes or changes those lines; guarded by `make check-task-references` (CI step, baseline only ratchets down). Lane B code follows it; W1 adds no task id to any `.py` file.
- Shared files with #1888: `decisions/migration.md` (rule 7, its Checks line, a Changes line), `.github/workflows/ci_code.yml` and `app/Makefile` (#1888 adds a step and target after check-test-seams, the same spot as W1's content-schema ones: keep both, both targets in `.PHONY`). Whichever PR merges second rebases onto main and keeps both sides.
- W1 (#1889) merged the delivery-session skill files; `/workspace` holds no copies (checked 2026-11-27).

## Layers

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| W1 | TASK-37.1 provisioned-content loader, webhooks.md rewrite, task re-cut | `stack-w/task-37.1-content-loader` | #1889 | merged | merged 2026-11-27 (ba7e479b); TASK-37.1 and TASK-168 closed Done 2026-11-27 (committed with W3's plan commit) |
| W2 | TASK-37.2.1 event model, sender-kind content kind, engines, [webhooks] settings, Destination as a workplace reference | `stack-w/task-37.2.1-event-model` | #1891 | merged | merged 2026-11-27 (63ba6cd6); TASK-37.2.1 closed Done 2026-11-27 (committed on row 22.1a's branch `task-25.8-notify-outbound-client`) |
| W2b | TASK-37.2.3 event-consumer extension point, platform-neutral Slack poster, fallback rendering, Translator contract | `stack-w/task-37.2.3-event-consumers` | #1896 | in review (bottom open layer, targets main) | all 10 ACs checked; In Progress; submitted 2026-11-27 and retitled; rebased onto main e929cdc2 by hand 2026-11-30 (conflicts with TASK-25.8 in outbound-clients.md and webhooks.md, both sides kept); before that rebased onto main abeff06e by hand 2026-11-30; before that onto 776ba97d 2026-11-27 (`git rebase --onto origin/main 63ba6cd6`: `gh stack sync` could not find the base because the merged W2 ref predates its squash), no conflict; shares server/lifespan.py, server/plugins/extension_points.py, integrations/slack/client.py, contracts/i18n/translator.py and three ADRs with main (keep both sides on rebase) |
| W3 | TASK-37.2.2 async ingest: aws_sns and legacy_slack_json protocols, WebhookStore, the inbox on the records contract, inline processor, sweeper (built, not registered), route (not mounted) | `stack-w/task-37.2.2-async-ingest` | #1898 | in review | plan approved 2026-11-27 (D1-D20; one PR under a size-gate exception); plan commit 49f970e8, code commit 028c94f1; all 12 ACs checked, full mypy 33 pre-existing in untouched files, full pytest 8667 passed; In Progress; submitted 2026-11-27; rebased onto W2b 2026-11-27 (one conflict, the TASK-37.2.4 task file: main's copy kept per the side-row rule); rebased onto W2b 2026-11-30 (webhooks.md Changes, both sides kept); rebased again onto main 8233799d 2026-11-30, with a commit dropping the old-name TASK-198 copy (#1911 merged) |
| W4 | TASK-37.3 sender kinds as YAML, parity and injection tests, incident alert consumer | `stack-w/task-37.3-sender-kinds` | #1914 | in review | plan v2 approved 2026-11-30; implemented; pytest 8904 passed, mypy 33 pre-existing in untouched files; every AC checked (French approved by the human 2026-11-30); Done ships in its PR; loads content at boot; plan commit 68f88413 |
| W4b | TASK-37.3.1 Notify key-leak feature, its kind, the sensitive flag, handler results and steps | `stack-w/task-37.3.1-notify-key-leak` | set at submit | in review once submitted | plan v2 approved 2026-11-30 (R1-R5; one PR under a size exception); implemented in two commits (settings move, dark code); pytest 9034 passed and mypy 33 pre-existing before the rebase; every AC checked (French approved by the human 2026-11-30); Done ships in its PR; TASK-161 archived |

## Position

- Top of stack: `stack-w/task-37.3.1-notify-key-leak` (W4b), above W4 (#1914), W3 (#1898) and W2b (#1896, the bottom open layer, targeting main). W1 (#1889) and W2 (#1891) merged; main at 198f279f (#1915). The stack block of 2026-11-30 commits W4b, rebases W2b to W4b onto it by hand (conflicts only in the Changes lists of decisions/security.md and webhooks.md: union merge on decisions/*.md for that rebase, both sides kept) and submits W4b.
- When a merged layer's local ref predates its squash and `gh stack sync` reports it cannot determine the previous base: rebase the bottom open layer with `git rebase --onto origin/main <squash commit of the merged layer> <bottom branch>`, each layer above with `git rebase --onto <rebased layer below> <its old tip> <branch>`, then `gh stack push`.
- Rows 22.1a (#1905), 22.1d (#1910) and 22.3b (#1911) merged.
- Background agents: none.

## Next actions

1. **human**: W4b is the last planned layer. Review and merge bottom-up, one layer at a time with a re-approval after each rebase: #1896, #1898, #1914, then W4b. W4b itself closes the stack.
2. **agent**: row 22.5 (TASK-37.4.1, instance backfill), a single PR from origin/main once the stack has merged and the human evidence 1 to 7 is in; rows 22.12a and 22.12b (TASK-197) before 22.13.

## Open decisions

- None. TASK-37.3.1 Q1 (as S1) and R1-R5 approved 2026-11-30 (human).

## Planning queue

- Empty: every planned layer is on the stack.
