---
id: TASK-25.7
title: >-
  Conformance test: every audit-stream log line carries the fields the Sentinel
  rule maps to its table
status: Done
assignee: []
created_date: 2026-09-18 16:51
updated_date: '2026-12-11T00:15:00Z'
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
- [x] #1 A test emits audit_event, another security_audit event and a sentinel_legacy line through the production log pipeline and asserts each rendered JSON line carries the fields observability.md (Sentinel tables, column sources) maps to its table's columns, and no field the redactor masks
- [x] #2 The test fails when a mapped field is renamed or dropped, naming the field and the table
- [x] #3 ruff and the targeted tests pass, with output recorded in notes
- [x] #4 The audit_event and sentinel_legacy lines carry no top-level field beyond the mapped fields and the pipeline's own fields (logger, timestamp, level, service.name, service.instance.id, code.*), failing with the field and the table that would drop it
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-11 (row 22.0f, after a program-scope assessment against testing.md and observability.md).

1. Move process_logging_state from tests/unit/infrastructure/logging/conftest.py to tests/fixtures/logging_state.py; the unit conftest imports it (as tests/conftest.py imports the service registry fixture). No assertion changes.
2. New integration test tests/integration/infrastructure/logging/test_logging_sentinel_tables_line_fields.py (testing.md: components wired with in-memory fakes):
   - Fixture: the real production pipeline (configure_logging production, _is_test_environment off) with static fields from build_service_identity, the production [logging] slice from the configuration loader, structlog's logger cache off so module loggers keep no production configuration, output on a StringIO, request_id bound through structlog.contextvars.
   - Emitters: RecordAuditTrail.record over InMemoryRecordStore with every optional field set (audit_event); report_sns_sender with an unlisted runtime-built topic (webhook_sns_sender_unlisted on security_audit); log_to_sentinel with send_event patched (sentinel_legacy).
   - Contract table copying observability.md Sentinel tables column sources, plus the routing keys (logger, and event audit_event for the audit table).
   - AC1: every mapped field present, no value masked, every mapped name and legacy message key unmasked by mask_sensitive_data with the production extra keys, legacy message a flat str map.
   - AC2: a helper reports table.column and field for each missing field; a parametrized test drops each mapped field from a rendered line and asserts the message names table and field.
   - AC4: audit and legacy lines carry no field outside the mapping and the pipeline's own fields; security lines exempt (Fields takes the rest).
3. observability.md Checks: one line naming the test.
4. CLI notes: TASK-191 (AC2 reworded: a new audit column is a Sentinel repository column first, then observability.md, then this test's mapping), TASK-171.2 (the filter selects the logger values the test pins), TASK-171.3 (repoint the test's log_to_sentinel import).
5. Gates: ruff and targeted folders during work; mypy then pytest once each under the heavy-gates lock; the five make checks.
Change notice: short contributor notice (an audit-stream field change now fails this test; Sentinel repository first).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-10 (INF-039, TASK-210 plan v2, human-approved): the Sentinel adapter of the audit sink, row 22.0f (Lane B), after TASK-171 (22.0e): sends audit records to SREBot_Audit_CL, security_audit events to SREBot_SecurityEvents_CL and the legacy envelope to SREBot_LegacyEvents_CL with the shapes in observability.md, plus a conformance test that every row has exactly the documented columns.

2026-12-10 (TASK-171 plan v3, human-approved after the program-scope assessment): the bot no longer sends to Sentinel itself; the audit stream reaches the three tables through a CloudWatch subscription filter and the organisation's forwarder. The client factory, classify_sentinel_error and the audit capability's Sentinel adapter lose their reason to exist (TASK-171.3 deletes the vendor package). This task shrinks to the line conformance test, row 22.0f, after TASK-171.1. The description above is history.

2026-12-11 implementation:
- process_logging_state now wraps tests/fixtures/logging_state.py preserved_logging_state; the unit logging conftest keeps its fixture name, no assertion changed.
- New integration test tests/integration/infrastructure/logging/test_logging_sentinel_tables_line_fields.py: real production pipeline (service identity static fields, production [logging] slice, logger cache off), audit_event from RecordAuditTrail over InMemoryRecordStore, webhook_sns_sender_unlisted from report_sns_sender, sentinel_legacy from log_to_sentinel (send_event stubbed; the function is imported at module level because the integration conftest replaces the module attribute with a mock).
- AC1: each table's column sources present and unmasked, routing keys (logger, event) match, security line is not audit_event, legacy message a flat str map, every mapped name and legacy message key passes mask_sensitive_data with the production extra keys unchanged.
- AC2: missing_fields names table.column and field; a parametrized test drops each mapped field (34 cases) from a real line and asserts both are named.
- AC4: unmapped_fields on audit and legacy lines; a test adds a field and asserts the field and table are named.
- Finding (human decision 2026-12-11): legacy lines carry request_id from the request middleware but the ADR mapped no column, so Sentinel would drop it; SREBot_LegacyEvents_CL gains RequestId from request_id (observability.md column sources, Checks line, change log). The human's Sentinel repository PR adds the column with the data flows. Notes on TASK-191 (AC reworded), TASK-171.2, TASK-171.3.
- Targeted: tests/integration/infrastructure/logging + tests/unit/infrastructure/logging: 156 passed. Leak order check (new test first, then unit capabilities/audit, capabilities/webhooks, integrations/sentinel, server/security): 1072 passed.
- make check-import-contracts (19 kept, 0 broken), check-settings-key-ownership OK, check-package-shape OK (2 baselined), check-test-seams OK (38 + 4 baselined), check-task-references OK (89 baselined).

Full gates 2026-12-11, sequential under the heavy-gates lock: mypy . --exclude .venv: Found 28 errors in 8 files (checked 570 source files), the known baseline, none in touched files; pytest tests --ignore=tests/smoke: 10253 passed in 359.21s. ruff check on the touched test paths: All checks passed.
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

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Conformance test for the audit-stream lines: an audit_event, a security_audit event and a sentinel_legacy line rendered by the production pipeline carry every field observability.md maps to their Sentinel table, unmasked and with their routing keys; audit and legacy lines carry no field their table would drop; a dropped or added field fails naming the field and the table. SREBot_LegacyEvents_CL gains RequestId (human decision). process_logging_state moved to tests/fixtures/logging_state.py. Test-only; no production change.
<!-- SECTION:FINAL_SUMMARY:END -->
