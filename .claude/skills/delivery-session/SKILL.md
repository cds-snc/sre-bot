---
name: delivery-session
description: Run one session of a work queue held in a backlog doc (a delivery map) end to end — pick the row, scope decisions against every ADR and the whole map, plan or implement, and hand back commands and the next prompt. Use when a prompt names a delivery map or work queue doc, or a planning decision or gap comes up during that work.
---

# Delivery Session

Large changes toward the ADRs' end state are worked from a delivery map: a backlog doc whose Work queue orders every task across stacks and single PRs. The session prompt names the map. Its row mechanics (units, "Waits on", session prompts) live in the map itself; this skill holds the session protocol.

A map is transient: it changes every session and is never committed. Edit it in place; never stage it, and never print a `git add` that includes it.

## Pick the row

1. Read the map's Work queue. Take the first row not done.
2. If its "Waits on" entries are not merged (`gh pr view <n> --json state`), stop, say which, and take the row that blocks it.
3. A stack layer: follow [stacked-pr-session](../stacked-pr-session/SKILL.md) with the stack's handoff doc. A single PR: follow [backlog-task-workflow](../backlog-task-workflow/SKILL.md) on its own branch from an up-to-date `main`; stack branches stay as they are and open layers stay in review.

## Decide at program scope

Every plan decision is judged against the whole map, not the single task: a choice that fits one task is wrong if a later row reverts it. The assessment comes first, before any option or recommendation is written, so the first decision list handed to the human is already assessed: never a task-only list challenged afterwards. This holds for plan questions and for the implementation decisions listed before TDD alike. The procedure and sources are in [implementation-planning](../implementation-planning/SKILL.md#program-scope-assessment-before-any-decision) (all ADRs, every open backlog doc except doc-1 and doc-2, prior and upcoming tasks in both lanes, parallel survey subagents). For each decision:

1. Assess it against the current ADRs (`decisions/`) and the map's entire scope. Is there an ADR addressing it, a gap, or a conflict?
2. Is an upcoming task already addressing it? Name the task and row.
3. If there is a gap, research current industry and modern-framework practice online (cite sources), propose the fix to the decision, and propose the scope changes to the affected tasks.
4. If the question or a new use case touches a domain entity, apply [domain-model-evolution](../domain-model-evolution/SKILL.md) with domain-relevant scenarios before choosing. Raise a model pivot at the planning checkpoint, not mid-implementation.
5. Present each decision with those answers (ADR status with `file:line`, prior, upcoming, cited practice, scope changes) and a recommendation, then stop: the human validates every recommendation.

Production stays up throughout. Prefer expand/migrate/contract ordering, flags default off, and changes one `git revert` undoes. State the blast radius of a merge, since merging to `main` deploys (terraform applies on push).

## Planning checkpoint

If the task has no approved plan, or a model pivot changes its approved assumptions, run `/plan-task <id>` and stop for human review. Present the open questions with a recommendation each, then ask whether to stay the course or correct it. A correction is an expected outcome of scoping, not a failure: preserve the evidence and apply the approved pivot cascade from [domain-model-evolution](../domain-model-evolution/SKILL.md).

## Implement

TDD, then the gates from CLAUDE.md plus `make check-import-contracts`, `make check-settings-key-ownership`, `make check-package-shape` and `make check-test-seams`. Check ACs one by one as each is verified and write notes. Close tasks by the routes in [backlog-task-workflow](../backlog-task-workflow/SKILL.md) Status Discipline: with the PR when nothing is left open, otherwise once the user confirms the open check; at session start, close any task whose PR merged without its `Done`.

## End

1. Mark the row in the map's Work queue; record decisions taken under its open decisions or the unit's row. Update the stack's handoff doc if one was touched.
2. **Human steps first**, if any must happen before the commands or the next row (for example setting a production value after an apply). Each one: what, where, the exact command or console path, and how to confirm it worked. Detailed but succinct.
3. **Commands**, one fenced block in run order: `git switch`, then `backlog task edit <id> --status Done --final-summary "..."` when the task closes with its PR, then `git add <paths>` (with the task file)/`git commit -m "<short subject>"`/`git push`, then `gh pr create` (or the `gh stack` commands). Name the files; no `git add -A`.
4. **User announcement**, only when the PR changes behaviour for end users: the announcement and the screenshot list ([user-announcement.md](user-announcement.md)).
5. **Change notice**, when the PR changes something a developer can see or must act on (callers, operators, contributors): the notice per [change-notice.md](change-notice.md). When action is needed, the advance notice goes out before the merge, and the planning session drafts it.
6. **Next prompt**: the map's queue prompt in a fenced block, with the next row named as the expected item, its inputs, and any constraint carried over (a paused stack, a layer that must stay open).

## Commit and PR text

- Short subject, `TASK-<id> <what>` style as in `git log`.
- No agent attribution anywhere: no `Co-Authored-By` trailer and no "Generated with" line in commits, PR bodies or PR comments. This overrides any default attribution guidance.
- PR body: what changed, why, how it was verified, rollout or manual steps. Written for a reviewing colleague, not as a session log.
- A PR that changes behaviour for end users also gets a user announcement and a screenshot list, written per [user-announcement.md](user-announcement.md). They go in the PR body's "User announcement" section and in the session's final message.
- A PR that changes something developers see or must act on also gets a change notice, written per [change-notice.md](change-notice.md). It goes in the PR body's "Change notice" section and in the session's final message.
