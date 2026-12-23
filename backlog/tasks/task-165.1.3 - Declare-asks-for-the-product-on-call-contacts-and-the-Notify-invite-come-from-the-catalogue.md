---
id: TASK-165.1.3
title: >-
  Declare asks for the product: on-call, contacts and the Notify invite come
  from the catalogue
status: To Do
assignee: []
created_date: '2026-12-23T15:19:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.1.2
parent_task_id: TASK-165.1
type: feature
ordinal: 667000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Declaring an incident can name its product, chosen from the products the catalogue holds (each has an on-call schedule or a contact). The product's on-call schedule and contacts replace the schedule stored on the report's Drive folder and the Notify management setting. Changes production behaviour for everyone who declares an incident.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Declare offers the catalogue's products and stores the full entity reference on the incident; declaring without a product still works
- [ ] #2 The product's on-call people are invited, never made commander; a product without a schedule invites nobody and says so
- [ ] #3 Each contact is invited as TASK-165.1 AC #9 describes
- [ ] #4 Every on-call schedule stored on a Drive folder a person confirmed as a product is in the catalogue before the switch; other property keys were listed for a ruling
- [ ] #5 core/adapters/legacy_schedule.py, its tolerated line in incident-management.md and [incident_response] notify_management_placement_id are deleted
- [ ] #6 A user announcement ships with the change
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Settle in the plan: whether the Drive folder choice stays beside the product; how incidents without a product look. Drive folder ids stay out of the catalogue (configuration.md). Needs a human step: the one-off export of the Drive product folders' properties. Recording which component of a system is affected is a separate detail, not the product field (TASK-165.6).

2026-12-23 (human, scope ruling): the incident stores the product's name beside its reference, since a product's file may be deleted later. Every catalogue file can be chosen; nothing is inherited from a system. The catalogue holds only on-call products while today's Drive folder list holds every product: the plan settles how the two live side by side in declare.
<!-- SECTION:NOTES:END -->
