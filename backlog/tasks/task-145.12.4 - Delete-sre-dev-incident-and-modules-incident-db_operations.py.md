---
id: TASK-145.12.4
title: Delete /sre dev incident and modules/incident/db_operations.py
status: To Do
assignee: []
created_date: '2026-12-01T21:14:00Z'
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
- [ ] #1 No module imports modules.incident.db_operations or packages.aws_platform for incident data; app/bin/baselines/aws_platform_seam_consumers.txt has no incident entry
- [ ] #2 /sre dev incident and its registration are gone; the dev group pin and INVENTORY.md are updated
- [ ] #3 decisions/configuration.md and decisions/incident-management.md no longer name db_operations.py, with dated Changes lines
- [ ] #4 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams, make check-aws-platform-seam and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->
