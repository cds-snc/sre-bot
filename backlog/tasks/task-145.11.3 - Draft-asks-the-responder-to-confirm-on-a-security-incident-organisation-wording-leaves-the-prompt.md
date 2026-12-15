---
id: TASK-145.11.3
title: >-
  Draft asks the responder to confirm on a security incident; organisation
  wording leaves the prompt
status: Done
assignee: []
created_date: '2026-12-15T14:14:00Z'
updated_date: '2026-12-15T20:16:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.11.2
parent_task_id: TASK-145.11
priority: medium
type: task
ordinal: 611000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slice M5c of TASK-145.11 (plan v2, approved 2026-12-15). The draft calls check_security_confirmation under either [incident_core] security_incident_ai rule. Under confirm, a security incident or an unreadable flag gets the private refusal with a Confirm button (incident.postmortem.draft_confirm) carrying the request; the press drafts with the responder's confirmation, as summarize does. Under off no button is offered. The metadata options (CDS Staff, Other government department(s), Other) become ReportTemplateProfile data and the prompt is built from the profile, byte-identical for the default profile. incident-management.md's tolerated lines for draft close. User announcement (EN/FR) with a screenshot of the refusal.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 /sre incident draft is refused for a security incident, or one whose flag cannot be read, until the responder confirms through the core security guard; under off it is refused with no confirmation offered
- [x] #2 No organisation wording remains in the postmortem prompt: the metadata options are template-profile data, and the default profile's prompt equals today's
- [x] #3 incident-management.md's tolerated lines for scribe and draft are deleted and the log records the change
- [x] #4 ruff, mypy (no new errors in touched files) and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-15 implemented test-first on main c53352b7 (clone /home/vscode/clones/m5c-183145, branch task-145.11.3-draft-security-confirmation).
- AC #1: service/report.py calls check_security_confirmation under either rule with security_confirmed (TODO(TASK-145.11) removed). Under confirm: SECURITY_CONFIRMATION_REQUIRED (info incident_draft_security_confirmation_required) or SECURITY_FLAG_UNREADABLE (warning incident_draft_security_flag_unreadable); under off SECURITY_INCIDENT_AI_OFF, log events unchanged. The flag is now read before the start signal under confirm. entrypoints/slack_draft.py renders the private refusal with a Draft anyway button (incident.postmortem.draft_confirm, value {limit, locale}, limit capped at draft_max_history_limit, read back as untrusted); the press acks, replaces the refusal with the working notice, then with the outcome of the same call confirmed; channel and presser are Slack's. EN/FR keys draft.confirm.security, draft.confirm.unreadable, draft.confirm.button. Tests: test_incident_postmortem_report_conversation.py (TestSecurityConfirmation), test_incident_postmortem_draft_confirm.py, plugin registration pin.
- AC #2: ReportTemplateProfile.labelled_groups (core/domain.py; DEFAULT_REPORT_PROFILE {'Impact': End-users, CDS Staff, Other government department(s), Other}, which also derives the remove-when-empty set); service/prompt.py build_draft_instructions(profile) replaces DRAFT_INSTRUCTIONS. Deviation from the plan: the field is labelled_groups, not metadata_options (metadata_labels already names another set, and these are Impact's groups); and the default prompt is word-for-word today's, not byte-identical: only the labelled-groups paragraph's line breaks differ. test_incident_postmortem_draft_prompt_build.py pins the whitespace-normalised SHA-256 and length of today's text.
- AC #3: incident-management.md tolerated line for draft deleted (no scribe line remained), Changes line added; README draft section and doc-17 updated.

Gates (2026-12-15): ruff clean; lint-imports 20 kept; check-settings-key-ownership, check-package-shape, check-test-seams (35 strict, 3 legacy baselined, unchanged), check-task-references (88) OK; mypy 28 errors in 8 files (main's baseline, none in a touched file); pytest tests --ignore=tests/smoke 10932 passed, 8 skipped. The first full run found the confirm test patching an internal target (test-seams baseline): rewritten over the real service with in-memory fakes.

Review fix (#2016, Copilot): each confirmation message's button drafts once. The press claims the message (channel and message_ts) through the shared conditional-write store (IdempotencyStore, failing closed, postmortem providers.press_claims); a press that finds the claim taken (double click, retry from another client, unreadable claim) is acked and does nothing, leaving the first press's messages, so one confirmation gives one draft and one incident_security_confirmed. A press naming no message is refused with the generic error. Tests: same message twice, a press while the first still holds the claim, a press in another message, a press without its message.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
/sre incident draft asks the responder to confirm before drafting a security incident (or one with an unreadable flag) under the default rule, through the core security guard, with a Draft anyway button (incident.postmortem.draft_confirm); under off it stays refused with no button. The prompt's group labels come from ReportTemplateProfile.labelled_groups, the default profile giving the model the same words. incident-management.md's tolerated draft line is closed.
<!-- SECTION:FINAL_SUMMARY:END -->
