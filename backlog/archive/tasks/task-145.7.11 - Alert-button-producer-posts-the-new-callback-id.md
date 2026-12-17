---
id: TASK-145.7.11
title: Alert-button producer posts the new callback id
status: Done
assignee:
  - '@me'
created_date: '2026-11-09T19:06:00Z'
updated_date: '2026-11-30T19:57:00Z'
labels:
  - incident
  - api
dependencies:
  - TASK-145.7.10
references:
  - decisions/transport-slack.md
parent_task_id: TASK-145.7
priority: medium
type: task
ordinal: 515000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L L9c (approved program in TASK-145.7's plan, section 2; outline in the parent plan). api/v1/routes/webhooks.py:173 posts incident.response.alert_buttons; the single button-contract test in tests/integration/legacy_surface/test_webhook_route_payload_surface.py (TASK-36.2; tests/api/v1/test_webhooks.py is deleted there) is edited in place, citing decisions/transport-slack.md legacy aliases and decisions/migration.md step 4 kind (b). Merges only once the declare cutover is kept (a later revert of it would strand new-id buttons).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Posted alert buttons carry incident.response.alert_buttons; the legacy alias still serves older messages (checks parent AC #15)
- [x] #2 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
- [x] #3 An ignore press on an alert carrying either callback id replaces the buttons and keeps a link preview (test)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Row 18.L9c. Planned 2026-11-30 against main 198f279f (#1915 merged), branch task-145.7.11-alert-button-producer, single PR from main. AWAITING APPROVAL.

GROUND (searched app/, terraform/, bin/, docs/, .github/, every open PR, the Lane B worktree)
- One producer: api/v1/routes/webhooks.py:173 (append_incident_buttons), called only from handle_webhook in the same file. Nothing in terraform/, bin/, docs/ or .github/ names either id.
- One listener: features/incident/response/entrypoints/slack_declare.py registers incident.response.alert_buttons with the legacy alias handle_incident_action_buttons. Deployed since #1900 (2026-11-30). The legacy declare is deleted (#1901, 7 days waived by the human), so "baked" holds.
F1 (changes the plan; the program plan's OQ4 said "L9c's own revert is safe because the new listener stays"). _replace_buttons finds the buttons attachment by LEGACY_ALERT_BUTTONS_CALLBACK_ID only, else it removes the LAST attachment. Reproduced 2026-11-30 by calling it: with the new id and a link preview after the buttons, an ignore press deletes the preview and leaves both buttons live; with the legacy id it behaves. Slack appends previews after our attachment whenever the alert text has a link. The legacy module had a test for that case (test_handle_incident_action_buttons_link_preview, deleted with the legacy in #1901); no current test covers it. So the one-line producer change alone regresses the ignore button; the lookup changes in the same PR, before the producer.
F2. The old id is asserted in two webhook pins, not one: test_webhook_route_payload_surface.py:30 (helper button_attachment) and test_webhook_route_aws_sns_surface.py:218. Both edited, same ruling.
F3. The webhook_sent Sentinel event carries the posted payload, so its attachments[].callback_id changes value (the repo holds no query on it). See OQ2.
F4. api/v1 must not import an incident entrypoint: the id stays a string literal in the route, held to the listener by the pins (S1, S4).

NAMED CHANGE
N1, kind (b), decisions/migration.md step 4: newly posted alert buttons carry incident.response.alert_buttons (decisions/transport-slack.md, legacy ids at rebuild: "new messages carry the new id"). Button names, values, labels and colour unchanged. The legacy id stays an alias until TASK-145.13. Revert target: the previous id in the route (see Rollback).

STEPS (TDD)
S1 Tests first, red: test_incident_response_alert_buttons_entrypoint.py: an ignore on a message whose buttons attachment is followed by a link preview keeps the preview and leaves no actions, parametrized over both ids (new id fails today). test_incident_declare_surface.py: _alert_button_press gains a callback_id argument, default the legacy id; the call-incident and ignore-incident pins are parametrized over both ids, so the real Bolt dispatch serves both. Assertions unchanged; the test proves new and old ids reach the same listener (AC #1).
S2 slack_declare.py: a frozenset of the two callback ids; _replace_buttons matches either. The last-attachment fallback stays. Comment at :79 and the module docstring (:19) stop saying the producer posts the legacy id.
S3 Red: payload pin helper (:30) and SNS pin (:218) assert incident.response.alert_buttons; the contract test's docstring cites transport-slack.md legacy ids and migration.md step 4 kind (b).
S4 api/v1/routes/webhooks.py:173 posts incident.response.alert_buttons.
S5 features/incident/response/README.md (alert buttons bullet: the producer posts the new id; the alias serves older messages). INVENTORY.md row of /incident and the buttons: cite TASK-145.7.11 N1.
No ADR edit: transport-slack.md already states the target. No config, terraform, IAM, locale or settings change.

AC TRACEABILITY
#1 -> S1-S4: test_webhook_route_alert_buttons_carry_the_incident_action_contract, the SNS pin, and the parametrized press pins (legacy id still served). #2 -> gates.
Proposed AC #3 (added on approval): an ignore press on an alert carrying either id replaces the buttons and keeps a link preview (test). Maps to S1-S2. Parent AC #15 is checked when this merges.

TEST MATRIX
happy: alert webhook posts the new id (payload pin, SNS pin). compatibility: call and ignore presses with each id through Bolt dispatch. boundary: buttons not last (link preview), each id; buttons last (existing). failure and idempotency: unchanged and still covered (gone webhook, repeat ignore, unknown button).

SIZE: 2 production code files, about 8 LOC, plus README; two subsystems (api, incident response), at the limit and not over. Gates per AC #2, full mypy and pytest once at the end under the shared lock.

BLAST RADIUS AND ROLLBACK
A wrong id would leave every NEW alert's buttons dead; old messages are unaffected. Guard: the id literal is pinned on the producer side and on the dispatch side. Rolling deploy: an old task pressing a new message already has the new id registered; only the link-preview case misbehaves, for minutes. Revert: call-incident and the ignore count keep working on every posted message, since the listener registration predates this PR; what a whole-PR revert loses is S2, so an ignore on a new-id alert WITH a link preview again drops the preview and keeps the buttons. Preferred rollback: revert only the route line. No data is written. Post-deploy check: none (both ids go through real Bolt dispatch in tests).

OVERLAPS (re-check at implementation)
- #1913 edits slack_declare.py (declare_event_sink renamed, other lines) and README; #1912 and #1914 edit README (other paragraphs); #1898 edits the SNS pin file at :322 (far from :218). Expected to merge clean; trial-merged before the handoff.
- Lane B: no Lane B branch edits the route's button block. TASK-37.4.3 (row 22.8) depends on this and later moves the button values; its incident.response.alert_call and alert_ignore are separate ids. No hand-off needed beyond "merged".
- TASK-145.13 removes the alias and then the legacy id from the frozenset; no scope change.

ASSUMPTIONS
A1 Slack echoes our callback_id in original_message.attachments (the legacy handler and the pins relied on it). A2 original_message is present on interactive_message presses. Both hold today for the legacy id.

DOMAIN MODEL: not applicable (no entity, stored item or contract changes).
NOTICES: no user announcement (nothing visible changes) and no change notice, unless OQ2 finds a saved query.

OPEN QUESTIONS
OQ1 One PR or two? One PR: one review and one deploy; a whole-PR revert leaves the F1 blemish on alerts posted meanwhile (size gate item 5, exception requested, since service is restored). Two PRs (the lookup first, the producer second): a fully clean revert, at the price of a second review and deploy for about 8 lines, and row 22.8 waits longer. Recommend one PR.
OQ2 Sentinel: does any saved query or analytic rule filter webhook_sent on the text handle_incident_action_buttons? If yes it silently stops matching new alerts. Nothing in the repo can answer it. Recommend a human search before merge (same check as 18.L10b.4); no finding means no change.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-30, implemented (TDD) on task-145.7.11-alert-button-producer.
- api/v1/routes/webhooks.py posts incident.response.alert_buttons (named change N1, kind (b)). slack_declare.py _replace_buttons matches the new id and the legacy alias, so an ignore press removes the buttons and keeps a link preview that follows them. Both ids stay registered (the alias until TASK-145.13).
- Pins: the payload helper and the SNS pin assert the new id; the call-incident and ignore-incident dispatch pins are parametrized over both ids; a new unit test covers the link preview for both ids. Red first: 8 failures, then 73 passed in the four files.
- README alert-buttons bullet and INVENTORY row updated. No ADR, config, terraform or locale change.
- Gates on main 198f279f plus this change, in a throwaway clone: ruff clean; import contracts 16 kept; settings key ownership, package shape and test seams nothing net-new (2, 47, 6 baselined); mypy 32 errors in 10 files, none in touched files; pytest tests --ignore=tests/smoke 8370 passed. The README bullet was then reworded (one line of prose, to merge clean with #1914); the suite was not rerun for it.
- OQ1 one PR; OQ2 no Sentinel query on the old id (human, 2026-11-30). No post-deploy check. Parent AC #15 checked with this PR.
- Rollback: revert the route line alone where possible; a whole-PR revert leaves ignore on a new-id alert with a link preview removing the preview instead of the buttons.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-20T14:47:00Z

---

2026-11-20 (TASK-36.2 review, human): test target retargeted from tests/api/v1/test_webhooks.py to the TASK-36.2 pin; 36.2 (doc-11 row 20) is expected to land first; if this merges first, 36.2 re-plans its button-contract test at pickup.

---

created: 2026-11-30T19:44:00Z

---

2026-11-30 (human): plan APPROVED. OQ1: one PR (size-gate item 5 exception accepted). OQ2: no Sentinel query on the old id as of 2026-11-30, so no change notice. AC #3 added.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Posted alert buttons carry incident.response.alert_buttons; the ignore handler matches the new id and its legacy alias, so a link preview is kept. The alias serves older messages until TASK-145.13.
<!-- SECTION:FINAL_SUMMARY:END -->
