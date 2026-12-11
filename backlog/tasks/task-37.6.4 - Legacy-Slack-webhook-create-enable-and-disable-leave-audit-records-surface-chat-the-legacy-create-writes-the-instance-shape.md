---
id: TASK-37.6.4
title: >-
  Legacy Slack webhook create, enable and disable leave audit records (surface
  chat); the legacy create writes the instance shape
status: Done
assignee: []
created_date: '2026-12-11T01:04:00Z'
updated_date: '2026-12-11T14:09:00Z'
labels:
  - webhooks
  - security
  - audit
dependencies: []
parent_task_id: TASK-37.6
priority: high
ordinal: 593000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 22.0d (INF-039 follow-up, order approved 2026-12-10). Until TASK-37.6.2 deletes the legacy Slack admin (after TASK-37.6.3), its create and toggle write webhook records with no audit record, and a create writes no instance_ref, so a record could not name its target. Plan v2 approved 2026-12-11 after a program-scope assessment.

D1: the legacy create writes the upgraded instance shape at birth through plan_instance_upgrade, with the configured Slack tenant (the inbound tenant guard verified the request against it). A tolerated writer outside WebhookAdmin until TASK-37.6.2, beside the upgrade job and the translated toggle (webhooks.md). Supersedes the 2026-12-09 acceptance that later legacy creates lack an instance_ref.
D2: a Slack actor reference is kind user, issuer slack:<the user's own team id>, subject the Slack user id, until TASK-83's person id (people-and-accounts.md, observability.md). Fills the gap TASK-191 held (TASK-145.10.6).
D3: the Bolt handler builds an AuditCaller (surface chat) and records after the write in one service scope through asyncio.run (incident entry-point precedent; transport-slack.md until TASK-33); recording never raises and never changes the Slack reply. webhook_helper.register receives the ServiceScopeOpener. Actions: webhooks.instance.create (new), webhooks.instance.enable and webhooks.instance.disable (WebhookAdmin's).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A Slack create stores instance_ref, auth_tier legacy, the Slack destination with the configured tenant, revision 1 and record_version 1, and plan_instance_upgrade returns None for the stored item
- [x] #2 A successful create writes one audit record: action webhooks.instance.create, surface chat, the Slack actor reference (D2), target webhook_instance with its instance_ref and revision 1, outcome applied; a failed create writes one record with outcome failed and an error code
- [x] #3 A toggle that wrote records webhooks.instance.enable or webhooks.instance.disable with the revision written; a toggle that wrote nothing (missing, unreadable, changed meanwhile) records nothing
- [x] #4 An audit failure (store failure or an exception) never changes the Slack replies or raises from the handler
- [x] #5 people-and-accounts.md states the Slack actor reference (observability.md's actor row already defers to it); webhooks.md lists the legacy create as a writer outside WebhookAdmin until TASK-37.6.2 and the toggle's revision guard; contributor change notice in the PR
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (approved 2026-12-11, human), restructured 2026-12-11 (human, option A): the legacy files keep only their DynamoDB calls and call sites; the rules live in end-state locations.
1. contracts/security/actor.py: slack_actor_reference(team_id, user_id) -> ActorReference(user, slack:<team_id>, user_id).
2. capabilities/webhooks/domain/admin.py: CREATE_ACTION webhooks.instance.create beside ENABLE_ACTION and DISABLE_ACTION (moved from service.py, WebhookAdmin's names).
3. capabilities/webhooks/domain/legacy_admin.py (pure, TODO(TASK-37.6.2)): new_legacy_webhook (the legacy attributes plus the upgrade job's own plan as plain values), WebhookCreation, WebhookToggle, slack_audit_caller (the user's own team id, else the interaction's), toggle_action, legacy_admin_event.
4. capabilities/webhooks/service.py: record_legacy_admin_change(scopes, body, action, instance_ref, revision, error_code): caller built inside, one scope, asyncio.run, never raises; a missing reference is named unreferenced. Exports through api.py.
5. modules/slack/webhooks.py: create serializes new_legacy_webhook's attributes; the toggle guard adds the revision read and returns WebhookToggle. webhooks_create.py and webhooks_list.py: tenant from ConfiguredSystems, one record_legacy_admin_change call each. webhook_helper.register(bot, scopes) binds the opener by closure (Bolt passes listener arguments by name); server/lifespan.py passes service_scopes.
6. ADRs: people-and-accounts.md (Slack actor reference, Migration and Changes), webhooks.md (Migration line and Changes). observability.md is untouched: its actor row already points to people-and-accounts.md, and #1981 appends to its Changes list.
Tests: tests/unit/contracts/security/test_contracts_security_slack_actor_build.py; tests/unit/capabilities/webhooks/test_webhooks_legacy_admin_audit_record.py; tests/integration/legacy_surface/test_webhook_admin_audit_surface.py (through Bolt dispatch; the harness gains the scope opener, audit reads and a failing audit store); legacy tests updated for the new signatures and the revision guard.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-11 verification:
AC #1: test_a_created_webhook_holds_the_instance_shape_the_upgrade_job_leaves_alone (through Bolt dispatch; plan_instance_upgrade returns None on the stored item); test_create_webhook_returns_id_on_success pins the stored attribute values.
AC #2: test_a_create_leaves_one_applied_record_by_the_slack_user (create, chat, slack:<team>, revision 1, no URL token in the record) and test_a_failed_create_leaves_one_failed_record_and_the_same_replies (failed, CREATE_FAILED, no revision).
AC #3: test_a_toggle_leaves_one_record_with_the_revision_it_wrote (enable and disable, revision 4 after 3), test_a_toggle_that_lost_its_guard_records_nothing (a revision bumped after the toggle's read), test_a_failed_toggle_write_records_nothing.
AC #4: test_an_audit_store_failure_changes_no_reply, test_a_recorder_failure_never_raises, test_an_unreadable_interaction_body_never_raises.
AC #5: people-and-accounts.md Migration tolerated item and Changes line; webhooks.md Migration line and Changes line; the change notice rides in the PR body.
Restructured to option A (human, 2026-12-11): the legacy files hold only their DynamoDB calls and one recorder call per handler. Targeted folders 1835 passed; ruff clean; check-import-contracts 19 kept, settings-key-ownership, package-shape, test-seams and task-references OK.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The legacy Slack webhook create writes the instance shape (instance_ref, legacy tier, destination, revision 1, version marker), and the legacy create, enable and disable are audit records by the Slack user on the chat surface. The Slack actor reference lives in contracts/security, the rules in capabilities/webhooks (domain/legacy_admin.py, service.py), and the legacy files keep only their DynamoDB calls; the toggle is also guarded on the revision it read. people-and-accounts.md and webhooks.md updated. Gates: mypy baseline 28 in 8, pytest 10235 passed.
<!-- SECTION:FINAL_SUMMARY:END -->
