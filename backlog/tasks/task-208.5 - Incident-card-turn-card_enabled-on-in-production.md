---
id: TASK-208.5
title: 'Incident card: turn card_enabled on in production'
status: Done
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-17T14:52:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.4
parent_task_id: TASK-208
priority: medium
ordinal: 620000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 5 of TASK-208 (plan v3). As soon as TASK-208.4 merges (human 2026-12-16: the holiday pause covers webhooks only; incident work lands as early as possible so large incidents are supported before the holidays). Before the merge: pins:write on the dev and production Slack apps with a reinstall (human), and a dev workspace check of a TEST incident. One configuration PR: production.toml [incident_response] card_enabled = true. Blast radius: every incident declared after the deploy gets the card instead of the six posts; incidents already open keep their posts. Rollback: one revert plus the deploy; existing cards keep refreshing. Ships the user announcement and screenshot list, covering all of TASK-208's user-visible changes (208.1 to 208.5; nothing visible reached production before the flip). TASK-208.6 is prepared in the next Lane B session, from origin/main once this PR merges, its PR open through the soak (human 2026-12-16: migration.md step 5's same-session stacked deletion layer waived for this configuration-only cutover, which merges within a day).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 pins:write is on both Slack apps (human, confirmed by a pin in a TEST incident) and a dev workspace check passed before the merge
- [x] #2 production.toml sets card_enabled = true; make check-deploy-configuration passes
- [x] #3 After the deploy, a production declare shows the pinned card (human-confirmed or from the declare's events)
- [x] #4 The user announcement and screenshot list are in the PR body and posted
- [x] #5 The dev workspace check also deletes a card and confirms chat.update's error code and the repost (pinned, reference replaced)
- [x] #6 The dev workspace check clicks Roles, Status, Severity and Details / Détails as a French-language user (each modal opens in French) and confirms a closed card shows only its link and Details buttons
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human): pins:write added on the dev and production Slack apps with a reinstall; the dev card is pinned. Dev workspace check passed (human, after #2030's French modal title fix): pinned card; Roles, Status, Severity and Details / Détails clicked as a French-language user, each modal in French; a card deleted, chat.update answered message_not_found, the card was posted again and pinned and its reference replaced; a closed card shows only its link and Details buttons (ACs #1, #5, #6). Not exercised: reading the card's Slack metadata back through find_own_message (the lookup ran only after the card was deleted); a failure there only means a duplicate card after a lost post answer, accepted (human 2026-12-16, D7). A security incident's private channel was not part of the check; its failures are logged and never fail declare (accepted, D8).
2026-12-16 (AC #2): app/config/production.toml [incident_response] card_enabled = true. Evidence: uv run --no-sync ruff check . -> All checks passed!; targeted tests (incident response settings load and declare providers build, deployment file guard, check_deploy_configuration supply and run) -> 82 passed; under flock /tmp/sre-bot-heavy-gates.lock: bin.check_deploy_configuration --environment production --supplied-by ssm -> deploy configuration check passed for production (ssm); --environment local --supplied-by codespaces -> passed; bin.check_task_references -> OK. No test reads production.toml. Full pytest runs in CI. No change notice (no developer or operator acts; nothing in the bot reads the old declare posts).
Open after the deploy: AC #3 from the first production declare's events (incident_card_posted for its incident_id and no incident_card_pin_failed, Logs Insights on /ecs/sre-bot-app); AC #4 once the announcement is posted. The task closes when both are checked.

2026-12-16 (human): the user announcement covers all of TASK-208's user-visible changes (208.1 to 208.5), since none reached production users before the flip. Announcement and screenshot list are in the PR body (draft tmp/task-208/pr-208.5.md); they replace the draft in TASK-208's notes, whose buttons predate TASK-208.4.

2026-12-17 (AC #4): #2031 merged 2026-12-16 21:43 UTC (a52f9429); production serves #2032 (a4c1f8c0), which contains it (GitHub compare: ahead by 1), built 21:48 UTC. The user announcement is posted (human, 2026-12-17). Open: AC #3 from the first production declare's events.

2026-12-17 (AC #3): Logs Insights on /ecs/sre-bot-app since 2026-12-16 21:48 UTC (tmp/task-208/card-events.zsh, read-only, run by the human; output tmp/deploy-checks/card-events-20261217T144729Z.txt): incident f6bc055a-1919-50fd-954a-8b6f15d41df2 logged incident_card_posted at 2026-12-16 21:55:48 UTC and incident_declared at 21:55:51 UTC; no incident_card_pin_failed. Every AC checked; the task closes with this edit riding in TASK-208.6's PR #2033.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T00:22:00Z

---

Dev workspace check before the merge includes Slack message metadata with the bot token: a tagged post (post with tag) is accepted, and find_own_message reads it back by event_type and incident_id. Raised on #2021 (Copilot asked whether chat.postMessage rejects metadata from a bot token; Slack's guide posts metadata with an xoxb- token, so 208.1 keeps it).

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
production.toml turns [incident_response] card_enabled on (#2031, merged 2026-12-16 21:43 UTC, deployed with the 21:48 UTC build; production now serves #2032, which contains it). pins:write on both Slack apps and the dev workspace check came first (human). The first production declare after the deploy posted its card with no pin failure (incident_card_posted for f6bc055a, 2026-12-16 21:55 UTC). The user announcement covering all of TASK-208's visible changes is posted. TASK-208.6 (#2033) deletes the flag and the old posts after migration.md step 5's exit criterion.
<!-- SECTION:FINAL_SUMMARY:END -->
