---
id: TASK-145.11.3
title: >-
  Draft asks the responder to confirm on a security incident; organisation
  wording leaves the prompt
status: To Do
assignee: []
created_date: '2026-12-15T14:14:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.11.2
parent_task_id: TASK-145.11
priority: medium
type: task
ordinal: 611000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice M5c of TASK-145.11 (plan v2, approved 2026-12-15). The draft calls check_security_confirmation under either [incident_core] security_incident_ai rule. Under confirm, a security incident or an unreadable flag gets the private refusal with a Confirm button (incident.postmortem.draft_confirm) carrying the request; the press drafts with the responder's confirmation, as summarize does. Under off no button is offered. The metadata options (CDS Staff, Other government department(s), Other) become ReportTemplateProfile data and the prompt is built from the profile, byte-identical for the default profile. incident-management.md's tolerated lines for draft close. User announcement (EN/FR) with a screenshot of the refusal.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 /sre incident draft is refused for a security incident, or one whose flag cannot be read, until the responder confirms through the core security guard; under off it is refused with no confirmation offered
- [ ] #2 No organisation wording remains in the postmortem prompt: the metadata options are template-profile data, and the default profile's prompt equals today's
- [ ] #3 incident-management.md's tolerated lines for scribe and draft are deleted and the log records the change
- [ ] #4 ruff, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->
