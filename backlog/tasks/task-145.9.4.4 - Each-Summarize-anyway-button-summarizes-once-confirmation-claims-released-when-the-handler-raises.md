---
id: TASK-145.9.4.4
title: >-
  Each Summarize anyway button summarizes once; confirmation claims released
  when the handler raises
status: Done
assignee: []
created_date: '2026-12-15T21:37:00Z'
updated_date: '2026-12-15T22:06:00Z'
labels: []
dependencies: []
parent_task_id: TASK-145.9.4
ordinal: 614000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Summarize's confirmation button claims its message like Draft anyway and the alert Ignore button, so one consent gives one model call and one incident_security_confirmed (incident-management.md Consent; reliability.md Idempotency). Both confirmation buttons complete their claim on a returned outcome and release it when the handler raises. doc-11 row 5e.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A repeat press of the same summarize confirmation message makes no model call and no transcript read; incident_security_confirmed is logged once per message
- [x] #2 A press while another press holds the claim, or with an unreadable claim, is acked and sends nothing; a press on another message summarizes
- [x] #3 A press with a channel but no message is refused with the generic error and reads nothing
- [x] #4 Summarize anyway and Draft anyway complete their claim on a returned outcome and release it when the handler raises
- [x] #5 incident-management.md Consent states the once-per-message rule and reliability.md Idempotency defines failure as the handler raising, each with a Changes line
- [x] #6 Gates: ruff, five make checks, mypy (no new errors in touched files), full pytest
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (approved 2026-12-15, human, with Q1 and Q2 yes).

Why: decisions/reliability.md Idempotency requires every mutating Slack action to be idempotent through an atomic conditional claim (key <feature>:<intent>:<idempotency_id>, completed with the outcome on success, deleted on failure). incident-management.md Consent: consent is given per request and each confirmed call is logged once. Today a repeat press of "Summarize anyway" (a double click, or another Slack client) sends the channel to the model again and logs incident_security_confirmed again. The alert Ignore button (TASK-145.7) and Draft anyway (#2016, TASK-145.11.3) already claim their message.

1. response/entrypoints/slack_summary.py: handle_summarize_confirm reads container.message_ts. With a channel but no message, the press is refused with result.error and reads nothing. With no channel, the notice is unchanged.
2. summarize_confirm_claim_key(channel_id, message_ts) = incident:summarize_confirm:<channel>:<message_ts>, claimed through providers.claims (ThreadedClaims over IdempotencyStore, FAIL_CLOSED). Any result other than NEW is acked, logged as incident_summary_confirm_already_pressed and does nothing.
3. Claim lifecycle per reliability.md: a returned outcome (summary or notice) completes the claim; if the handler raises, the claim is released and the exception re-raised.
4. Q1: postmortem/entrypoints/slack_draft.py handle_draft_confirm gets the same lifecycle (#2016 completed in a finally, including on an exception).
5. Q2: reliability.md Idempotency defines failure as the handler raising: a handled error outcome is completed with it (Powertools stores a returned response and deletes the record only on an unhandled exception, https://docs.aws.amazon.com/powertools/python/latest/utilities/idempotency/). incident-management.md Consent gains the once-per-message rule. Changes lines in both.
6. Tests in test_incident_response_summary_confirm.py (repeat press, claim held elsewhere, another message, no message, unreadable claim, failed model call, raising handler) and test_incident_postmortem_draft_confirm.py (raising handler releases).

Risk: Slack does not document container.message_ts for a button on an ephemeral message (block_actions reference). #2016 already relies on it in production. A press that drafts on the dev workspace confirms it (doc-11 H127); this PR merges after that. One git revert; no setting, no SSM name, no data. Out of scope: one shared press-once helper (refactor; with TASK-33 or interaction-toolkits.md).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-15 on main 8c44c504 (clone /home/vscode/clones/summ1press-213657).
- Summarize anyway: handle_summarize_confirm reads container.message_ts and claims incident:summarize_confirm:<channel>:<message_ts> through response providers.claims (ThreadedClaims, IdempotencyStore FAIL_CLOSED). A claim not NEW is acked and logged as incident_summary_confirm_already_pressed. A press with a channel and no message answers result.error and reads nothing; with no channel the not-an-incident notice is unchanged.
- Claim lifecycle (reliability.md Idempotency): a returned outcome completes the claim ({pressed: true}); an exception releases it and is re-raised. Draft anyway (#2016) completed in a finally, so also on an exception; it now has the same split (Q1, human).
- Docs: incident-management.md Consent (once-per-message rule), reliability.md (failure = the handler raising, cited Powertools; Q2, human), Changes lines in both; response and postmortem READMEs.
- Tests: test_incident_response_summary_confirm.py (repeat press, claim held elsewhere, unreadable claim, another message, no message, failed model call keeps the claim, a raising handler releases it; the fixture's press carries container.message_ts); test_incident_postmortem_draft_confirm.py (a raising handler releases; it failed on #2016's code).
- Open human check (named risk tests cannot reach): Slack does not document container.message_ts for a button on an ephemeral message. doc-11 H127, a Draft anyway press drafting on the dev workspace, confirms it; the task closes once it does.

Gates 2026-12-15 on 8c44c504: ruff all checks passed; lint-imports 20 kept 0 broken; settings-key-ownership, package-shape, test-seams, task-references OK; mypy 28 errors in 8 files (main's baseline, none in touched files); full pytest 10977 passed, 8 skipped.

H127 passed 2026-12-15 22:04-22:05 UTC (human, dev workspace, this branch at 36c2060d): Summarize anyway and Draft anyway each logged incident_security_confirmed with no *_confirm_no_message, so Slack sends container.message_ts for an ephemeral message's button; the draft document was written. Copilot on #2019: the test name typo fixed in both files (presss); the two findings asking to release the claim when complete raises were answered and left open: the outcome is already shown, so releasing would allow a second model call under one consent (incident-management.md Consent); an in-progress claim expiring after its TTL is Powertools' behaviour when saving a success fails and reliability.md's crash path.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Summarize anyway now claims its message like Draft anyway and the alert Ignore button: a repeat press is acked and sends nothing, so one consent gives one model call and one incident_security_confirmed. Both confirmation buttons complete their claim on a returned outcome and release it when the handler raises. reliability.md defines failure as the handler raising (cited Powertools); incident-management.md Consent states the once-per-message rule. Checked on the dev workspace (H127): both buttons carry container.message_ts on ephemeral messages.
<!-- SECTION:FINAL_SUMMARY:END -->
