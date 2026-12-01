---
id: TASK-145.10.3.1
title: >-
  Task ids in code are removal markers only: the task-reference guard and rule
  7, split out of the M2b layer
status: Done
assignee: []
created_date: '2026-12-01T17:32:00Z'
updated_date: '2026-12-01T18:22:00Z'
labels:
  - incident
  - tooling
dependencies: []
references:
  - decisions/migration.md
  - decisions/testing.md
  - .claude/skills/stacked-pr-session/SKILL.md
parent_task_id: TASK-145.10.3
priority: medium
ordinal: 565000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18b.0 (human, 2026-12-01). The second commit of PR #1888 (ce4be625) adds a repo-wide rule and CI guard that have nothing to do with the postmortem layer. Land them as one PR from main so the rule applies to every branch now and #1888 gets smaller. Contents: bin/check_task_references.py with its tests and Makefile/CI wiring, the baseline reseeded once from main, migration.md rule 7, the CLAUDE.md and python-quality-gates lines, and the dark-layer merge exception in the stacked-pr-session skill. Not here: ce4be625's postmortem docstring edits, which stay with #1888. No runtime code changes.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 make check-task-references passes on main's tree and fails when a .py file under app/ gains a task id outside a TODO(TASK-<id>) marker; tests cover the marker, a bare id, a stale entry, an excluded file and --print-entries
- [x] #2 The baseline is seeded once from main's tree, ids already on main included (features/incident/core/api.py among them); no entry is added by hand
- [x] #3 ci_code.yml runs the guard, and the Makefile .PHONY line keeps every existing target and gains check-task-references
- [x] #4 The stacked-pr-session skill states the dark-layer merge exception in Rules and the new-stack step in End, and its other rules are unchanged
- [x] #5 The guard run on PR #1924's tree reports nothing new
- [x] #6 ruff, mypy (no new errors), make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-fake-coverage and pytest tests --ignore=tests/smoke pass
- [x] #7 TODO(TASK-<id>) is the only accepted form; an owner docstring of a legacy conftest fixture is reported like any other mention (the existing ones are grandfathered) and check-test-seams is unchanged
- [x] #8 decisions/migration.md has rule 7 with TODO(TASK-<id>) as its one accepted form, its Checks line and its Changes line; CLAUDE.md and the python-quality-gates skill state the rule and list the check
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-01 (human) with one condition: revert no earlier guard decision and do not relax the stance. D1 and D3 were corrected for it before implementation.

Planned 2026-12-01 against main 0c771ef6, branch task-145.10.3.1-task-id-guard. Source: ce4be625 (second commit of PR #1888), read with git show; nothing is cherry-picked. Single PR, no runtime code.

## Evidence (guard from ce4be625 run on extracted trees)

| Tree | Entries | New against main |
| --- | --- | --- |
| main 0c771ef6 | 94 mentions in 66 files | - |
| #1924 (5800baff) | 94 | none |
| Lane B branch task-37.4.1.1-upgrade-dry-run (ea3cd4f0) plus its uncommitted work | 94 | none |
| #1888 (ce4be625, old base) | 97 | 13, all in files Stack L2 has since cleaned or deleted ids from; none in postmortem files |
| #1799, #1415 (added diff lines only) | - | none |

- #1888's baseline (97 in 69 files) is out of date: 13 entries are gone from main and 10 are new on it (5 of them the postmortem ids M1 and M2a left; 5 in legacy pins).
- Pre-existing ids in features/incident/core/api.py that the seed names: TASK-145.13, TASK-165.1, TASK-83.6.
- ce4be625's core/api.py edit touches a docstring #1888 itself adds: it stays with #1888.

## Decisions

D1. **TODO(TASK-<id>) is the only accepted form, as ruled 2026-11-25.** The first version of this plan also accepted the 'Owning rebuild task: TASK-<id>' docstring that check-test-seams requires in legacy conftest fixtures. That was a permanent second form, a relaxation, and not needed: the existing owner lines are grandfathered mentions that leave with TASK-145.11, 145.13 and 37.4, and a new named seam is already covered by migration.md rule 3's named expand-step exception (the plan-named entry is added in the pin task's own PR, in each baseline it trips). The one open pin task that could need it is TASK-36.1.3. check-test-seams is unchanged. Seed: 94 mentions in 66 files.
D2. **No exemption for open stack branches.** No open branch adds an id. A later id is rewritten in its own branch.
D3. **Rule 7 keeps 'Test docstrings carry no task id at all'.** Only its citation changes: testing.md does not say it; CLAUDE.md (Testing) and the testing-standards skill do. The first version of this plan dropped the sentence.
D4. **TASK-145.10.1 and TASK-193 close with this PR** (Status Discipline: merged without carrying Done). 145.10.1: #1884 merged 2026-11-25, ACs 1-5 checked, no human check in its notes. 193: #1887 merged 2026-11-25, ACs 1-7 checked; its only "human after merge" line is the production language order, a later configuration choice and not a check of this task (the closing note keeps it). Final summaries reuse #1888's wording.
D5. **Text corrections when porting**: rule 7's Changes line is dated 2026-12-01 and names TASK-145.10.3.1; the baseline header says the same. The baseline is produced by --print-entries, never typed. Add check-task-references to .PHONY beside every existing target, check-content-schemas and export-content-schemas included.
D6. **No change to the delivery-session skill's gate list**: python-quality-gates lists the check and CI runs it.

## Steps

1. Tests first: app/tests/unit/bin/test_bin_task_references_check.py from ce4be625, plus: an owner docstring in tests/integration/legacy_surface/conftest.py is reported like any other mention; a failure names the baseline file and the remediation. Run: they fail (no module).
2. app/bin/check_task_references.py from ce4be625, unchanged in behaviour.
3. app/bin/freeze_guard.py: consumer list in the docstring.
4. app/Makefile target and .PHONY; .github/workflows/ci_code.yml step "Task reference freeze check" after "Test seam freeze check".
5. app/bin/baselines/task_references.txt: header plus --print-entries output, seeded last, from this branch's tree.
6. decisions/migration.md: rule 7, one Checks line, one Changes line. Rule 7 is ce4be625's text with the D3 citation.
7. CLAUDE.md "Comments" bullet and .claude/skills/python-quality-gates/SKILL.md (guard list with check-content-schemas added, task-id paragraph).
8. .claude/skills/stacked-pr-session/SKILL.md:
   - Rules, new bullet after "Keep the top layer open": "Dark-layer exception (human, 2026-12-01): a finished dark layer (nothing in production calls it) may merge alone, as the stack's only open layer, when work on the next layer is not about to start and the layer is approved before the next one is submitted. That closes the stack, and the next layer opens a new one from an up-to-date main (gh stack init). If the next layer is submitted first, it goes above and the ordinary rule applies." The "Never print a merge command" sentence gains "except under the dark-layer exception".
   - End step 3, new bullet: "if the stack closed under the dark-layer exception: git switch main, git pull --ff-only, then gh stack init <next-layer branch>, in place of the three commands above."
9. Close TASK-145.10.1 and TASK-193 (D4).
10. Gates: ruff; the targeted test; make check-task-references, check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-fake-coverage; then full mypy and full pytest once each under the shared lock. Rerun the guard on #1924's tree, with the final script and baseline.

## AC traceability

| AC | Steps | Test or evidence |
| --- | --- | --- |
| 1 | 1, 2, 5 | test_bin_task_references_check.py; make check-task-references |
| 7 | 1, 2 | owner-docstring test (reported) |
| 2 | 5 | diff of the baseline body against --print-entries is empty |
| 3 | 3, 4 | workflow step; .PHONY diff adds exactly one target |
| 8 | 6, 7 | review of the three texts |
| 4 | 8 | review of the skill diff |
| 5 | 10 | final guard run on the #1924 tree |
| 6 | 10 | gate outputs |

Failure and boundary cases: net-new id fails with exit 1; stale entry never fails; an id at the end of a sentence stays whole; a file inside EXCLUDED_FILES is skipped. Authorization and idempotency: none (a read-only text scan). Domain-model gate: not applicable, no entity changes.

## Row 18b.1 (the #1888 rebase) afterwards

Its second commit becomes the postmortem docstring edits only, plus the core/api.py line, the postmortem conftest line, its task notes and doc-17. For the guard script, its tests, freeze_guard.py, Makefile, ci_code.yml, CLAUDE.md, the quality-gates skill, migration.md, and the TASK-145.10.1 and TASK-193 files, take main's version. The baseline takes main's version, then loses the postmortem entries those edits make stale: postmortem/__init__.py:TASK-145.10, domain.py:TASK-145.10.1 and :TASK-145.10.3, adapters/public_holidays.py:TASK-145.10.1 and :TASK-145.10.2. The guard must then report nothing new and nothing stale.

## Size gate

About 100 production lines (the script, freeze_guard docstring, Makefile, workflow) in 4 files, plus about 95 generated baseline lines, the tests, 4 instruction or ADR texts and the task files. Two subsystems (app tooling, CI). No behaviour change mixed in. Passes.

## Blast radius and rollback

No deployed code changes: app/bin is not imported by the app. Worst case: the CI step fails a PR that adds an id, and the author rewrites one comment. One git revert removes it all; #1888 unaffected until rebased. Ordering: before 18b.1; independent of #1924.

## Assumptions and doubts

- The seed matches main at merge time. If another PR with a new id merges first, the guard fails on this PR's merge ref; reseed before merging. Verify with gh pr checks.
- doc-17 is modified in the working tree and is not part of this PR; the closing commands stage named files only.

## Change notice (contributors, no action needed for existing code; goes in the PR body)

Contribution check change: new task ids in Python comments now fail CI
When: on merge · Action needed: none for existing code

Who is affected: anyone opening a pull request on this repository that changes Python files.
What stays the same: mentions already in the code are listed in a baseline and keep passing. Comments in TOML files and Markdown are not checked.
What changes: Before, a comment or docstring could name any backlog task. Now, a new mention in a `.py` file under `app/` fails the "Task reference freeze check" step, unless it is written `TODO(TASK-<id>)` and names the task that will remove or change those lines.
What you need to do: describe what the code does instead of naming the task. Do not add lines to the baseline.
How to check: run `make check-task-references` from `app/`.
Questions or an exception: the SRE team.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-01 on task-145.10.3.1-task-id-guard from main 0c771ef6.
What changed: app/bin/check_task_references.py (ce4be625's script, unchanged) with its tests (two added checks: an owner docstring is reported; a failure names the baseline and the accepted form); freeze_guard.py consumer list; Makefile target and .PHONY; ci_code.yml step; baseline seeded once by --print-entries (94 mentions in 66 files, identical to main's tree); migration.md rule 7, Checks and Changes; CLAUDE.md Comments bullet; python-quality-gates guard list and task-id rule; stacked-pr-session dark-layer exception (Rules and End). TASK-145.10.1 and TASK-193 closed (merged 2026-11-25 in #1884 and #1887, no open check).
Guard decisions check (human condition): check-test-seams and the other guards unchanged; baselines of other guards unchanged; TODO(TASK-<id>) stays the one accepted form; the test-docstring sentence stays with its citation corrected; no exemption for open branches. A pin task that needs a new named seam (TASK-36.1.3 is the one open candidate) uses rule 3's named expand-step exception. Five seeded entries are comments in legacy pins added after the 2026-11-25 ruling, before the guard existed (TASK-145.8.9 in three files, TASK-145.9.2 in two); grandfathered with the rest of main.
Verification (from app/): targeted test red (module missing) then green; tests/unit/bin 413 passed; ruff check and format clean; check-task-references OK (94); a probe file with a new id failed with exit 1; #1924's tree OK, nothing new; import contracts 16 kept, 0 broken; settings ownership OK; package shape OK (2 baselined); test seams OK (41 strict, 4 legacy); fake coverage OK (4 baselined); content schemas OK. mypy: 32 errors in 10 files, all pre-existing, none in touched files. pytest tests --ignore=tests/smoke: 9100 passed, exit 0. Trial merge with #1924, #1925, #1727 and #1205 clean; #1799 and #1415 conflict with main on their own.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-01T18:11:00Z

---

2026-12-01 (human): plan approved on condition that no earlier guard decision is reverted or relaxed. Checked against migration.md rules 1, 3 and 7, testing.md:28/:44, TASK-187, the 2026-11-25 ruling and the testing-standards skill. Two points relaxed and were reverted: D1 (a second accepted form; its AC is replaced) and D3 (the test-docstring sentence). Rule 3's named expand-step exception covers a pin task's new seam (TASK-36.1.3).

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Task-id guard and migration.md rule 7: a task id appears in a .py file only as TODO(TASK-<id>). make check-task-references in CI, baseline seeded once from main (94 mentions in 66 files), CLAUDE.md and python-quality-gates lines, and the dark-layer exception in the stacked-pr-session skill. Split out of #1888. TASK-145.10.1 and TASK-193 closed with it.
<!-- SECTION:FINAL_SUMMARY:END -->
