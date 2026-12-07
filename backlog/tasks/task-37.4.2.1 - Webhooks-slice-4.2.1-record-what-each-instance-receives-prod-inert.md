---
id: TASK-37.4.2.1
title: 'Webhooks slice 4.2.1: record what each instance receives (prod, inert)'
status: Done
assignee: []
created_date: '2026-12-01T15:42:00Z'
updated_date: '2026-12-07T15:41:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.4.1.1
references:
  - decisions/webhooks.md
parent_task_id: TASK-37.4.2
priority: high
ordinal: 563000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The observe step (created 2026-12-01, human-approved; decisions/webhooks.md section 10). Senders are mostly unidentifiable, so the protocol is learned from traffic, never from a file. After the legacy route answers a delivery it classified, the capability records on the instance's record, by the record's own key and only when new, what it saw: the shape (SNS, Slack-shaped JSON, or the plain-text {"text": ...} body), the Content-Type mapped to an allowlist and, for SNS, the verified topic. Logs carry instance_ref, never the URL token. Covers records with no protocol or no instance_ref, quiet and new ones included. Out of scope: assigning anything (TASK-37.4.2.2) and recording refusals (37.4.2.2's shadow). An observation that fails never blocks or delays a delivery. Transitional writes outside WebhookAdmin; TASK-37.5 removes them.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A delivery records its observed shape, media type and SNS topic on the instance's record, with or without instance_ref, once, and a repeat writes nothing (test)
- [x] #2 An observation failure is logged and the delivery is answered as today (test)
- [x] #3 No payload value, URL token or sender address is recorded or logged (test)
- [x] #4 The TASK-36.2 pins pass unchanged (test)
- [x] #5 Stored observation values are bounded: a closed shape set, the media type mapped to an allowlist, a verified and checked TopicArn in a capped list, and at most observation_max_in_flight observations running at once (test)
- [x] #6 migration.md, reliability.md, managed-content.md and webhooks.md record the transitional writer and the post-response rule (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v1 (2026-12-07, awaiting approval). Branch task-37.4.2.1-observe-instances from origin/main 9e3d6968. Waits met: #1930 (off PR) merged 2026-12-01 22:20Z; production /version serves its merge 2bcdb418; production.toml has no [webhooks] section, so upgrade_mode is base.toml "off".

Design (D1-D7)
D1 Placement: the capability owns the logic; the legacy route only schedules it. The capability route is not mounted until TASK-37.4.2.2 (flag, required=True boot change), and api/ is no home for new code (migration.md:50). The route imports only capabilities.webhooks.api (plugin-architecture.md:94); the plugin module stays protected.
D2 Timing: a FastAPI BackgroundTasks task added after the legacy classification, so it runs after the answer is sent, inside the request's lifecycle (Starlette runs it after the response; uvicorn's graceful shutdown waits for it), with no create_task or thread of our own (transport-slack.md:35). A sync task runs in the threadpool, as the route does. Starlette does not run background tasks on an HTTPException answer, so only deliveries the legacy route classified without error are observed (SNS after its signature check, so a recorded topic is a verified one). Unknown, inactive, undecodable and Slack-failure (500) deliveries are not observed.
D3 Service access: svcs.fastapi.get_registry(request.app) (svcs already ships it); LookupError (an app with no lifespan, as the legacy pins build it) skips the observation; otherwise svcs.Container(registry).get(RecordStore). No host change, no DepContainer parameter (a lifespan-less app would fail the request), no provider import.
D4 Stored shape, on the instance record by its own key (id, the URL token the route holds), so a record without instance_ref (legacy create since the 37.4.1.1 apply) is observed too:
  - observed_deliveries: list of {shape, media_type}, unique pairs. shape is a closed set from the legacy classification: aws_sns (AwsSnsPayload), slack_json (WebhookPayload), text (SimpleTextPayload, the {"text": ...} body Upptime posts: the task's "plain-text body"), access_request (AccessRequest). media_type is the Content-Type before ';', lower-cased, checked as token/token (RFC 9110 tchar) within the value cap; "absent" with no header, "invalid" otherwise. So a text/plain or missing Content-Type is visible per shape (the 415 risk on legacy_slack_json_content_types).
  - observed_topic_arns: list of SNS TopicArn values (arn:aws:sns:<region>:<account>:<name>, checked by splitting, no regular expression), for TASK-37.6.1 to fill topic_arns.
  - observed_revision (int) and observed_at (ISO time of the last write).
  The planner reads the item, and when nothing is new writes nothing. Otherwise one RecordStore.update sets both lists and observed_at and increments observed_revision, guarded expected={observed_revision: <read value or None>} (optimistic locking; the contract's guard is scalar and offers no add-to-set). A lost guard writes nothing (DEBUG); the next delivery tries again. update never creates, so a deleted record stays deleted. Each list is capped by a setting; past the cap a new value is dropped (DEBUG). Observation continues after protocol is set, until TASK-37.5, so a second protocol shows up later too. TASK-37.4.2.2 reads the set of shapes (AC #1, #2: one protocol, or flagged).
D5 Privacy: no payload value other than the SNS envelope's TopicArn, no URL token, no address, no user agent. Logs use the module logger, not the route's bound logger (it carries webhook_id): INFO webhook_delivery_observed (instance_ref or None, shape, media_type, topic_added bool) on a write; WARNING webhook_observation_failed (instance_ref or None, error_type) on any failure, caught in the task (observability.md: degraded but handled). The TASK-46 webhook_invocation log is unchanged.
D6 Settings ([webhooks], typed, defaults in base.toml): observation_max_entries (10, per list), observation_max_value_chars (300). The table is the existing instances_table_name. No on/off switch: rollback is one revert (configuration.md:67 keeps OpenFeature for a runtime switch; TASK-37.4.2.2 decides that dependency).
D7 Transitional: the route lines carry TODO(TASK-37.5); TASK-37.5 deletes the route and the capability's observation code; TASK-37.4.2.2 reads the attributes. managed-content.md gains the tolerated writer; webhooks.md Migration "reported per run" becomes "logged per write" for the observation.

Files (about 160 production LOC, 7 files; under the size gate)
1. app/capabilities/webhooks/domain/observation.py (new, ~70): DeliverySeen, ObservedDeliveries (read tolerantly from an item), media_type_of, topic_arn_of, plan_observation -> update or None.
2. app/capabilities/webhooks/service.py (+~35): observe_delivery(records, url_id, seen, settings): get by key, plan, guarded update, logging; never raises.
3. app/capabilities/webhooks/api.py (+~3): export DeliverySeen and observe_delivery.
4. app/capabilities/webhooks/settings.py (+~10) and app/config/base.toml (+3): the two keys.
5. app/api/v1/routes/webhooks.py (+~20): BackgroundTasks parameter (no OpenAPI change), the shape map from matched_payload_type, one add_task after classification, TODO(TASK-37.5).
6. app/capabilities/webhooks/README.md: what is recorded and how to read it (read-only aws dynamodb scan with a projection of the four attributes, run by a human).
7. decisions/webhooks.md (section 10 and Migration wording, Changes line), decisions/managed-content.md (tolerated writer until TASK-37.5); grep decisions/ for references (governance.md cascade).

Tests (TDD, failing first)
- tests/unit/capabilities/webhooks/test_webhooks_delivery_observation_plans.py: first sight plans a write; a repeat plans none; a new media type or topic adds; caps; absent and invalid media types; a malformed TopicArn is not kept; a record without instance_ref.
- tests/unit/capabilities/webhooks/test_webhooks_delivery_observation_records.py (InMemoryRecordStore): written once, a repeat leaves observed_revision unchanged; a lost guard writes nothing; a missing record is not created; a store failure is logged at WARNING and not raised; no URL token in the record or logs.
- tests/integration/legacy_surface/test_webhook_route_observation_surface.py: SNS, Slack JSON and text deliveries are answered as today and observed; a failing store answers as today; an app with no registry answers as today and writes nothing.
- AC #4: the legacy_surface pins unchanged (run tests/integration before tests/modules, the known order pollution).

AC changes proposed: description "keyed by instance_ref" becomes "by the record's own key; logs carry instance_ref"; AC #1 adds "with or without instance_ref"; new AC #5 "stored values are bounded: a closed shape set, a checked media type and TopicArn, lists capped by settings (test)"; new AC #6 "managed-content.md and webhooks.md record the transitional writer (review)".

Production: prod, inert for callers (answers and posts unchanged; the write follows the answer). Blast radius: every classified legacy delivery gains one background GetItem on webhooks and, rarely, one guarded UpdateItem; the task role already reads and writes that table; no terraform, IAM, SSM or environment change, so no deploy-checks. Rollback: one revert; the written attributes stay and every reader ignores them (instance_from_item, the legacy module). Change notice: none (no caller or developer action); the README section is the ops note.

Hand-offs (written at implementation, if approved): TASK-37.4.2.2 gains the 22.3a drift tests (instances_table, inbox_table) and the 22.3b body-cap test (they guard the mount), and its AC #10 narrows to refusal reasons, reading media types and topics from these attributes. TASK-95 archived (legacy post-failure diagnostics; the pipeline's render_failed and shadow digests cover it; 37.5 deletes the route), with doc-2's live-defects line updated.

Plan v2 proposal (2026-12-07, after the program-scope assessment, human ask; awaiting approval). Supersedes v1 where it differs. Sources read: every decisions/*.md, doc-1, doc-2, doc-17, doc-18, doc-19, doc-11 (all rows; open decisions by search), the TASK-168 packet and review, tasks 37.4.x, 37.5, 37.6.x, 46, 48, 95, 204, 145.7.10.

R1 Placement (ADR gap). webhooks.md section 10 and Migration name this writer; migration.md rule 1 lists allowed legacy edits for modules/ only and none of its kinds is evidence collection, and the api/ row says no new code (step 4: an addition needs an explicit ruling). Fowler's Transitional Architecture and Strangler Fig (event interception) are the practice: transitional code at the legacy seam that is removed with it. Fix: migration.md rule 1 covers every legacy surface (modules/, api/, jobs/) and gains the kind "a call from a legacy surface into a capability's api.py that collects the evidence a planned cutover needs", tagged TODO(TASK-<deleting task>). observe_delivery is exported from api.py as transitional; webhooks.md Migration names TASK-37.5 as its removal (hookspec-deprecation.md applies from an adopter's first release; none consumes it). Mounting the capability route stays 37.4.2.2's (row 20 OQ3, doc-11 22.5 re-cut).

R2 Timing (ADR gap: no rule on post-response work). Installed fastapi 0.156.8 and starlette 1.9.0: background tasks run after the body is sent, a sync task in the shared anyio threadpool (40 tokens, the legacy sync route's own pool); a raised HTTPException drops them; an exception in one is logged by uvicorn at ERROR; uvicorn's graceful shutdown waits for them (no timeout set, ECS stop ends it). FastAPI documents BackgroundTasks for small post-response work, a queue for heavy or cross-process work. Fix, in reliability.md: best-effort work after an HTTP answer uses the framework's background tasks; it is idempotent, catches everything and logs one WARNING, and is bounded by a bulkhead so it never takes the request path's workers; work whose loss matters goes to the inbox or a queue instead. Here: a non-blocking in-process semaphore, [webhooks] observation_max_in_flight (default 4); with no slot free the observation is skipped (DEBUG). The AWS client's 10 s timeouts and 3 retries then hold at most 4 of 40 threads during a DynamoDB outage. Observed: deliveries the legacy route answers 200 after classification (SNS after its signature check, which signs TopicArn: AWS SNS signature docs). Error answers are not observed; 37.4.2.2's shadow records refusals (its AC #10).

R3 Stored shape (v1 changed). webhooks.md Migration already says "guarded on absent attributes", incident-management.md rule 4 guards on absence so a rerun writes nothing, and the records contract leaves out list appends (a growing sequence is its own records). Add-to-set is DynamoDB-native but not portable (Cosmos DB patch add appends without union; Firestore arrayUnion does union), so the contract is not extended. Optimistic version locking (AWS best practice for read-modify-write, portable) is kept only where the set is open.
- One attribute per (shape, media) fact: observed_<shape>_<media>, value = first-seen ISO time. shape: aws_sns, slack_json, text, access_request. media: the Content-Type type/subtype, lower-cased and parameters dropped (RFC 9110 8.3.1), mapped to an allowlist json (application/json), text (text/plain), form (application/x-www-form-urlencoded), absent (no header), other; the raw header is never stored (OWASP Logging: limit and allowlist input). At most 20 names. Written with SetAttribute guarded on each one's absence (None).
- observed_topic_arns: capped list (observation_max_entries, default 10) of verified TopicArns, checked as arn:aws:sns:<region>:<account>:<name> by splitting, each within observation_max_value_chars (default 300), guarded by observed_topic_revision (int, absent = None) and incremented with it.
- One GetItem first, so a delivery with nothing new writes nothing (a failed conditional write still consumes capacity); then one guarded UpdateItem carrying every new fact. A lost guard writes nothing (DEBUG; the next delivery retries). update never creates. The first-seen times let 37.4.2.2 and 37.4.3 gate on "no new fact for N days" (the parallel-run practice of observing past the slowest sender's cycle; no fixed window in the sources).

R4 Task wording. The description's "keyed by instance_ref" conflicts with the human note (by the record's own key): reworded. AC #1 adds "with or without instance_ref". New AC #5: values bounded (closed shape set, media allowlist, verified and checked TopicArn, capped list, bulkhead), test. New AC #6: ADRs updated (review). webhooks.md Migration: "reported per run" stays for the job; the observation is "logged per write". managed-content.md (gap): its tolerated list gains the transitional writers of the webhooks table: the upgrade job (until TASK-37.6.2), the incident AlertAcknowledgements adapter (until TASK-37.6.2) and this observation (until TASK-37.5).

R5 Hand-offs. Drift tests for instances_table and inbox_table and the max_body_bytes test go to TASK-37.4.2.2: cloud-portability.md says "before the route mounts", and both guard the mount. 37.4.2.2 AC #1 reads these attributes and AC #10 narrows to refusal reasons. TASK-95 archived as superseded (its only target is the legacy post path 37.5 deletes; webhook_render_failed, dead letters and the shadow's block-count digests cover the failure class); doc-2's Wave 0 live-defects line updated in this PR.

Files and size: v1's list plus settings observation_max_in_flight, and ADR edits to migration.md, reliability.md, managed-content.md and webhooks.md (shared with Lane A for migration.md: keep both sides), doc-2 (TASK-95), and the TASK-95 archive. Production code about 170 LOC in 7 files; under the gate. Blast radius and rollback as v1, plus the bulkhead bound. Change notice: none.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-01 (TASK-37.4.1.1, human-approved): the observation writes by the record's own key, which the route holds, so it also works on a record without the upgraded shape.

2026-12-07: plan v2 (R1-R5) approved as recommended (human). Description and ACs reworded per R4.

2026-12-07 implemented with TDD on task-37.4.2.1-observe-instances (origin/main 9e3d6968). Production: capabilities/webhooks/domain/observation.py (new: DeliveryShape, MediaClass allowlist, checked_topic_arn, fact_attribute, plan_observation), service.py (observation_slots bulkhead, DeliveryObserver, observe_delivery; never raises), api.py (exports DeliveryShape and observe_delivery, transitional), settings.py and config/base.toml (observation_max_in_flight 4, observation_max_topic_arns 10, observation_max_topic_arn_chars 320), api/v1/routes/webhooks.py (BackgroundTasks parameter, shape map, one add_task after a non-error classification; registry from svcs.fastapi.get_registry, skipped without a lifespan), README section Delivery observations. Stored: observed_<shape>_<media> (first-seen ISO time, guarded on absence), observed_topic_arns with observed_topic_revision. Settings named observation_max_topic_arns and observation_max_topic_arn_chars instead of plan v1's observation_max_entries and observation_max_value_chars (only topics are a list now). Tests: unit plans (30), unit records (12), legacy_surface route observation (8). ADRs: migration.md rule 1, reliability.md best-effort work after an answer, managed-content.md tolerated writers, webhooks.md section 10 and Migration, each with a Changes line. Hand-offs: TASK-37.4.2.2 AC #10 narrowed, AC #12 drift tests, AC #13 body cap, note on the attribute shape; TASK-95 archived, doc-2 updated. Gates: ruff clean; make check-import-contracts (16 kept, 0 broken), check-settings-key-ownership OK, check-package-shape OK (2 baselined), check-test-seams OK, check-task-references OK; targeted tests/integration/legacy_surface + tests/unit/capabilities/webhooks + tests/modules/webhooks 1082 passed; full mypy 32 errors in 10 files, the known baseline, none in touched files; full pytest 9343 passed. No human check remains: Done is set in the closing commands.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The legacy webhook route records on each instance record, after answering a delivery it classified, the first-seen time of each (shape, media type) fact and each verified SNS topic, through the webhooks capability's observe_delivery in a background task under a bulkhead. Nothing is stored from the payload, the URL token or the sender. ADRs: migration.md rule 1, reliability.md, managed-content.md, webhooks.md. TASK-37.4.2.2 gained the hand-offs; TASK-95 archived.
<!-- SECTION:FINAL_SUMMARY:END -->
