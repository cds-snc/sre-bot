---
id: TASK-219
title: Offer the report draft when an incident reaches Ready to be Reviewed
status: To Do
assignee: []
created_date: '2026-12-15T14:14:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.11.3
priority: low
type: task
ordinal: 612000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Follow-up of TASK-145.11 (plan v2, approved 2026-12-15; the description bullet left out of that task). When response moves an incident to Ready to be Reviewed, it offers a 'Draft the report' control only when EnabledPlugins holds incident.postmortem, and postmortem answers the control's action id: the retro nudge's pattern (TASK-145.10.4.2), so no subdomain imports another and no common/ extension point is needed. Plan at pickup; TASK-147.7 later redirects the draft to the record.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Reaching Ready to be Reviewed offers the draft only when incident.postmortem is enabled; response imports nothing from postmortem
- [ ] #2 Pressing the control runs the same draft as /sre incident draft, security confirmation included
<!-- AC:END -->
