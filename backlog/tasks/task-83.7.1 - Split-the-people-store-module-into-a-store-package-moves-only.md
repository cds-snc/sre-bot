---
id: TASK-83.7.1
title: Split the people store module into a store package, moves only
status: Done
assignee: []
created_date: '2026-12-18T18:48:00Z'
updated_date: '2026-12-18T19:37:00Z'
labels:
  - identity
dependencies: []
references:
  - decisions/feature-packages.md
  - decisions/people-and-accounts.md
parent_task_id: TASK-83.7
priority: medium
ordinal: 654000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Move-only enabling slice of TASK-83.7 (plan v1 P1; implementation decisions v2 I1-I4 approved 2026-12-18). app/capabilities/people/store.py (1,009 lines) becomes the package store/: store/keys.py holds the key layout and key builders, store/items.py the attribute names, the table declaration and the item readers, store/people.py the RecordPeople class whole; every line moves verbatim and store/__init__.py is a docstring that re-exports nothing (feature-packages.md's rule for service/), so the importers change their import lines only. decisions/feature-packages.md lets store.py grow into store/ like service.py and domain.py, amended together with app/bin/package_layout.toml. No behaviour change.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 store.py is replaced by a store/ package whose modules hold the moved code verbatim; no production line changes beyond imports
- [x] #2 decisions/feature-packages.md and app/bin/package_layout.toml let store.py grow into store/, and the shape check and its drift test pass
- [x] #3 Ruff, the people tests, make check-import-contracts, check-package-shape and check-test-seams pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-18 (human): implementation decisions v2 approved (tmp/task-83.7/plan.md, Lane B): I1 move module-level code only, RecordPeople stays one class (v1's mixins withdrawn: code-sharing mixins weaken mypy's checks, Hynek Schlawack 'Subclassing in Python Redux', Adam Johnson 2025-05-01); I2 no re-export from store/__init__.py, importers name the module; I3 feature-packages.md and package_layout.toml let store.py grow (grows_into_package, reserved_subdomains); I4 no new tests, the people tests and the shape drift test guard the move, and the PR body gives reviewers git diff --color-moved.

2026-12-18: store.py (1,009 lines) is store/keys.py (98), store/items.py (150), store/people.py (848) and a docstring-only __init__.py. Verified verbatim: the moved non-blank lines equal the original's as a multiset (none missing, none added; the only header changes are each module's docstring and imports). The result helpers (_now, _audit_code, _unreadable, _not_found, _claimed, _relay), used only by RecordPeople, sit in people.py with it; the logger moved with its only user, so the two unreadable-record events now log under capabilities.people.store.people (event names unchanged; no alarm, metric filter or check reads the logger name). Importers changed their import lines only (providers.py, service.py, 9 test files). feature-packages.md and package_layout.toml amended together (grows_into_package, reserved_subdomains). Gates: ruff check and format clean; 377 targeted tests passed (people unit and integration, bin package layout); make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references ok; full mypy 28 errors in 8 files, main's baseline, none in people.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
store.py split into store/keys.py, items.py and people.py, lines moved verbatim, RecordPeople kept whole; importers changed import lines only; feature-packages.md and package_layout.toml let store.py grow into store/.
<!-- SECTION:FINAL_SUMMARY:END -->
