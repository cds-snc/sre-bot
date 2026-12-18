---
id: TASK-37.6.2
title: >-
  Webhooks slice 6.2: Slack binding over the management service; delete the
  legacy admin
status: To Do
assignee: []
created_date: '2026-11-25T20:49:00Z'
updated_date: '2026-12-18T20:58:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.5
  - TASK-37.6.1
  - TASK-36.1.4
  - TASK-47
  - TASK-37.6.3
references:
  - decisions/webhooks.md
  - decisions/transport-slack.md
  - decisions/migration.md
parent_task_id: TASK-37.6
priority: high
ordinal: 548000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The Slack binding over the management service, and the deletion of the legacy admin (TASK-168 research packet section 5, row 37.6b, and Q10). A single PR from main.

Scope:
- /sre webhooks re-implemented over WebhookAdmin in the capability's entrypoints/slack.py, registered through the Slack handler contract; it requires webhooks.admin.
- Delete app/modules/slack/webhooks.py, webhooks_create.py, webhooks_list.py and app/modules/sre/webhook_helper.py; webhook_helper leaves the legacy registration list in server/lifespan.py; modules/slack/webhooks.py leaves the packages/aws_platform seam baseline, which unblocks TASK-88.
- The webhook URL shown to users is built from HostInfo.public_base_url ([server] public_base_url), not the host hard-coded in webhooks_create.py and webhooks_list.py (TASK-37 note of 2026-10-28).
- TASK-40 no longer rebuilds the webhook CRUD and admin views (OQ9).
- The TASK-36.1.4 admin pins hold, updated only where a named change applies (permission, owner field, reveal), each with its reason.

Out of scope: the API (TASK-37.6.1).

Size: ~250 production LOC.
Production: prod (Slack UI).
Revert / blast radius: one revert; the admin UI only.
Change notice: developer notice: management is in the API and Slack is one interface over it. User announcement with screenshots: /sre webhooks changes (permission, owner field, reveal) (packet section 7.4).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 /sre webhooks is served by the capability's Slack binding over WebhookAdmin and requires webhooks.admin (test)
- [ ] #2 The TASK-36.1.4 admin pins pass, updated only where a named change applies (permission, owner field, reveal), each with its reason (test)
- [ ] #3 app/modules/slack/webhooks.py, webhooks_create.py, webhooks_list.py and app/modules/sre/webhook_helper.py are deleted; webhook_helper is absent from the legacy registration list in server/lifespan.py; modules/slack/webhooks.py leaves the packages/aws_platform seam baseline (grep)
- [ ] #4 The webhook URL shown to users is built from HostInfo.public_base_url, with no host written in code (test)
- [ ] #5 Deprecated-import and import-linter baselines shrank or held (check)
- [ ] #6 The PR body carries the developer change notice and the user announcement with screenshots (review)
- [ ] #7 The incident feature's interim AlertAcknowledgements adapter (marked TODO(TASK-37.6.2)) and its acknowledged_count increments are deleted; the attribute is no longer written, and stored items keep it untouched (test + grep)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-27 (Lane B, TASK-37.2.2 planning; Lane A hand-off from TASK-145.7.10): AC added. The adapter's TODO already names this task (migration.md rule 7) and webhooks.md lists it as tolerated until TASK-37.6.2, which replaces the legacy admin surface that displays the count.

2026-12-01 (TASK-37.4.1, human-approved): deleting the legacy create removes the last legacy writer of these records. Run the upgrade job once more, then delete it, its [webhooks] upgrade_* keys and its README procedure here, or in a follow-up once a run reports nothing pending.

2026-12-01 (TASK-37.4.1.1, human-approved): its rerun ends with the mode off (incident-management.md rule 3).

2026-12-07 (TASK-37.6.1 plan v2, human-approved): waits TASK-47 (row 22.13), so a create exists for senders that are not SNS once the legacy create is deleted. Named changes gain: the Slack create issues only signed instances (kind b, user announcement); reveal is rebuilt over WebhookAdmin, audited, for the legacy tier (AC #4's reveal half moved here from 37.6.1); the legacy toggle (which writes state and bumps revision since TASK-37.6.1.1) and its TODO(TASK-37.6.2) readers are deleted; state the revert target (a reverted legacy toggle would write state, which readers prefer). Until this task the unpermissioned legacy toggle can re-enable an instance WebhookAdmin disabled (named risk).

2026-12-08 (TASK-37.6.1.1 plan v1, human-approved, Q2): the legacy toggle makes a translated write since TASK-37.6.1.4: it writes state when the record holds it, else active (never both), adds 1 to revision and is guarded on the value it read. This corrects the 2026-12-07 note ("writes state"). This task deletes the toggle and its TODO(TASK-37.6.2) readers; its revert target is the translated toggle, which keeps writing the authoritative attribute.

2026-12-09 (TASK-37.4.1.2, human-approved): records the legacy create writes after TASK-131.2.2 lights /api/v1/webhooks hold no instance_ref, so the API omits them until this task's rerun.

2026-12-10 (human-approved, per-team scope): waits TASK-37.6.3 (row 22.6h). Product teams self-serve today only through the legacy Slack create this task deletes, and /api/v1/webhooks is held by one global admin role, so the deletion waits until an owner team can manage its own webhooks. The Slack binding's create and changes then use the owner-scoped permission, not webhooks.admin.

2026-12-11 (TASK-37.6.4): the legacy create writes the instance shape and the legacy create and toggle are audited (capabilities/webhooks/domain/legacy_admin.py, record_legacy_admin_change in service.py, the legacy surface harness's scope opener); delete them with the legacy admin, and the 2026-12-09 rerun for records the legacy create writes is no longer needed. The Slack binding builds its AuditCaller with contracts.security.slack_actor_reference.

From the legacy webhook create fix (2026-12-18): the rebuilt Slack binding must check the chosen channel before it creates anything. Read conversations.info first. Refuse an archived channel, and a private channel, DM or group DM the bot is not in. Join a public channel only when the bot is not already in it, and refuse if the join fails. Tell the creator, and only then create. The legacy handler crashed on conversations.join after the webhook was saved.
<!-- SECTION:NOTES:END -->
