---
id: TASK-145.12.4
title: Delete /sre dev incident and modules/incident/db_operations.py
status: Done
assignee: []
created_date: '2026-12-01T21:14:00Z'
updated_date: '2026-12-07T15:45:00Z'
labels:
  - incident
dependencies:
  - TASK-145.12.2
references:
  - decisions/migration.md
parent_task_id: TASK-145.12
priority: medium
type: chore
ordinal: 566000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Deletion only, stacked directly above TASK-145.12.2 (doc-11 row 18.L11.1). Deletes modules/dev/incident.py, its handler and registration in modules/dev/platforms/slack.py, the dev locale keys, modules/incident/db_operations.py (its one caller is dev list), their tests and the aws_platform seam baseline entry. /sre dev incident is a local-only command (kind (d), no production user); db_operations.list_incidents scans the incidents table outside IncidentStore.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 No module imports modules.incident.db_operations or packages.aws_platform for incident data; app/bin/baselines/aws_platform_seam_consumers.txt has no incident entry
- [x] #2 /sre dev incident and its registration are gone; the dev group pin and INVENTORY.md are updated
- [x] #3 decisions/configuration.md and decisions/incident-management.md no longer name db_operations.py, with dated Changes lines
- [x] #4 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams, make check-aws-platform-seam and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Row 18.L11.1, Stack L2, branch stack-l2/task-145.12.4-delete-dev-incident above 18.L11 (#1929, 1b37ffff on main 8a1f946a). Deletion only: no behaviour change in production (/sre dev refuses every leaf outside dev and local), so no user announcement; a short contributor change notice (a dev command disappears).

## Survey (2026-12-07)
- modules/dev/incident.py (36 lines): list_incidents, the only caller of modules/incident/db_operations.py (64 lines: list_incidents scan, IncidentStoreUnavailableError, INCIDENT_STORE_UNAVAILABLE_MESSAGE). db_operations is the last incident file that imports packages.aws_platform (rg: no other file under modules/incident, features/incident or modules/dev).
- modules/dev/platforms/slack.py: `incident` import, handle_incident_dev_command (:151-165) and its register_command (:197-204); module docstrings in slack.py and modules/dev/__init__.py name incident.
- locales/dev.en-US.yml and dev.fr-FR.yml: subcommands.incident.description.
- incident_conversation.is_incident_channel stays: schedule_retro.py:69 still calls it (M3 / TASK-145.13).
- Tests: tests/modules/incident/test_db_operations.py, tests/unit/modules/dev/test_dev_incident_handler.py (deleted; tests/unit/modules/dev/ keeps __init__.py only, so the directory goes too). test_incident_updates_command_surface.py patches db_operations.build_dynamodb_adapter. test_server_app_import_google_settings_lazy.py imports modules.dev.incident in its probe. test_slack_command_registration_surface.py: REGISTERED_COMMAND_TREE has sre.dev.incident; test_dev_group_acks_and_lists_its_subcommands expects incident. test_bin_runtime_imports_check.py:107 docstring names db_operations.py.
- Baselines: aws_platform_seam_consumers.txt has modules/incident/db_operations.py; no entry in test_seams_*, task_references, fake_coverage, package_shape, sdk_typing.
- Docs: configuration.md:121 (tolerated: the "incidents" literal in db_operations.py, until TASK-145.13), incident-management.md:139 (tolerated: db_operations.py list_append and the aws_platform DynamoDB adapter). INVENTORY.md row `/sre dev` (:110, names incident and a stale line ref :291). features/incident/README.md:72 says create_incident was "deleted with them": still true, left as is.

## Steps (TDD)
1. Failing pins first:
   - test_slack_command_registration_surface.py: drop "sre.dev.incident" from REGISTERED_COMMAND_TREE; test_dev_group_acks_and_lists_its_subcommands lists google and slack, and asserts incident, add-incident, load-incidents and stale are not offered; docstring states what the group offers (no history wording, 18b.0 ruling).
   - test_server_app_import_google_settings_lazy.py: probe line becomes `import modules.role.role`.
   - test_incident_updates_command_surface.py: the store seam becomes the boto3 DynamoDB client under packages.aws_platform.adapters.dynamodb (monkeypatch get_aws_client, as conftest's incident_surface does) returning a recording fake; IncidentStore becomes DynamoDb with assert_untouched() = no call on the faked client; the module docstring says so. Run: the two pins fail, the seam test passes before and after the deletion (it pins that the retired commands reach no DynamoDB client).
2. Delete modules/dev/incident.py, modules/incident/db_operations.py, tests/modules/incident/test_db_operations.py, tests/unit/modules/dev/ (test_dev_incident_handler.py and its __init__.py).
3. modules/dev/platforms/slack.py: remove the import, handler and registration; docstrings say google and slack. modules/dev/__init__.py docstring likewise. Remove subcommands.incident.description from both dev locales.
4. aws_platform_seam_consumers.txt: remove modules/incident/db_operations.py.
5. test_bin_runtime_imports_check.py:107: docstring keeps what the check pins (a dev-only import in shipped code fails it) and drops the deleted file's name.
6. INVENTORY.md `/sre dev` row: google and slack only; incident joins the retired list (kind (d), TASK-145.12.4); Defined at points at the current register_commands line; Pinned by names the two dev tests.
7. decisions/configuration.md:121: drop the db_operations "incidents" literal from the tolerated list. decisions/incident-management.md:139: delete the bullet (incident code no longer reaches aws_platform). One dated Changes line in each (2026-12-07, TASK-145.12.4).
8. Gates: ruff, the targeted files (registration surface, updates surface, google settings lazy, runtime imports, sre providers), lint-imports, make check-aws-platform-seam, check-test-seams, check-package-shape, check-import-contracts, check-settings-key-ownership, check-task-references; then full mypy (baseline 30/9 from 18.L11; no new errors), then full pytest, each under flock.

## ACs
- #1 rg shows no import of modules.incident.db_operations and no incident entry in the seam baseline; check-aws-platform-seam passes.
- #2 tree pin and dev group pin green, INVENTORY row updated.
- #3 the two ADR lines gone, Changes lines added.
- #4 gate output recorded in notes.
- Parent TASK-145.12 AC #7 (no db_operations / aws_platform import for incident data) and AC #8 (dev incident commands deleted with their registrations, pins and INVENTORY rows) are met by this layer: checked here, in the task file that ships with the PR. 145.12 stays To Do (AC #2 rerun, 18.L11b).

## Size
About 120 production lines deleted, ~25 edited; 15 files; one subsystem (legacy modules/dev and modules/incident) and their pins. Deletion only, under the gate.

## Risks and rollback
- Nothing in production reaches the deleted code: /sre dev refuses every leaf outside dev and local (pinned by test_dev_leaf_outside_the_development_environment_is_refused), and no other module imports db_operations. One git revert restores it.
- The new store seam covers the legacy DynamoDB adapter only; the core IncidentStore reaches DynamoDB through the cached get_record_store, which the seam does not observe. The retired commands answer a fixed pointer, so the pin still holds what it states. No new seam entry: get_aws_client is the same external edge incident_surface patches (check-test-seams confirms).
- Dev users lose `/sre dev incident` (lists 10 incidents and whether the channel is an incident channel). No replacement: a listing returns with TASK-165.2.

## Closing
Done ships with the PR (nothing left open): status Done before git add. Rides in the commit: doc-19 (layers and position). Change notice for contributors; no user announcement.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (human): plan approved as written. Implemented on stack-l2/task-145.12.4-delete-dev-incident above 18.L11 (#1929, 1b37ffff).

2026-12-07 gates: ruff check . all passed; targeted tests 110 passed (the tree and dev group pins failed first, as planned); make check-aws-platform-seam (8 consumers), check-import-contracts and lint-imports (16 kept), check-settings-key-ownership, check-package-shape, check-test-seams (41/4), check-task-references (89), check-runtime-imports all OK; mypy 30 errors in 9 files (the 18.L11 baseline, none in a touched file); pytest tests --ignore=tests/smoke 9283 passed. The store seam of the updates-command pins is the boto3 DynamoDB client under packages.aws_platform.adapters.dynamodb (no operation called); it does not observe the cached record store, and the retired commands answer fixed text.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
/sre dev incident and modules/incident/db_operations.py deleted (kind d, no production user); incident code no longer reaches packages.aws_platform; pins, INVENTORY.md and the two ADR tolerances updated. Parent TASK-145.12 AC #7 and #8 checked.
<!-- SECTION:FINAL_SUMMARY:END -->
