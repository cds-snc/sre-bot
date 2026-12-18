---
id: TASK-37.4.3
title: 'Webhooks slice 4.3: cutover per instance to the pipeline'
status: To Do
assignee: []
created_date: '2026-11-25T20:48:00Z'
updated_date: '2026-12-18T00:10:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.2
  - TASK-145.7.11
  - TASK-37.4.4
  - TASK-48.1
references:
  - decisions/webhooks.md
  - decisions/migration.md
  - decisions/security.md
parent_task_id: TASK-37.4
priority: high
ordinal: 545000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The cutover (TASK-168 research packet section 5, row 37.4, and Q8; decisions/webhooks.md Responses and Migration). A single PR from main.

Scope:
- Instances move from legacy to pipeline after shadow parity: N matching deliveries per instance (N set per instance by the human) or reviewed differences (OQ7, OQ24). Canary one SNS instance, then all.
- Acknowledge after persist: a Slack failure now answers 200 (the item is persisted and retried by the sweeper) instead of 500. The TASK-36.2 pins that assert 500 or 503 on a post failure are updated with that reason.
- The TASK-190 padding AC (delivery map row 21).
- The /api/v1/hook mount decision and the WAF scope-down (old TASK-37.4 AC #6; the human production access-log check since 2026-11-03, TASK-37.4 comment #1).
- The TASK-36.2 pin harness rewired (old TASK-37.4 AC #7), keeping the F-G unpatched_app_init restore (TASK-37.4 comment #2).
- The alert button value moves from the raw webhook_id and the alert text to instance_ref plus the inbox item id, coordinated with the incident feature, whose producer moves first in TASK-145.7.11 (Stack L); TASK-145.7.11's scope is unchanged (correction C9 of TASK-37.1's plan).
- TASK-46 fingerprint emission and TASK-7 hardening carried onto the new route; POST only (405) and an unexpected Content-Type answers 415.

Out of scope: deleting the legacy processing and enforcing passthrough hardening (TASK-37.5); the admin surface (TASK-37.6.x).

Size: ~200 production LOC, ~6 files.
Production: prod. Blast radius: every webhook post. Canary one instance, then all.
Revert: flag back to legacy instantly, per instance, no deploy.
Change notice: developer notice, no action needed: redelivered SNS messages post once; failures are retried by the bot (no more 500); new 405 and 415 responses; URLs unchanged. User announcement only if the shadow shows visible rendering differences (escaping) (packet section 7.4).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Instances move from legacy to pipeline per instance after shadow parity (N matching deliveries or reviewed differences, recorded in the notes): one SNS canary, then all; the flag returns any instance to legacy without a deploy (test + review)
- [ ] #2 A Slack failure after persist answers 200 and the sweeper retries the item; the TASK-36.2 pins that asserted 500 or 503 on a post failure are updated, each with the reason: acknowledge after persist (decisions/webhooks.md) (test)
- [ ] #3 before cutover, the just-under-cap pin pads text and a blocks string, and the route serves it well within the integration budget
- [ ] #4 The WAF Common Rule Set scope-down and the body cap cover both webhook mount points (/hook/ and /api/v1/hook/), or the duplicate mount is dropped by decision; the TASK-163 edge test's public-by-decision set matches the outcome
- [ ] #5 The TASK-36.2 pin harness is rewired at its named steps (mount_webhook_routes mounts through the plugin manager's register_routes as the edge route probe does; set_webhook_bot_state and the webhook_records fake move to the capability's fakes) with every assertion unchanged (test)
- [ ] #6 The alert button value moves from the raw webhook_id and the alert text to instance_ref plus the inbox item id, coordinated with the incident feature (whose producer TASK-145.7.11 moves first); no URL token or alert text is in a button value (test)
- [ ] #7 TASK-46 fingerprint emission and TASK-7 hardening are preserved on the new route; a non-POST method answers 405 and an unexpected Content-Type answers 415 (test)
- [ ] #8 TASK-36 smoke tests pass after cutover (test)
- [ ] #9 The PR body carries the developer change notice (no action needed) (review)
- [ ] #10 The inbox sweeper job (built dark in TASK-37.2.2) registers through register_background_jobs with a lease_ttl from [webhooks], so retry, takeover of an expired lease and dead-lettering run once the first instance is on the pipeline (test)
- [ ] #11 The incident feature listens for incident.response.alert_call and incident.response.alert_ignore, whose value names instance_ref and delivery id (contributed by TASK-37.3's alert consumer) (test)
- [ ] #12 The leak pin test_webhook_route_sns_api_key_leak_is_revoked_and_announced_in_both_channels is edited as a named change of kind (b): the instance channel gets a neutral notice and only the leak channel the outcome (test)
- [ ] #13 Dead-lettered items alarm (the ERROR webhook_dead_lettered event, or TASK-94's field filter) before the first instance moves, and the ops note says what to do with a dead API-key-leak report: check the key in GC Notify, fix the cause, replay (check)
- [ ] #14 No instance moves to pipeline while its shadow shows a request the new route would refuse, unless a human has reviewed it; legacy_slack_json accepts what live senders send today (media types and body shape), and tightening waits for TASK-48 (test + review)
- [ ] #15 An instance moves only once it has an owner, or its channel got a dated notice with no objection, and TASK-37.4.4's capture is live; quiet instances move last, in content tier monitor (review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-27 (TASK-37.2.2 planning, human-approved): AC added. TASK-37.2.2 builds the sweeper but registers no job, since the webhooks plugin is enabled in base.toml and a registered job would run against a table that does not exist; AC #2 here already assumes the sweeper runs.

2026-11-27 (TASK-37.2.2 implementation): call capabilities.webhooks.entrypoints.jobs.register_sweeper(registry) from a register_background_jobs hookimpl in plugin.py; its interval and lease come from [webhooks] sweeper_interval_seconds and sweeper_lease_ttl_seconds.

2026-11-30 hand-off from TASK-37.3.1 (plan v2 R1-R5, human-approved): dead-letter alarm and runbook line added as an AC.

2026-12-01 (TASK-37.4.1 evidence, human-approved): the cutover must not require any sender to change, since many senders cannot be named. AC #7's unexpected Content-Type is judged against the types seen in shadow. An instance whose topic_arns is unset has no topic allowlist (as today; the SNS signature is still verified) until the learned topics are set.

2026-12-07 (TASK-37.6.1 plan v2, human-approved): instances WebhookAdmin creates (TASK-37.6.1.3, row 22.8b, after this task) start in pipeline: they have no legacy sender to prove parity against. Store the matched sender kind id on the inbox item so the control plane's delivery list can show it (it reaches logs only today). The replay this task's runbook (AC #13) relies on ships in TASK-37.6.1.1/37.6.1.2 before this task.

2026-12-10 (INF-039, TASK-210 plan v2, human-approved): corrects the 2026-12-01 note: an aws_sns instance moves to the pipeline only with a non-empty topic_arns; until then the pipeline applies the sender-account floor (row 22.0a.2: an empty topic_arns no longer means no allowlist). The per-instance flag revert is unchanged.

2026-12-15 (human-approved, doc-11 open decisions, Lane B 2026-12-15 cutover safety, proposals v2): P4. The cutover gate gains an owner (TASK-48.1) and the rejected-delivery capture (TASK-37.4.4): 50 of 105 active instances had no matched traffic in the 2026-12-01 export, so shadow parity cannot be shown for them; they move last, in monitor, after a dated channel notice. Dependencies TASK-37.4.4 and TASK-48.1 added (rows 22.7a, 22.7b).

2026-12-18 (TASK-232): from TASK-232's deploy, /api/v1/hook traffic is on the http_request_completed event instead of uvicorn's access line. A Logs Insights query over /ecs/sre-bot-app that counts both shapes since 2026-11-03: fields @timestamp | filter (logger = "uvicorn.access" and event like "/api/v1/hook") or (event = "http_request_completed" and url.path like "/api/v1/hook") | stats count(*) by bin(1d). The log group keeps 30 days, so the old shape ages out 30 days after that deploy.
<!-- SECTION:NOTES:END -->
