---
id: TASK-147.7
title: >-
  Narrative document mode: create the report from the record and snapshot the
  narrative at review completion, behind the flag
status: To Do
assignee: []
created_date: 2026-10-13 14:00
updated_date: '2026-12-07T16:36:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-147.2
  - TASK-145.6
  - TASK-145.11
references:
  - https://github.com/cds-snc/sre-bot/issues/1712
parent_task_id: TASK-147
priority: medium
type: feature
ordinal: 376000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
With the flag on, the report document is created from the record with the facts and action items rendered as read-only context, the AI draft writes proposals to the record instead of into the doc, and marking the review complete stores a snapshot of the narrative in the record. With the flag off, today's document behaviour is unchanged.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 With the flag on, the document is created from the record and the narrative snapshot is stored at review completion
- [ ] #2 With the flag off, document creation, the timeline section, the action-items table and the draft behave as today
- [ ] #3 decisions/plugins.md :47 and feature-packages.md :33 are amended so a feature umbrella's common/ may declare an extension point its own subdomains contribute to (the status-changed point postmortem listens to), resolving the conflict with incident-management.md :56; cited practice: Backstage plugins and modules provide extension points (backstage.io/docs/backend-system/architecture/extension-points), frontend inputs are open to other plugins unless internal (backstage.io/docs/frontend-system/architecture/extensions)
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-20T22:05:00Z

---

2026-11-20 (human, TASK-145.10 program-scope rulings): 'review complete' is the incident's move to Reviewed (IncidentStatus READY_TO_BE_REVIEWED -> REVIEWED), made by a person; a held meeting changes no status. Raise it through a status-changed extension point in common/ (incident-management.md:56) that postmortem/ listens to for the snapshot.

---

created: 2026-12-07T16:36:00Z

---

2026-12-07 (human, TASK-145.10.4 approval): conflict found at M3's program-scope assessment: plugins.md :47 says only a capability declares an extension point (feature-packages.md :33: hookspecs.py for capabilities only), while incident-management.md :56, this task (the status-changed point in common/) and TASK-145.11's follow-up route subdomain reactions through a point in common/. This task, the first that needs one, amends both ADRs (AC added).

---
<!-- COMMENTS:END -->
