---
id: doc-20
title: Stack D handoff
type: guide
created_date: '2026-12-09T15:38:00Z'
updated_date: '2026-12-09T15:49:00Z'
---
## Stack

Stack D (declare speed), trunk `main`. It implements doc-11 row 18.L13 (TASK-207: announce and invite right after the channel exists; the record stays the commit point). It was formed on 2026-12-09 (human) from two single PRs from main (#1954, #1955) so that TASK-207.3 could be built before they merge. The layers keep their `task-207.x-...` branch names because their PRs were already open. GitHub stack: linked with `gh stack link` (PR numbers), with no local `gh stack` tracking.

## Layers

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | TASK-207.1 per-step durations in seconds | task-207.1-declare-timings | #1954 | in review | 0766e661 (review fix for Copilot's two threads, both resolved); base main 0522bbf4; Done in its commit; shares decisions/observability.md's Changes list with Lane B's #1953 (keep both) |
| 2 | TASK-207.2 modal kept open, updated by view id | task-207.2-declare-modal-in-place | #1955 | in review | cc7f29a8 (rebased onto layer 1, both sides kept; review commit for Copilot's two threads: modal updated only once invited, refreshed at the end); Done in its commit (AC #5: dev-workspace declare passed 2026-12-09); user announcement held for the combined one |
| 3 | TASK-207.3 early phase and Declare amendment | task-207.3-declare-early-phase | opened by tmp/task-207/stack-d-restack.zsh | in review | this branch's head; Done in its commit; decisions/incident-management.md Declare + Changes line (shared with #1951's Changes list and "Who may change what": keep both) |
| 4 | TASK-207.4 later phase concurrent, record writes serial | task-207.4-declare-later-concurrent | - | plan approved | gather(return_exceptions=True), set_reference serial, channel posts in today's order |

## Position

/workspace stays on main; the layers live only on the remote and in throwaway clones. The layers were built in /home/vscode/clones/stack-d-a (it may be deleted). No background agent is running.

## Next actions

1. **human**: run tmp/task-207/stack-d-restack.zsh. It force-pushes #1955 to layer 2 with a lease, pushes layer 3, sets #1955's base to layer 1, opens layer 3's PR and links the stack.
2. **human**: request reviews of #1954, #1955 and layer 3. Layers 1 and 2 may merge once reviewed, bottom first and each alone (outside 18.L12's report windows). Layer 3 stays the top and waits for TASK-207.4 to be submitted above it.
3. **agent**: after a production declare that follows #1954's deploy, record the before figure (tmp/task-207/declare-timings-read.zsh) on TASK-207. After layer 3 deploys, record the after figure, then post the combined user announcement.
4. **agent**: build TASK-207.4 on layer 3 (branch task-207.4-declare-later-concurrent, its plan in the task and tmp/task-207/plan.md).

## Open decisions

None.

## Planning queue

None: every layer's plan was approved on 2026-12-09.
