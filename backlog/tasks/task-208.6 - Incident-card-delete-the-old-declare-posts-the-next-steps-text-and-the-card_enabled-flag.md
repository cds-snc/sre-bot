---
id: TASK-208.6
title: >-
  Incident card: delete the old declare posts, the next-steps text and the
  card_enabled flag
status: Done
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-17T15:17:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.5
parent_task_id: TASK-208
priority: medium
ordinal: 621000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 6 of TASK-208 (plan v3). Deletion only (not bound by the size gate). Prepared in the Lane B session after TASK-208.5 merges, from origin/main, its PR open through the soak (human 2026-12-16: migration.md step 5's same-session stacked deletion layer waived; 208.5 is a configuration-only cutover and this PR deletes the production.toml line it adds); merges after migration.md step 5's exit criterion: 208.5 deployed 7 days, no revert, at least one production declare on the card. Deletes the report, Meet, severity, source-alert, on-call-unavailable and next-steps posts, their catalogue keys (next steps and Quick actions included) and the card_enabled flag; the card becomes unconditional.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The six old posts, their catalogue keys and card_enabled are deleted; declare always posts the card
- [x] #2 The exit criterion (7 days deployed, no revert, one production declare on the card) is recorded in the notes before the merge
- [x] #3 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (AC #1): deleted declare's report, video call, severity warning, source alert, on-call and next-steps posts (the non-card branch of _posts, _post_source_alert, _as_none), the DeclareTexts methods report_posted, video_call_posted, severity_warning, source_alert_posted and next_steps with their Slack implementations, the catalogue keys declare.post.severity_warning, report_posted, video_call_posted, source_alert_posted, source_alert_unlinked and next_steps in en-US and fr-FR (no Quick actions key existed; the declare success modal's 'What's next?' guidance is another surface and stays), and [incident_response] card_enabled with its TODO(TASK-208.6) marker and its lines in base.toml, local.toml (the now-empty [incident_response] table too) and production.toml (the pins:write note moves to base.toml's card comment). ChatSurface carries the required cards: CardProjector and DeclarePorts.cards is gone, so declare always posts the card when there is a conversation and an instance without a chat platform has neither; providers.declare_ports' card_renderer is required. The on-call notice stays only as the card's first thread reply (or on its own when the card failed). ADRs: incident-management.md Declare, Posting once, Rollout and reconcile and a Changes line; configuration.md gains the release-toggle rule and a Changes line (doc-11 Lane A line first). README updated. Tests: declare_run runs every declare with a card projector and a test-local renderer naming title, severity and source alert (old-post assertions moved to the card, bookmarks or the thread reply); declare_card and providers_build drop the flag; the flag-off, off-by-default and no-renderer tests and the severity-warning and unlinked-source-alert text tests are deleted with their code.
2026-12-17 gates (uv run --no-sync, worktree venv re-synced with uv sync --frozen first: its installed entry points predated managed_content): ruff check . -> All checks passed!; ruff format --check . -> 1683 files already formatted; tests/unit/features/incident/response -> 768 passed; every other test file naming incident_response, base.toml, local.toml, catalogues or locales -> 1829 passed; under flock /tmp/sre-bot-heavy-gates.lock: lint-imports 20 kept 0 broken, check_settings_key_ownership OK, check_package_shape OK (2 baselined), check_test_seams OK (3 baselined), check_deploy_configuration production (ssm) and local (codespaces) passed, check_task_references OK (88 baselined); mypy . -> Found 28 errors in 8 files, the known baseline (infrastructure/i18n, modules/), none in a touched file. Full pytest runs in CI on the PR (AC #3 checked once green).
Open: AC #2, the exit criterion (TASK-208.5 deployed 2026-12-16 21:48 UTC; 7 days end 2026-12-23 ~21:48 UTC; no revert; at least one production declare with incident_card_posted and no incident_card_pin_failed on /ecs/sre-bot-app). No user announcement, no change notice.

2026-12-17 (human: fix in this PR, second commit): a declare retry (the record already existed) that stores a report or video call the first run could not create now refreshes the card that run posted (status.card_stage on the chat surface's projector), so the card shows the new link; before, the retry bookmarked it but the card lacked its button until the next change (in production since #2031). A first declare edits nothing (the card is posted after the links are stored). TDD: test_incident_response_declare_card.py gains test_a_retry_that_creates_the_video_call_puts_its_link_on_the_card_posted_before (red: the card read 'card Payments down') and test_a_first_declare_posts_its_card_with_every_link_and_edits_nothing (0 edits). incident-management.md 'Posting once, and recovery' gains one sentence and the TASK-208.6 Changes line names it (doc-11 Lane A line first); README retry bullet. Gates: ruff clean, 1683 files formatted; incident response area 770 passed; the read-path guard, error registry and incident core tests 2034 passed; under flock: lint-imports 20 kept, key ownership, package shape, test seams, deploy configuration (production ssm, local codespaces) and task references OK; mypy 28 errors in 8 files, the unchanged baseline.

2026-12-17 exit criterion progress: one production declare on the card met (incident f6bc055a, incident_card_posted 2026-12-16 21:55:48 UTC, no incident_card_pin_failed; tmp/deploy-checks/card-events-20261217T144729Z.txt). Still open: 7 days deployed (not before 2026-12-23 ~21:48 UTC) and no revert by then. TASK-208.5 closed in this PR.

2026-12-17 (human): migration.md step 5's 7-day soak waived for this PR: the day count adds no evidence while no real incident is declared, and the rollback costs the same either way (card_enabled lives in production.toml, so turning it off was already a PR and a deploy; reverting #2033 is one git revert with no stored-data change). Exit criterion as waived: one production declare on the card (incident f6bc055a, incident_card_posted 2026-12-16 21:55:48 UTC, no incident_card_pin_failed); no revert (production /version a4c1f8c0, gh api compare a52f9429...a4c1f8c0: ahead 1, behind 0; no revert commit on main since 2026-12-16). AC #3: CI tests job on head ec98cb9c, run 50083031369, SUCCESS; local gates as recorded above. Proposed migration.md step 5 amendment (open in doc-11, not applied): 7 days or N real uses, whichever comes first, waivable by the human when the post-delete revert stays one git revert with no data change.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Deletes declare's six old posts (report, video call, severity warning, source alert, on-call, next steps), their catalogue keys in en-US and fr-FR and [incident_response] card_enabled; ChatSurface always carries the CardProjector, so declare always posts the card. A declare retry that stores a link the first run could not create refreshes the card posted before. migration.md step 5's 7-day soak waived by the human (one production declare on the card met, no revert). Gates: ruff clean, incident response 770 passed, make checks OK, mypy at the 28-error baseline, CI tests run 50083031369 SUCCESS.
<!-- SECTION:FINAL_SUMMARY:END -->
