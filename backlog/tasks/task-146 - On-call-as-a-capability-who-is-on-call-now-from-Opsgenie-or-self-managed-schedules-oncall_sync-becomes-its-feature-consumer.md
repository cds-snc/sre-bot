---
id: TASK-146
title: >-
  On-call as a capability: who is on call now, from Opsgenie or self-managed
  schedules; oncall_sync becomes its feature consumer
status: To Do
assignee: []
created_date: 2026-10-09 16:44
updated_date: '2026-12-16T21:46:00Z'
labels:
  - oncall
  - capabilities
  - plugin-architecture
dependencies: []
references:
  - decisions/oncall.md
  - decisions/plugin-architecture.md
  - https://github.com/cds-snc/sre-bot/issues/1701
  - backlog/docs/doc-15 - Coordinated-incidents-delivery-map.md
priority: medium
type: feature
ordinal: 364000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
COORDINATOR: contains no implementation. Supersedes TASK-123 (user rotations as a rotations capability) and TASK-124.2 (move oncall_sync), which stay as history with a pointer here.

DIRECTION (human, 2026-10-09): "who is on call for this schedule right now" is a capability: its vocabulary is free of any feature, two features need it (incident at declare, the Slack usergroup sync) and a vendor sits behind it. Self-managed rotations are one schedule source among others, not a capability of their own. Opsgenie is used by a small subset of teams, is being retired by its vendor (service ends 2027-04-05) and no replacement has been chosen; the capability must work with the self-managed source alone, and self-managed schedules (shifts, overrides, escalation) are the likely successor, recorded as an optional enhancement (a draft), not scheduled. Paging, meaning notifying the person on call, is a separate concern for the notifications capability. decisions/oncall.md holds the decision; this task holds the breakdown.

STARTING POINT (2026-10-09): packages/oncall_sync reads Opsgenie schedules and self-managed rotations and writes Slack usergroups every five minutes; it imports packages.user_rotations in three places, a feature-to-feature import. packages/user_rotations holds the self-managed rotation logic (one JSON file per rotation) with Slack handlers under platforms/. The incident declare flow invites on-call people from the product catalog's Opsgenie schedule reference.

ASSUMPTIONS IN FORCE:
- the capability lives in app/capabilities/oncall/ in the feature-packages shape once the capabilities directory exists (after TASK-114, as the other capability moves);
- the Opsgenie adapter is built after TASK-25.6 brings Opsgenie onto the outbound-client contract, and is marked as ending on 2027-04-05 in its README;
- user_rotations' Slack commands stay with the capability as its entry points (a capability may expose its own API surface), renamed to entrypoints/;
- oncall_sync stays a feature: projecting who is on call into Slack usergroups is organisation-specific configuration (rotations.json) over a workplace system, with the user token per decisions/service-accounts.md.

LAYERS, each a single PR under the size gate: TASK-146.1 (the capability, with both schedule sources and a fake) -> TASK-146.2 (oncall_sync consumes it and moves to features/) ; TASK-146.3 (incident declare invites through the capability) after TASK-146.1 and TASK-145.7.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Every subtask is done
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
- 2026-10-28 (TASK-167 accepted, decisions/organisation-content.md): the re-cut assigns two content kinds. On-call schedule mappings (a schedule source's schedule to a Slack user group; today oncall_sync/rotations.json, pointers only, swaps live in Opsgenie) are provisioned content (provisioned-content.md). Self-managed rosters (members and cadence; today user_rotations/rotations/) are managed content (managed-content.md). Both stay tolerated in the code until the re-cut slices land. If Opsgenie's replacement supports overrides, self-managed rosters may not be needed (human).

2026-11-04 (human approved, coordinated-incidents reconciliation): the declare flow's on-call invite, today read from an Opsgenie schedule in the product Drive folder's metadata, stays on the legacy path until this capability provides it; TASK-145.6 no longer builds a ProductCatalog over Drive folders (incident-management.md 2026-11-04).

2026-12-16 (TASK-221.3 plan v2, human H137): the managed roster model carries purpose (required, closed set), coverage hours and member zones, validated by the same model as the rotation files (managed-content.md); changing a roster's purpose is a permission-checked, audited write. Member zones move to the person record once TASK-83.18 lands.

Roadmap ruling (human, 2026-12-16): the build-or-self-hosted-GoAlert paging decision comes right after the incident work in hand, before platform access, because Opsgenie's service ends 2027-04-05. Escalation (several levels, retries, phone and SMS) is in that decision's scope.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-10-27T20:32:00Z

---

2026-10-27 (human, TASK-111.12 planning): Atlassian ends Opsgenie support on 2027-04-05 (decisions/oncall.md). Opsgenie is only ever an adapter, behind on-call and user rotations; the on-call and user-rotations features are to be re-architected for alignment with the rest of the codebase and the product vision, and the incident feature is expected to change at a larger scale, so this task is re-cut before it is planned. The replacement schedule source is chosen in that re-cut, before the end of support. TASK-111.12 still moves the Opsgenie slice onto the files so its old names are unread before TASK-111.15.

---

created: 2026-11-03T19:00:00Z

---

Approved coordinated-incidents map re-cuts this parent around GoAlert after the coordination MVP (TASK-165.3). The 2–3 week program window makes Opsgenie end-of-support on 2027-04-05 a non-blocking date constraint for this plan; E2 removes Opsgenie in the GoAlert cutover, with no separate stopgap planned. Update the on-call ADR before implementation. Leads are read through the on-call capability port; paging is a separate capability.

---
<!-- COMMENTS:END -->
