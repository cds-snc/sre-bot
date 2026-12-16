---
id: TASK-208.2
title: >-
  Incident card: the card model, the Slack renderer and declare posting and
  pinning it behind card_enabled (dark)
status: Done
assignee: []
created_date: '2026-12-15T23:44:00Z'
updated_date: '2026-12-16T16:22:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-208.1
parent_task_id: TASK-208
priority: medium
ordinal: 617000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice 2 of TASK-208 (plan v3, D5, D6, D8-D10). IncidentCard and CardRenderer in response/service/card.py, Slack renderer in response/entrypoints/slack_card.py with the shared capped-label helper (the stale notice's buttons move to it: ' | ' to ' / '), CardProjector.ensure (claim, recovery, post, pin, set_binding_card) and refresh (convergence loop bounded by card_refresh_attempts), [incident_response] card_enabled (default false, local true) and card_refresh_attempts (default 3). With the flag on, declare posts and pins one card instead of the report, Meet, severity, source-alert, on-call-unavailable and next-steps posts; on-call unavailable is the card's first thread reply; bookmarks and the canvas stay. One PR from origin/main.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With card_enabled on, declare posts one card in the new conversation in place of the six posts, pins it, and stores its reference; a re-run with the same idempotency key posts no second card; an uncertain post is recovered by finding the bot's own card
- [x] #2 A failed pin (missing pins:write included) is logged and does not fail declare
- [x] #3 The card shows the title, severity (as the warning section), status, the set roles, the source alert section, link buttons for the Meet and the report, and a context line pointing to /sre incident help; next steps and Quick actions are absent
- [x] #4 Bot-written labels carry every configured language in instance order (capped labels joined by ' / ' when they fit, else the first language), people-written text appears once, and a worst-case test stays within 50 blocks and 3000 characters per text
- [x] #5 With card_enabled off, declare's posts are unchanged (existing tests untouched); the stale notice's buttons use the ' / ' helper
- [x] #6 ruff, the make checks, mypy and pytest tests --ignore=tests/smoke pass, output in the notes
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
What changed (dark: card_enabled is false in base.toml, production.toml untouched; true in local.toml for the dev workspace check):
- service/card.py: IncidentCard (from the record: title, status, severity, the set roles in IncidentRole order, report and video call links, source alert), RenderedCard, CardRenderer protocol, CardProjector.ensure: returns the binding's stored card; else under the claim incident:card:<incident id>:<kind#system#tenant#vendor_id> finds the bot's own card (find_own_message, MessageTag incident_card, at most card_lookup_messages), posts only when none, pins (a failure logs incident_card_pin_failed and goes on), stores it with set_binding_card (expected None); the claim completes only once stored, so a retry after a lost post answer recovers the card (no second post). A lookup failure logs and posts.
- entrypoints/slack_labels.py: capped_label (every language joined by ' / ' when the joined form fits the cap, else the first; identical labels once); the stale notice's buttons use it (' | ' to ' / ', languages.md 2026-12-16).
- entrypoints/slack_card.py: SlackCardRenderer (header title once, cut at 150; severity warning section one line per language; status and set roles as fields with ' / ' labels; source alert link once or its channel; video call and report link buttons; context line to /sre incident help per language; notification text the title); register_card acks the two link buttons (incident.response.card.meet, .report), since Slack sends a payload for URL buttons too and warns when unacknowledged.
- service/declare.py: DeclarePorts.cards (None while off). With it, bookmarks (report, video call, source alert) and the canvas stay; the card replaces the report, video call, severity, source alert, on-call and next-steps posts; on-call unavailable is the card's first thread reply (top-level when the card failed).
- providers.declare_ports(..., card_renderer=): builds the projector only with a chat surface, card_enabled and a renderer; slack_declare passes SlackCardRenderer.
- settings.py and base.toml: card_enabled (false), card_lookup_messages (50); local.toml [incident_response] card_enabled = true. Catalogue keys incident_response.card.* in en-US and fr-FR; role labels reuse roles.label.*.
- test_incident_core_visibility_read_paths.py: card.py::ensure::list_bindings allowed (_NOT_SHOWN: the card shows the incident only in its own conversation).
- Tests: card_render (AC #3, #4 incl. worst case within 50 blocks, 3000 per text, 2000 per field, 150 header, 75 per button), slack_label_render, card_ensure (post once, tag, pin, rerun, uncertain post recovered, failed post releases, pin refused logged, no conversation), declare_card (six posts replaced, bookmarks and canvas kept, on-call in thread, rerun, pin refused), card_link_ack, providers build (flag on/off, no renderer, default off); stale notice and base-table pins updated. Existing declare_run tests untouched (AC #5).

Deviation from the description (scope moved, not dropped): CardProjector.refresh and [incident_response] card_refresh_attempts move to TASK-208.3, their first caller, whose ACs #2 and #3 already hold the convergence and gone-card tests (a setting ships with its consumer, as card_lookup_messages does here, TASK-208.1 precedent). Status values show as their stored strings, as in the show view.

Size: about 360 new production lines in 3 new files plus about 110 changed in 11 (docstrings included), above the ~400 guide as a dark slice behind a flag that is off in production (doc-11 dark-slice exception). No change notice, no user announcement (TASK-208.5). Nothing for the human to verify after merge (dark); pins:write is a human step before TASK-208.5's flip.

Gates (from app/, under flock /tmp/sre-bot-heavy-gates.lock, uv run --no-sync, once each in order):
- ruff check .: All checks passed; ruff format --check: 1655 files already formatted.
- lint-imports: Contracts 20 kept, 0 broken. check_settings_key_ownership OK. check_package_shape OK (2 baselined). check_test_seams OK (35 strict-zone, 3 legacy baselined). check_fake_coverage OK (3 baselined). check_deploy_configuration: passed for production (ssm). check_task_references first FAILED (settings.py and the declare_card test docstring named TASK-208.5/TASK-208): fixed to TODO(TASK-208.6) on card_enabled and the docstring reference removed; rerun OK (88 baselined).
- mypy . --exclude .venv: Found 28 errors in 8 files (checked 596 source files): the existing baseline, all in modules/, none in touched files.
- pytest tests --ignore=tests/smoke: 11131 passed, 8 skipped, 22 subtests passed in 410.47s.

2026-12-16, program-scope review of the session's implementation decisions (human asked; ADRs, open docs doc-1/2/11/15/17-20, prior and upcoming tasks, cited practice), human-approved changes in this PR:
- A failed own-card lookup now posts nothing (transient error, the next ensure looks again): reliability.md at-least-once with dedupe on read, incident-management.md 'finds its own card before posting again', AWS Builders' Library on safe retries; test test_a_failed_lookup_posts_nothing_and_a_rerun_posts_once_the_lookup_answers.
- decisions/languages.md: a label that reads the same in every language appears once (no Government of Canada rule asks identical text repeated; FIP asks equal prominence). decisions/incident-management.md: the card's failure paths (failed lookup posts nothing; a thread notice whose card failed is posted on its own). Dated Changes lines; doc-11 line (h) for Lane A first.
- Kept as conforming: link buttons acked (Slack button reference; transport-slack.md rule goes with TASK-208.4, comment there), one history read per first post (Tier 3; Slack's 2025 limits spare internal apps), card_lookup_messages a setting (configuration.md:55), Slack caps as constants (vendor facts, configuration.md:55), refresh moved to 208.3, stale notice ' / ' ships now (human: only webhooks are paused).
- New tasks: TASK-222 (status labels in every language from one catalogue, after TASK-208) and TASK-223 (faster test runs; local touched area, CI full suite, pytest-xdist assessed).
Verification of these changes (human 2026-12-16: no local full pytest, CI runs it): ruff clean, formatted; targeted tests 36 passed (card_ensure, declare_card, card_render, slack_label_render, locales); check_task_references OK; lint-imports 20 kept; mypy (flock) 28 errors in 8 files, the modules/ baseline.

#2023 Copilot review (6 threads), fixed in the second commit: card.py treated a failed own-card lookup as a miss and posted anyway (same finding as the program-scope review: now returns the failure, posts nothing); five new test module docstrings cited ADRs or Slack docs, now limited to behaviour, stubs and assertion rationale. Targeted tests 36 passed, ruff clean, check_test_seams OK.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-16T00:06:00Z

---

2026-12-16 (from TASK-208.1's implementation): the card reference is a plain MessageReference on the binding (no rendered_version); recovery calls IncidentConversation.find_own_message(conversation, MessageTag('incident_card', incident_id), max_messages=...), so this slice adds the bound as a setting with its consumer ([incident_response] card_lookup_messages, default to be chosen at implementation, e.g. 50). list_bindings is now classified as an incident read in test_incident_core_visibility_read_paths.py: its caller here adds an _ALLOWED entry with its reason. The stale notice's ' | ' buttons move to the ' / ' helper here (languages.md 2026-12-16).

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Dark slice 2 of TASK-208. service/card.py: IncidentCard from the record, CardRenderer, CardProjector.ensure (stored card returned; else under a per-binding claim the bot's own tagged card is found before posting, the card pinned with a failed pin only logged, stored by set_binding_card; the claim completes only once stored, so a lost post answer is recovered, not reposted). entrypoints/slack_card.py lays it out (title, severity warning, status and set roles, source alert, video call and report link buttons, help context; no next steps or Quick actions) and acks its link buttons; slack_labels.capped_label joins labels with ' / ' when they fit, and the stale notice's buttons move to it. declare with DeclarePorts.cards posts the card in place of six posts, keeps bookmarks and canvas, threads the on-call notice. [incident_response] card_enabled (false; local true; TODO(TASK-208.6)) and card_lookup_messages (50). refresh and card_refresh_attempts moved to TASK-208.3. Gates: ruff clean, 20 contracts kept, make checks OK, mypy baseline 28 in 8 (modules/), pytest 11131 passed.

Program-scope review: a failed own-card lookup posts nothing; languages.md (identical labels once) and incident-management.md (card failure paths) lines; TASK-222 and TASK-223 created; TASK-208.4 gains the transport-slack.md link-button rule.
<!-- SECTION:FINAL_SUMMARY:END -->
