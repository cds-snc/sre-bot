---
id: TASK-36.1.4
title: Pin the legacy webhook admin interactions through the Bolt dispatch boundary
status: Done
assignee: []
created_date: 2026-10-15 20:49
updated_date: '2026-11-30T15:03:00Z'
labels:
  - migration
  - testing
milestone: m-5
dependencies:
  - TASK-36.1.1
references:
  - decisions/testing.md
  - decisions/migration.md
  - https://github.com/cds-snc/sre-bot/issues/1741
parent_task_id: TASK-36.1
priority: low
ordinal: 398000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Fourth slice of TASK-36.1, reusing the harness from the first slice. Pins the 6 modules/sre/webhook_helper.py interactions TASK-37.6.2 replaces: view create_webhooks_view; actions toggle_webhook, reveal_webhook, next_page, channel (ack only), hook_type (ack only).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Each of the 6 interaction rows has a dispatch-driven test covering ack, Slack-visible calls and faked webhook store side effects
- [x] #2 INVENTORY.md marks these rows pinned by this task
- [x] #3 ruff, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
- [x] #4 No new seam entry; the /sre webhooks inline entry is gone from bin/baselines/test_seams_legacy.txt (make check-test-seams)
- [x] #5 Behaviour TASK-37.6.2 ends is pinned in test_legacy_only_webhook_admin_* tests, each naming the decision that ends it
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Grounded 2026-11-30 at main abeff06e. Test-only: 0 production LOC, 0 production files. Supersedes the description's "TASK-37.4 replaces": the legacy admin is replaced and deleted by TASK-37.6.2 (doc-11 row 22.12; decisions/webhooks.md Control plane).

## Discovered state
- Registrations: modules/sre/webhook_helper.py:26-31 (view create_webhooks_view; actions toggle_webhook, reveal_webhook, next_page, channel, hook_type). Handlers: modules/slack/webhooks_create.py (modal, submit), webhooks_list.py (list, reveal, toggle, paging), webhooks.py (store through packages/aws_platform/adapters/dynamodb.py). All six ids live inside modals the bot opens: at rebuild they take the plugin prefix and need no legacy alias (transport-slack.md Legacy ids). The durable entry is /sre webhooks, through modules/sre/platforms/slack.py handle_webhooks_command.
- Edges reachable without a seam (probed through App.dispatch, not committed): WebClient.api_call routing in legacy_handler_harness also reaches the client the /sre dispatcher builds (LegacySlackBootstrap().web), and patching dynamodb_adapter.get_aws_client reaches the store. All six interactions and the four commands answered on those edges alone.
- legacy_sre_web_client_seam (TASK-145.13) says no external edge is reachable; the probe shows one is. Lane A owns that fixture: hand-off only, not edited here.
- test_slack_command_registration_surface.py::test_sre_webhooks_subcommand_forwards_to_webhook_helper patches webhook_helper.handle_webhook_command inline (baseline entry in test_seams_legacy.txt).
- INVENTORY.md: the six rows and the webhooks part of the /sre root row say "cutover TASK-37.4" (stale).

## Decisions
- D1 No new seam and no new baseline entry; migration.md rule 3's named expand step is not used. If a call proves unreachable during TDD, stop and name the seam here first (owner TASK-37.6.2).
- D2 Assertions in domain terms: a webhook's active state, name, channel and type are read back through WebhookRecords or the /sre webhooks list, never as item or call shapes.
- D3 Recorded legacy bugs are not asserted (recipe step 2); each is listed in the notes as a kind (a) candidate for TASK-37.6.2: the toggle notice's <@username> (not a user id); paging thresholds counting blocks, not webhooks, and the other list's button label; "Webhooks command executed" after a modal opens; ack before validation, then ack with errors. The invalid-name test asserts the error on the name input's block (read from the view) and that nothing is stored or posted, not the wording.
- D4 The webhook URL is asserted by its path (/hook/<id>), not its host: the host written in code ends at TASK-37.6.2 AC #4.
- D5 test_legacy_only_webhook_admin_* for behaviour the end state stops: any user may create, toggle and reveal (webhooks:admin); create without an owner; the alert/info type choice at create (hook_type retired, webhooks.md Instance model); the stored invocation and acknowledged counters in the list (webhooks.md Counters). Reveal itself stays for the legacy tier (audited), so it is an ordinary pin.
- D6 The inline forwarding test is deleted once the new pins drive /sre webhooks end to end; its baseline entry goes (the baseline shrinks by one).

## Steps
1. conftest.py (additive): FakeWebhooksDynamoDbClient gains the scan paginator (optional "field = :field" filter), put_item and the "SET active = :active" update, and read_error covers scan; write_error for put_item and the active update. WebhookRecords.seed gains name, created_at, user_id and acknowledged_count defaults (existing arguments unchanged), and is_active(), names(), fail_writes().
2. conftest.py (additive): click_payload sends the button's text and a select's selected value; submission_payload includes selects in actions blocks that have a block_id (channels_select added to _ANSWER_STATE); LegacyHandlerHarness.interaction's default user carries a username, as Slack sends.
3. conftest.py: extract the provider wiring from incident_surface into a helper (pure extraction) and add webhook_admin_surface: legacy_handler_harness, the webhooks fake and /sre registered, no seam fixture.
4. test_webhook_admin_surface.py (new): the matrix below.
5. test_slack_command_registration_surface.py: delete the forwarding test; bin/baselines/test_seams_legacy.txt: delete its inline entry (D6).
6. INVENTORY.md: the six rows get Pinned by test_webhook_admin_surface.py with their -k keyword; those rows and the webhooks part of the /sre root row get rebuild ticket TASK-37.6.2; "legacy_only_webhook_admin" keyword recorded.
7. Mutation check, reverted each time: flip the toggle, drop the channel filter, push the wrong webhook on reveal, skip the name validation, break paging. Each must fail a test.

## Test matrix (all through App.dispatch; ids read from the opened view)
- Create, happy: /sre webhooks create opens the form on the command's trigger with the current channel preselected; submit acks, the bot joins the channel, the channel is told, the invoker alone gets /hook/<id>, and the webhook is listed active.
- Create, boundary: name of 80 and 81 characters, disallowed character: field error, nothing stored or posted. Failure: store write fails: the channel and invoker are told, no URL is sent.
- channel and hook_type selects: acked empty, no Slack call, no store access.
- List: /sre webhooks shows only this channel's, /sre webhooks list shows all; none: a text reply; help and an unknown action: a text reply; store down: the bilingual unavailable reply, no modal.
- reveal: pushes a view with the name, channel and /hook/<id>; unknown id: nothing pushed; store down: the unavailable view is pushed.
- toggle: active to disabled and back; the notice names the webhook in its channel; the list refreshes in place and keeps its channel scope; unknown id: nothing changed or posted; store down at the read and at the write: the unavailable view, no notice.
- next_page: five active webhooks: the first page shows four, next shows the fifth, then back to the first; a channel-scoped list stays scoped; store down: the unavailable view.
- legacy_only: the four of D5.

## AC traceability
AC #1: steps 1-4. AC #2: step 6. AC #3: verification. AC #4 (proposed): steps 3, 5. AC #5 (proposed): step 4 (D5).
Proposed ACs: #4 No new seam entry; the /sre webhooks inline entry is gone from test_seams_legacy.txt (make check-test-seams). #5 Behaviour TASK-37.6.2 ends is pinned in test_legacy_only_webhook_admin_* tests, each naming the decision that ends it.

## Assumptions and doubts
- Widening the shared fakes changes no existing pin: run all of legacy_surface after steps 1-3, before step 4.
- The 37.6.2 named-change list (permission, owner, reveal) omits counters and hook_type: handed off, see below.

## Coordination
- #1901 (Lane A) edits conftest.py (FakeIncidentTable.seed), INVENTORY.md, the seam baseline and test_slack_command_registration_surface.py in other places: whichever merges second rebases and keeps both. #1905 and W3 touch only test_webhook_route_aws_sns_surface.py.
- Hand-off to row 22.12 (added at TASK-37.6.2's planning; W3 edits that task file): named changes gain the counters, the hook_type choice and the D3 bugs; the cutover deletes the legacy_only_webhook_admin tests it ends and rewires webhook_admin_surface.
- Hand-off to Lane A: legacy_sre_web_client_seam looks removable now (TASK-145.13 or earlier).

## Gates
ruff, legacy_surface tests and the make checks (import-contracts, settings-key-ownership, package-shape, test-seams) during; then once each under flock: full mypy, full pytest.

## Size, blast radius
~5 test/baseline files, ~450 test LOC; 0 production: passes the gate. No runtime effect (a merge redeploys the same code). One git revert. Domain-model gate: not applicable, no entity changes. Change notice: none. No ADR change: every question is answered by migration.md, testing.md, transport-slack.md and webhooks.md.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-06 (TASK-36.1.2 OQ1/OQ6, human-approved): legacy pin and cutover rules apply: decisions/migration.md recipe steps 2 and 4, decisions/transport-slack.md (legacy ids), decisions/testing.md (seams during the legacy migration); checklist in the implementation-planning skill (Legacy Surfaces). Pin task: durable entry points, modal ids read from the opened view, outcome assertions at faked external edges, internal legacy seams only in named legacy_surface/conftest.py fixtures naming the owning rebuild task, legacy_only_* tests for behaviour the rebuild ends.

2026-11-30: implemented on main abeff06e, tests only (no production file).
- test_webhook_admin_surface.py: 35 tests through App.dispatch, entered by /sre webhooks, ids read from the opened views, fakes only at the DynamoDB client, the Slack Web API and response_url. No seam added; the inline forwarding test and its baseline entry are deleted (seam baseline 9 to 8).
- conftest.py: the webhooks fake gains scan, put and the active update; payload helpers send the button text, the username and selects in actions blocks; the /sre registration is extracted for both surfaces.
- legacy_only pins (6 tests): no permission check; create without an owner; the type choice and its select; the stored counters.
- Kind (a) candidates for TASK-37.6.2, not asserted: the toggle notice mentions <@username>, not a user id; paging thresholds count blocks and the other list's paging label is wrong; 'Webhooks command executed' is posted after a modal opens; the create submission acks before it validates and again with the errors.
- Mutation check: 11 one-line mutations of the legacy code, each failed at least one test, all reverted.
- Gates: ruff clean; legacy_surface green; make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams OK; full mypy 33 errors, all in 11 untouched files; full pytest 8552 passed.
- Hand-offs recorded in doc-11: row 22.12 (named changes) and Lane A (legacy_sre_web_client_seam).
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-30T14:50:00Z

---

Plan approved 2026-11-30 (human): D1-D6; Q1 the four legacy_only pins, Q2 delete the inline forwarding test and its baseline entry, Q3 ACs #4 and #5, Q4 the hand-offs to row 22.12 and Lane A.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The six legacy webhook admin interactions and /sre webhooks are pinned through the Bolt dispatch boundary at external edges only; behaviour TASK-37.6.2 ends is pinned as legacy_only; the seam baseline shrank by one.
<!-- SECTION:FINAL_SUMMARY:END -->
