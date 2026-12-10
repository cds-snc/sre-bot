---
id: TASK-25.7
title: >-
  Conformance test: every audit-stream log line carries the fields the Sentinel
  rule maps to its table
status: To Do
assignee: []
created_date: 2026-09-18 16:51
updated_date: '2026-12-10T21:39:00Z'
labels:
  - clients
  - phase-3
milestone: m-3
dependencies:
  - TASK-106
  - TASK-122
  - TASK-171
references:
  - decisions/outbound-clients.md
  - decisions/sdk-typing.md
  - app/integrations/sentinel/client.py
  - app/infrastructure/audit
  - decisions/plugin-architecture.md
  - https://github.com/cds-snc/sre-bot/issues/1603
parent_task_id: TASK-25
priority: medium
ordinal: 240000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-09-18 (human decision: every vendor conforms to decisions/outbound-clients.md).

TODAY (verified 2026-09-18). app/integrations/sentinel/client.py (190 lines):
- It builds the Azure Log Analytics HMAC signature and posts with requests (timeout=60, no retry policy).
- It also holds audit behaviour: send_event, log_to_sentinel and log_audit_event, the last documented as 'never raises; always logs and returns a status bool'.
- It imports infrastructure.audit.models.AuditEvent, which breaks the rule that integrations imports nothing above infrastructure.operations (TASK-18's contract c).
- It reads settings into module constants at import time.
- It has no classify_sentinel_error.

CONSUMERS (re-grep): log_to_sentinel is called from api/v1/routes/webhooks.py, modules/provisioning/entities.py and five modules/incident files (notify_stale_incident_channels, incident, incident_alert, incident_conversation, incident_helper). log_audit_event has its own callers in the audit path.

DESIGN QUESTION FOR THE PLANNER (raise it in chat, do not decide it in the plan). The audit sink is a cross-cutting, business-agnostic capability, and infrastructure/audit already exists. A likely home is a Sentinel implementation of an audit-sink Protocol in infrastructure/audit (Path A, decisions/layers.md), which keeps the never-raise policy there and leaves the vendor package pure. Confirm against layers.md and decisions/workplace-systems.md, since Sentinel is a hosting-type backing service, not a workplace system.

TARGET. The vendor package exports a factory for the signed HTTP client (explicit timeout, retry configured once) and classify_sentinel_error only. The audit policy (never-raise, payload serialization) lives with its owner, and the vendor package no longer imports infrastructure.audit.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A test emits audit_event, another security_audit event and a sentinel_legacy line through the production log pipeline and asserts each rendered JSON line carries the fields observability.md (Sentinel tables, column sources) maps to its table's columns, and no field the redactor masks
- [ ] #2 The test fails when a mapped field is renamed or dropped, naming the field and the table
- [ ] #3 ruff and the targeted tests pass, with output recorded in notes
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 (INF-039, TASK-210 plan v2, human-approved): the Sentinel adapter of the audit sink, row 22.0f (Lane B), after TASK-171 (22.0e): sends audit records to SREBot_Audit_CL, security_audit events to SREBot_SecurityEvents_CL and the legacy envelope to SREBot_LegacyEvents_CL with the shapes in observability.md, plus a conformance test that every row has exactly the documented columns.

2026-12-10 (TASK-171 plan v3, human-approved after the program-scope assessment): the bot no longer sends to Sentinel itself; the audit stream reaches the three tables through a CloudWatch subscription filter and the organisation's forwarder. The client factory, classify_sentinel_error and the audit capability's Sentinel adapter lose their reason to exist (TASK-171.3 deletes the vendor package). This task shrinks to the line conformance test, row 22.0f, after TASK-171.1. The description above is history.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-09-24 20:10

---

2026-09-24: the owner of the audit sink is decided by decisions/plugin-architecture.md. The audit trail is a capability (app/capabilities/audit/, TASK-122), and Sentinel is one of its sinks, so the sink goes to that capability's adapters/. It does not go to infrastructure/, which is hosting-only. Integrations may import only app/contracts/ shared types (TASK-106).

---

created: 2026-10-27T20:32:00Z

---

2026-10-27 (TASK-111.12 planning): depends on TASK-171. If 171 rules the Sentinel integration deleted, this task closes as superseded; if rebuilt, the contract applies to the Logs Ingestion client.

---

created: 2026-11-20T14:47:00Z

---

2026-11-20 (TASK-36.2, human): add the TASK-36.2 webhook pin (tests/integration/legacy_surface/test_webhook_route_*_surface.py, Sentinel webhook_sent asserted at send_event) to the consumer re-grep; rewire its fixture, assertions unchanged.

---

created: 2026-11-20T22:04:00Z

---

2026-11-20 (human, TASK-145.10 program-scope rulings): the consumer re-grep must include the rebuilt Sentinel sinks features/incident/response/adapters/sentinel.py (TASK-145.8.5.3) and features/incident/postmortem/adapters/sentinel.py (TASK-145.10.3); both are interim and repoint onto the audit capability. Event content follows the new audit event catalogue task.

---

created: 2026-11-20T22:05:00Z

---

2026-11-20: the audit event catalogue task is TASK-191.

---

created: 2026-12-08T18:53:00Z

---

2026-12-08 (TASK-122): infrastructure/audit and the vendor package's log_audit_event are deleted; the vendor package no longer imports infrastructure. The sink is an adapter in capabilities/audit/adapters/, fed by the capabilities/audit AuditEvent, and ships the whole audit stream: audit records and security_audit events (authorization denials included; observability.md Audit records). The design question about infrastructure/audit and a decisions/layers.md is answered: that ADR does not exist and the capability owns the sink; whether Sentinel stays is TASK-171's ruling.

---
<!-- COMMENTS:END -->
