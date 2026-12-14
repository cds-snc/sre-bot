---
id: TASK-147.1
title: >-
  Postmortem UX design session: action-item flow, timeline capture permissions,
  facilitator flow and the narrative document's role
status: To Do
assignee: []
created_date: 2026-10-13 14:00
updated_date: '2026-12-14T23:05:00Z'
labels:
  - incident
  - features
dependencies: []
references:
  - https://github.com/cds-snc/sre-bot/issues/1706
parent_task_id: TASK-147
priority: high
type: feature
ordinal: 370000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Human-led design session, run in parallel with the backend slices (TASK-147.2). Output is a backlog doc that the slices with user-facing surfaces plan against.

Questions to settle:
- Action items: how they are added, confirmed, edited, assigned and prioritised from Slack (Teams later); how AI-proposed items from the transcript are reviewed; how the GitHub issue is created and what the item shows afterwards; reminders and their cadence; what the facilitator sees across incidents.
- Timeline capture: who may capture a message with the floppy-disk reaction (any channel member, or the incident roles only), who may remove an entry, and whether the reaction stays the trigger.
- The narrative document: template and sections, how the read-only facts and action items appear in it, and what marking the review complete does.
- EN/FR wording and WCAG for every surface; the flag-on experience compared with today's, as input to the rollout comms (TASK-147.8).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A backlog doc records the decided action-item, timeline-capture and narrative-document flows, with the capture and removal permission rule
- [ ] #2 The doc lists the user-facing surfaces each later slice builds, with EN/FR wording owners
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-20T22:05:00Z

---

2026-11-20 (human, TASK-145.10 program-scope rulings): decided in TASK-145.10 (Stack M): one upcoming meeting per incident, reschedule/cancel/follow-up restricted to the incident commander, operations lead or postmortem owner, meeting state derived from the calendar event. Still for this session: the prompt posted after the meeting ends ('mark review complete / schedule a follow-up'), who marks the review complete (postmortem owner; SRE leadership approval for SEV0-2 per the handbook?), and opting out of a postmortem with a reason.

---

created: 2026-11-30T15:03:00Z

---

2026-11-30 (human): TASK-200 designs capture's delivery, convergence, feedback and surfaces; its outcome is an input here. Permissions and whether the reaction stays the trigger remain this session's.

---

created: 2026-12-14T23:05:00Z

---

2026-12-14 (from the archived planning docs and the incident handbook; human, 2026-12-10): the handbook gives significant mitigations 8 weeks to be completed. Take it as an input to this session: the default due date of a follow-up action item of that kind (TASK-147.6) and when reminders start (TASK-192). A due date rule is organisation policy, so it is a typed setting with a default.

---
<!-- COMMENTS:END -->
