---
id: TASK-171
title: >-
  Assess the Sentinel integration after the Azure HTTP Data Collector API
  retirement; rebuild it on the Logs Ingestion API or delete it
status: In Progress
assignee: []
created_date: '2026-10-27T11:44:00Z'
updated_date: '2026-12-11T18:29:00Z'
labels:
  - integrations
  - security
dependencies: []
priority: high
ordinal: 452000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Microsoft retired the Azure Monitor HTTP Data Collector API (workspace id as customer id, plus shared key) on 2026-09-14 (https://azure.microsoft.com/en-us/updates/azure-monitor-data-collection-api-retirement/). The replacement is the DCR-based Logs Ingestion API: a data collection endpoint, a data collection rule's immutable id and stream, and Entra token authentication instead of the shared key. integrations/sentinel/client.py still sends through the old API (SENTINEL_CUSTOMER_ID, SENTINEL_LOG_TYPE, SENTINEL_SHARED_KEY, read at import). Its callers are api/v1/routes/webhooks.py, modules/provisioning/entities.py and the modules/incident files (incident, incident_alert, incident_conversation, incident_helper, notify_stale_incident_channels). Other repositories that write to the same tables have already moved (human, 2026-10-27), so the destination tables and DCRs may already exist.

Found 2026-10-27 in TASK-111.11.1 (doc-11). Not the most critical row: it runs as a standalone row in the doc-11 Work queue.

To decide when planned:
- Whether production sends have failed since 2026-09-14 (the sentinel client's log events).
- Whether the bot still needs to write to Sentinel, and which events.
- If it does: the target shape on the Logs Ingestion API, using a DCR the other repositories already use or a new one, and the Entra credential (a federated credential from the ECS task role, no stored secret, if the platform allows it; decisions/service-accounts.md one credential per role).
- If it doesn't: delete the client and its callers' sends.
- TASK-111.12's Sentinel part follows this task's ruling. SENTINEL__CUSTOMER_ID and SENTINEL__SHARED_KEY are removed in the 111.15 contract if they are no longer read.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Production evidence recorded: whether Sentinel sends succeed or fail since 2026-09-14, from the sentinel client's log events
- [ ] #2 A ruling recorded in the task and the ADRs: the audit stream reaches Sentinel through a CloudWatch subscription filter and the organisation's forwarder into three tables (cloud-portability.md, observability.md, outbound-clients.md, configuration.md, deployment.md)
- [ ] #3 Rows from the bot reach SREBot_Audit_CL, SREBot_SecurityEvents_CL and SREBot_LegacyEvents_CL through the forwarder, with no shared key, for 24 h after TASK-171.2 deploys (row counts per table recorded in notes)
- [ ] #4 The forwarder's non-public inputs come from SSM parameters the human sets; no endpoint, rule id, directory id, client id or hub role is in the repository
- [ ] #5 After TASK-171.3 deploys, no sentinel_event_sent line for 24 h and no code posts to the Data Collector API; customer_id, shared_key and log_type, their SSM parameters and the tolerated configuration item are gone
- [ ] #6 Sentinel analytics rules, workbooks and hunting queries that read the classic table are repointed by their owners or confirmed unused before TASK-171.3 merges
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v3 (2026-12-10, row 22.0e, approved by the human 2026-12-10 after a program-scope assessment). Replaces plan v2, whose in-app sender (Azure SDK client, in-memory buffer, background thread, a log processor posting to Azure) conflicted with cloud-portability.md rule 2 (no direct shipping to a vendor log API) and reliability.md (durable paths, at-least-once, no task or thread of our own).

Route: the platform carries the audit stream. The app writes its JSON lines to stdout as today; one CloudWatch subscription filter on the service log group selects the lines whose logger is security_audit or sentinel_legacy; the organisation's sentinel_forwarder module (a Lambda, log type AWSCloudWatchLog, the organisation's hub for a secretless Entra sign-in) uploads them to one data collection rule in the organisation's Sentinel repository, whose three data flows parse each line and write SREBot_Audit_CL, SREBot_SecurityEvents_CL and SREBot_LegacyEvents_CL. The bot takes no Azure SDK, no Azure credential and no new dependency. The forwarder, the hub and the rule are their owners' features, used as advertised; the bot adds no alarm or reconciliation for them.

Decisions (approved 2026-12-10)
- D1 Identity: the organisation's hub (the forwarder's own sign-in), not a bot identity. The rule's transform keeps only rows from the bot's log group, so the shared hub subject cannot fill the bot's tables with other sources' lines.
- D2 No Azure client in the bot; integrations/sentinel is deleted at the contract step.
- D3 Each audit-stream line is the record Sentinel receives: audit_event (one per audit record, the whole record, event_id as RecordId), every other security_audit event, and the legacy envelope on the sentinel_legacy logger. Every line already carries deployment.environment.name, service.version, timestamp, level, logger and request_id.
- D4 Delivery: a line in CloudWatch survives an app crash; the forwarder's delivery is the platform's. CloudWatch keeps 30 days; Sentinel keeps the long-term copy (2 years, Government of Canada event-logging guidance), set on the tables in the Sentinel repository.
- D5 webhook_handler_skipped (reason sender_unlisted) moves onto security_audit. webhook_sent carries the webhook id only (webhooks.md: no payload reaches Sentinel), after the human check that no Sentinel rule or workbook reads its payload fields.
- D6 Switch: expand, migrate, contract. 171.1 adds the legacy line beside the unchanged Data Collector post; 171.2 starts the forwarder; 171.3 removes the post after 24 h of rows. Each step is one revert.
- D7 Values: the forwarder's non-public inputs (ingestion endpoint, rule immutable id and stream, Entra directory and client ids, hub role) are SSM SecureString parameters the human sets with put-parameter, read by a terraform data source; they reach the private terraform state and the Lambda environment, never the repository (deployment.md names this exception).
- TASK-25.7 shrinks to the conformance test (every audit-stream line carries the fields the rule's transform reads) and runs after 171.1.

Column sources (the contract observability.md records for the Sentinel repository's transform)
- Every row: RecordId from event_id for audit_event, otherwise the CloudWatch event id; Environment from deployment.environment.name; AppVersion from service.version; OccurredAt from occurred_at for audit_event, otherwise timestamp.
- SREBot_Audit_CL: logger security_audit and event audit_event; each column from the snake_case field of the same name (actor_kind to ActorKind, ..., reason to Reason).
- SREBot_SecurityEvents_CL: logger security_audit and any other event; Event from event, Level from level, RequestId from request_id, Fields the rest of the line.
- SREBot_LegacyEvents_CL: logger sentinel_legacy; Event from event, Message from sentinel_message.

Subtasks
1. TASK-171.1, row 22.0e.1, app, needs no output: log_to_sentinel also writes one INFO line on the sentinel_legacy logger (event, sentinel_message); webhook_sent's message is the webhook id only; webhook_handler_skipped moves onto security_audit; the ADR edits (cloud-portability.md rule 2, observability.md log destinations and Sentinel tables, outbound-clients.md Sentinel entries, configuration.md tolerated item, deployment.md exception). Nothing reads the new line until 171.2. Pre-merge human check: no Sentinel analytics rule, workbook or hunting query reads webhook_sent's payload fields in SREBot_CL.
2. TASK-171.2, row 22.0e.2, terraform, production, needs the outputs: the Sentinel repository PR (the human's: the rule's input stream is the forwarder's CloudWatch shape, three data flows with the transforms above, Monitoring Metrics Publisher for the hub identity, 2-year table retention); the hub admits the bot's forwarder role; the SSM parameters set; then the forwarder module and the subscription filter in terraform. Evidence: rows in each table within an hour, then 24 h.
3. TASK-171.3, row 22.0e.3, contract, after the 24 h evidence and the consumer check: delete the Data Collector post and the vendor package; the legacy envelope emitter moves to the audit capability; customer_id, shared_key and log_type, their SSM parameters (RETIRED map), the tolerated configuration item and the old client tests go; analytics and workbooks on the classic table are repointed by their owners or confirmed unused.

Blast radius: 171.1 adds log lines only; 171.2 adds a Lambda and a subscription filter, no app change; 171.3 stops the classic table.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
- 2026-10-28 production evidence (human, Logs Insights on /ecs/sre-bot-app, last 30 days = since 2026-09-28, the group's retention): sentinel_event_sent 41604, log_to_sentinel_error 1, sentinel_event_error 1. Sends through the HTTP Data Collector API still succeed after the announced 2026-09-14 retirement, so the integration is live and may stop without notice. Found in TASK-111.15.1 planning: the app reads SENTINEL_* only from the blob .env that entry.sh writes.

2026-10-28 (human, TASK-111.15.1 plan review): the reads move in 111.15.1, before this ruling, so stopping the blob fetch keeps sends working; this task stays at row Z2 (last) for the rebuild-or-delete ruling. AC #3 reworded: 111.12's Sentinel part is now 111.15.1's, and the ruling acts on that slice. The slice keeps slice-level credential fields rather than a [sentinel.tenant] entry (tolerated in configuration.md until this task).

2026-10-28 direction (human): the integration will be rebuilt on the Logs Ingestion API (DCE, DCR immutable id and stream), not deleted; not yet prioritised because the legacy API still accepts sends. AC #2's ruling records the target shape and credential model when planned.

2026-11-06 incident report (user-provided, not independently verified in this planning session): urgent Sentinel production migration requested outside normal queue priority after reported operational risk with legacy Data Collector dependency. User-provided desired success conditions to encode in acceptance criteria: (a) no calls to *.ods.opinsights.azure.com after cutover; (b) positive 24h ingestion evidence into DCE/DCR stream with zero 403 and SREBotSentinelSendFailed=0 (silence alone is insufficient); (c) DCE/DCR/stream/federation settings Terraform-managed and SENTINEL__SHARED_KEY removed from SSM/task definition only after verified cutover; (d) existing analytics/workbooks continue returning expected results or are updated for the new table. Attribution: user incident direction at planning kickoff, 2026-11-06.

2026-11-06 human planning checkpoint: keep the four-slice decomposition proposal pending; do not create subtasks. Authentication direction remains blocked until the platform owner confirms the deployed reference/version and federation contract (Cognito versus current IAM outbound federation). Task remains To Do at High priority. No production code, Terraform, ADR, deployment or feature work-queue changes authorized or made.

2026-12-10 (INF-039, TASK-210 plan v2, human-approved): ruling proposed and accepted by the human: rebuild, not delete. Logs Ingestion API with data collection rules, authenticated by workload identity federation from AWS (IAM outbound identity federation to a Microsoft Entra federated credential; no stored secret); three DCR tables by record shape, SREBot_Audit_CL, SREBot_SecurityEvents_CL and SREBot_LegacyEvents_CL, submitted by the human to the organisation's Sentinel repository and documented in observability.md (Sentinel tables); SREBot_CL (classic) keeps its history. Lane B takes this task as row 22.0e and TASK-25.7 as 22.0f; the sender identity, its Monitoring Metrics Publisher role per DCR and the non-public endpoint and ids are planned in 22.0e.

2026-12-10 (row 22.0e, program-scope assessment, human-approved): plan v2's in-app sender conflicted with cloud-portability.md rule 2 and reliability.md; plan v3 routes the audit stream through a CloudWatch subscription filter and the organisation's sentinel_forwarder (hub sign-in) into one rule with three data flows. Human: the bot uses the organisation's Sentinel features as advertised; their delivery is their owners'. TASK-25.7 shrinks to the line conformance test. Subtasks TASK-171.1 to 171.3 created.

2026-12-10 (TASK-171.1 human check): 5 Sentinel alert rules read SREBot_CL (4 provisioning, 1 fire drill). They keep working until TASK-171.3 because the classic table keeps its content; their replacements on SREBot_LegacyEvents_CL are created beside them by the rule owners and must be seen matching during TASK-171.2's 24 h window (AC #6). Human: more detections should follow on the new tables.

2026-12-11 (TASK-217 planning, human read-only): the classic Data Collector API still accepts the bot's posts after the announced 2026-09-14 retirement (24 h: 1298 sentinel_event_sent lines, no sentinel_event_error; two lines per post). Microsoft's docs say the endpoint stops working without a fixed stop date in force, so the classic rules can go blind at any time: one more reason to land TASK-171.2. TASK-217.1 drops the stored record's id (the URL token) from the classic webhook_sent copy; the fire-drill rule reads message_payload_channel_s and message_payload_blocks_s, so no rule changes.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-16T19:34:00Z

---

2026-11-16 (human, TASK-145.8.5 OQ8): the rebuilt archive (TASK-145.8.5.3) sends incident_channel_archived once, after a successful archive, with {incident_id, conversation_id, user_id, at} instead of the raw Slack body (which carried the verification token and response_url); observability.md gains the rule that rebuilt surfaces send named events with minimal fields. List this event in the rebuilt integration's stream.

---

created: 2026-12-08T18:53:00Z

---

2026-12-08 (TASK-191.1): retention input for the ruling. The audit table keeps records [audit] retention_days (default 90); long-term retention is the sink's. Government of Canada Event Logging Guidance points to Library and Archives Canada's 2-year retention for IT and security records (https://www.canada.ca/en/government/system/digital-government/online-security-privacy/event-logging-guidance.html); the rebuilt or replacement sink should meet it.

---
<!-- COMMENTS:END -->
