---
id: TASK-145.9.4.1
title: Core security guard and shared transcript rendering
status: Done
assignee: []
created_date: '2026-12-01T15:17:00Z'
updated_date: '2026-12-01T15:36:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.9.3
references:
  - decisions/incident-management.md
parent_task_id: TASK-145.9.4
priority: medium
type: feature
ordinal: 562000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L2 row 18.L10d.1, no behaviour change. core/api.py owns the one security check (check_security_confirmation) and core/domain.py the one transcript renderer (render_transcript, format_incident_time); comms, summarize and draft call them and their own copies go, with scribe's TIMEZONE setting ([incident_core] time_zone instead). The plan is TASK-145.9.4's, sections 3 and 5.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 One security check and one transcript renderer are in core/api.py; no copy is left in comms, scribe or response
- [x] #2 The comms security gate tests pass unchanged and both its refusal log events are asserted with their fields
- [x] #3 Each prompt's transcript text is unchanged; draft reads [incident_core] time_zone and INCIDENT_DRAFT__TIMEZONE is gone
- [x] #4 The inline _web_client seam line of test_incident_updates_command_surface.py is gone from the baseline and its pins pass with assertions unchanged
- [x] #5 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-settings-key-ownership, make check-test-seams and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented to TASK-145.9.4's plan, section 3. 94 added and 83 removed production lines (READMEs included). Deviation: the pin of /sre incident updates keeps its command harness and its assertions; legacy_sre_web_client_seam posts to the legacy harness's client, so the fixture shares that client with the command harness, otherwise nothing-was-posted would be checked on the wrong client. The Not/AZone fallback test is gone with the fallback: [incident_core] time_zone is checked at boot. No named change. Gates: ruff and format clean; mypy 32 errors in 10 files (baseline); import contracts 16 kept; package shape, settings ownership and test seams (41 strict, 4 legacy) OK; pytest 8954 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
One security check and one transcript renderer in incident core; comms, summarize and draft use them and their copies are gone. No behaviour change.
<!-- SECTION:FINAL_SUMMARY:END -->
