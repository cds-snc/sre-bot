---
id: TASK-83.11
title: >-
  Inventory stored human references keyed by email or vendor id and plan their
  migration
status: To Do
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T20:21:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
references:
  - packages/access/request/store.py
  - terraform/dynamodb.tf
  - https://github.com/cds-snc/sre-bot/issues/1621
parent_task_id: TASK-83
priority: low
ordinal: 178000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/people-and-accounts.md requires new records to reference humans by person id. Existing data does not. For example:
- access request decisions put actor_email in their sort key (packages/access/request/store.py);
- the audit trail table indexes user_email (terraform/dynamodb.tf);
- legacy incident and access code stores emails or Slack ids.

Migrating live DynamoDB data safely needs an inventory first, then one expand, backfill, switch-reads, contract plan per reference.

Each reference migration follows the shared legacy backfill rule set described in decisions/incident-management.md (Migration): expand, backfill, switch reads, contract; one pure upgrade function per record type shared by the read bridge and the backfill; the runner pattern of TASK-145.5.7 (an in-app leased job with an off / dry_run / apply mode, guarded writes, one report event per run, run per environment dry run then apply; no bin script or management command); and a record_version marker that writers stamp and the backfill uses to skip upgraded items.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every stored reference to a human by email, name or vendor user id is recorded in the task notes, with table, attribute and code location
- [ ] #2 No stored data is changed by this task
- [ ] #3 Each reference has a follow-up task describing its expand, backfill, switch-reads and contract steps under the shared backfill rule set (shared upgrade function, TASK-145.5.7 runner pattern, version marker)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-221.4.1): two managed kinds store people by the Slack actor key (issuer slack:<team id>, subject the user id): oncall/rotation-overrides body substitute, oncall/time-off body member; never in an item key. Both expire (expiring table).

2026-12-17 (TASK-221.4.2 K11, human): Slack callers carry no email (slack_actor_reference), so a group role such as oncall.rotation.manage (TASK-221.4.3) never reaches them; SRE admins swapping others' rotation shifts from Slack wait for this unit's people resolution. Until then Slack rotation changes are self-service only.

2026-12-17 (TASK-83.6 plan v2, human-approved) (D12): the people path from a Slack account to a person (slack_account(), person_for) exists once TASK-83.6 merges; the two tolerated email-to-Slack resolutions (incident core account_ids_for, oncall_sync users.lookupByEmail) move in their own shadowed tasks, not in TASK-83.6.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-18T14:42:00Z

---

2026-11-18 (TASK-145.7.12 OQ1, human approved; decisions/incident-management.md Migration rule 4): incident role holders are stored Slack user ids. A person-reference migration that resolves them through a directory lookup is a side-store input: the batch runner alone maps it (never an upgrade on write), it selects and guards on the end-state attribute's absence with no new marker value, its report counts are its own pending, and a read bridge covers it until that report shows nothing pending (the legacy roles backfill is the precedent). A pure reshaping step raises the marker only after its own expand PR widens the store's record_version checks.

---

created: 2026-11-18T16:36:00Z

---

2026-11-18 (TASK-145.7.9 OQ7, human): two new-code email-to-Slack-account resolutions are tolerated until TASK-83.6 (people-and-accounts.md): the incident core Slack adapter (IncidentConversation.account_ids_for, on-call invites) and oncall_sync's Slack adapter (packages/oncall_sync/adapters/slack.py, users.lookupByEmail). The incident record's declared_by and five role fields store Slack user ids for every new declare until TASK-83 migrates them to person ids.

---
<!-- COMMENTS:END -->
