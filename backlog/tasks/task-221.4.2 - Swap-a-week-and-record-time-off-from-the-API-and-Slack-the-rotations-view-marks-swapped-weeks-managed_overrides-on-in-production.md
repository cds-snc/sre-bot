---
id: TASK-221.4.2
title: >-
  Rotation MVP: swap a shift and declare time off from the API and Slack, post
  each handover in the rotation's channel, managed_overrides on in production
status: In Progress
assignee: []
created_date: '2026-12-16T16:25:00Z'
updated_date: '2026-12-17T16:55:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.4.1
references:
  - decisions/oncall.md
  - decisions/managed-content.md
parent_task_id: TASK-221.4
priority: medium
ordinal: 626000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The rotation MVP in one PR (human, 2026-12-17: size exemption; rotation work kept basic). API first: /api/v1/oncall/rotations/{handle}/overrides (GET, PUT /{shift}, DELETE /{shift}) and /api/v1/oncall/time-off (GET ?member=, POST, DELETE /{id}), one tag, problem details per errors-and-http.md (refusal 409 with its reason, lost write 409, stale If-Match 412, 403, 404). Slack: /sre rotations swap <handle> <day> <@person>, timeoff add|list|remove; ephemeral replies, a DM to the other party in their own language; the view marks swapped shifts and flagged ones without a reason. oncall_sync and the view read stored swaps through build_oncall_lookup(services) in their service scopes. A rotation file's optional announcement block (channel id, enabled) has the oncall_handover_post job post each handover in that channel, once per shift, within a grace window, in every language of the deployment's policy; a channel the bot cannot write to is announced once in the ops channel mentioning the admin group (human, 2026-12-17). Taken from TASK-221.5; its conflict check and substitute proposals stay deferred. production.toml turns [oncall] managed_overrides on; the oncall.rotation.manage grant waits for TASK-221.4.3. Also: [managed_content] joins the host's boot slice validation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The API answers success and every mapped error for overrides and time off (409 refusal with its reason, 409 lost write, 412 stale If-Match, 403, 404), through the one write service
- [x] #2 Slack swap and timeoff add, list and remove work for the shift's member and the substitute, refuse others with a clear message, and DM the other party in their own language
- [x] #3 /sre rotations view marks swapped shifts without showing a reason, and flags an override whose member left the roster
- [x] #4 oncall_sync and the view build the lookup with build_oncall_lookup(services) in their service scopes; production.toml turns [oncall] managed_overrides on
- [x] #5 A rotation file's announcement block posts each handover once in its channel, within the grace window, in each policy language, naming a swapped shift; a refused channel notifies the failure channel mentioning the group once; adding or changing a post needs no code change
- [x] #6 [managed_content] is validated at boot with the other slices
- [ ] #7 Gates: ruff, targeted tests, make checks, mypy (no new errors), full pytest in CI
- [x] #8 The CanadaLogin website ATC rotation file carries its announcement block (channel C095RPGK3C4, enabled false until the channel is confirmed)
- [ ] #9 Human check: the post channel id is confirmed, and enabled is set to true in cl-atc-website.json
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-17 (human): implementation decisions K1-K15 (tmp/task-221.4.2/decisions.md, untracked). K1 the post block lives in the rotation file (bare channel id tolerated with the member ids). K2 one Tier-2 interval job every 5 minutes computing the handover in the rotation's zone. K3 an idempotency claim per rotation and shift, grace 30 minutes under the claim's one-hour life. K4 one line per policy language; hours in the member's zone. K5 no re-post on swap (deferred to TASK-221.5). K6 swap by any day of the shift; a shift in progress from now. K7 statuses per errors-and-http.md. K8 time off under /api/v1/oncall/time-off. K9 timeoff remove by its exact dates. K10 DM the other party in their locale. K11 no production role grant (TASK-221.4.3). K12 scoped lookups. K13 switch on in production; managed_content boot validation. K14 one PR with task edits. K15 failure notice in the ops channel mentioning @sre.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (TASK-221.3.2 E3, human H144): the view gives each shift its own section block (Slack's section text holds at most 3000 characters); AC #3's swapped-week mark and departed-member flag go in that shift's block.

2026-12-16 (TASK-178.2 decision F5, human): the routes follow errors-and-http.md Conditional requests: a strong ETag from the item's version, If-Match passed as based_on (412 PRECONDITION_FAILED when false or lost), a write without one recomputes then 409 WRITE_CONFLICT; Slack passes the version it showed.

2026-12-17 (TASK-221.4.1 built): call capabilities.oncall.api.build_rotation_admin(services) from each surface (swap, cancel_swap, add_time_off, remove_time_off, list_*); refusals are INVALID_STATE with a reason sentence (422), PERMISSION_DENIED (403), NOT_FOUND (404), PRECONDITION_FAILED (409). Time-off ids are generated, so timeoff remove picks from the member's list. Before turning [oncall] managed_overrides on, switch the oncall_sync job and the /sre rotations view to build_oncall_lookup(services) inside their service scopes (registry.service_scopes, registrar.service_scopes); get_oncall_lookup() never reads stored swaps. The view marks Shift.swapped_from and needs_attention.

2026-12-17 (K7, human): the 2026-12-17 note's 422 and 409 are superseded: refusals (INVALID_STATE with a reason) are 409, a lost write is 409 WRITE_CONFLICT, a false If-Match is 412 PRECONDITION_FAILED, per errors-and-http.md. Time off is removed from Slack by its exact dates (K9); its HTTP id is the generated one. service.py grew into service/ (lookup, desk, announcements, notices, messages) per feature-packages.md.

2026-12-17 (human): the ATC post channel is C095RPGK3C4, pending the human's confirmation; the block ships with enabled false, so the post job is not registered and nothing is posted. Turning it on is a one-line change to cl-atc-website.json (enabled true, the id corrected if needed); the task stays In Progress until then (AC #9).

2026-12-17 (#2037 Copilot review): a Slack code the classification table does not name is a result on the DM and locale path, so a saved swap is still confirmed (the channel post still raises to the job boundary); a reversed time-off range is 422 at request validation; the current substitute may hand a shift, the one in progress included, back to its scheduled member, never on to another (human ruling, 2026-12-17; oncall.md Changes).

2026-12-17 (human, i18n check): RotationRefusal values are stable codes (operator text only); Slack answers from refusal.<code> in the reader's language, the HTTP routes from their own English detail per code and per error code, never result.message (errors-and-http.md: problem text is English protocol text); a test fails a code without both catalogue keys or an HTTP detail.
<!-- SECTION:NOTES:END -->
