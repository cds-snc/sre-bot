---
id: doc-20
title: Stack D handoff
type: guide
created_date: '2026-12-09T15:38:00Z'
updated_date: '2026-12-09T17:54:00Z'
---
## Stack

Stack D (declare speed), trunk `main`. It implements doc-11 row 18.L13 (TASK-207: announce and invite right after the channel exists; the record stays the commit point). It was formed on 2026-12-09 (human) from two single PRs from main (#1954, #1955) so that TASK-207.3 could be built before they merge. The layers keep their `task-207.x-...` branch names because their PRs were already open. GitHub stack: linked with `gh stack link` (PR numbers), with no local `gh stack` tracking. Each layer merges alone, bottom first (doc-11 rulings).

## Layers

| # | Task | Branch | PR | State | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | TASK-207.1 per-step durations in seconds | task-207.1-declare-timings | #1954 | merged | 2026-12-09 17:00 UTC (7d198bfa), deployed |
| 2 | TASK-207.2 modal kept open, updated by view id | task-207.2-declare-modal-in-place | #1955 | merged | 2026-12-09 17:33 UTC (2e6eace5), deployed; user announcement held for the combined 207.2/207.3 one |
| 3 | TASK-207.3 early phase and Declare amendment | task-207.3-declare-early-phase | #1956 | in review | a24cfe5a on 2e6eace5; Done in its commit; decisions/incident-management.md Declare + Changes line (shared with #1951's Changes list: keep both) |
| 4 | TASK-207.4 later phase concurrent, record writes serial | task-207.4-declare-later-concurrent | opened by the session's commands | in review | on layer 3; Done in its commit with TASK-207's own edits (In Progress, AC #10 figures open); incident-management.md Declare paragraph and a Changes line after 207.3's |

## Position

/workspace stays on main; the layers live only on the remote and in throwaway clones. Layer 4 was built in /home/vscode/clones/stack-d-207-4 (it may be deleted once pushed). No background agent is running.

## Next actions

1. **human**: push layer 4 and open its PR on layer 3 (the commands in the session's final message), then link it into the stack.
2. **human**: reviews of #1956 and layer 4. #1956 may merge once layer 4 is submitted; then GitHub rebases layer 4 onto main (move local refs only). Layer 4 then merges alone.
3. **agent**: record TASK-207's before figure from a production declare that runs before #1956 deploys, if one happens; else propose the dev-workspace fallback for a ruling. After #1956 and layer 4 deploy, record the after figure (`zsh /workspace/tmp/task-207/declare-timings-read.zsh`, now with duration_s), check TASK-207 AC #10 and close TASK-207; then the combined 207.2/207.3 user announcement goes out.

## Open decisions

None.

## Planning queue

None: every layer's plan was approved on 2026-12-09. The stack finishes with layer 4.
