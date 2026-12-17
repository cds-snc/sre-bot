---
id: TASK-122
title: >-
  Move the audit trail from app/infrastructure/audit/ to the
  app/capabilities/audit/ capability, with the Sentinel sink as its adapter
status: Done
assignee: []
created_date: 2026-09-24 20:00
updated_date: '2026-12-08T19:21:00Z'
labels:
  - plugin-architecture
  - capabilities
  - audit
milestone: m-7
dependencies:
  - TASK-191.1
  - TASK-116.1
references:
  - decisions/plugin-architecture.md
  - decisions/cloud-portability.md
  - decisions/observability.md
  - https://github.com/cds-snc/sre-bot/issues/1665
priority: medium
type: task
ordinal: 264000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/plugin-architecture.md lists the audit trail among the shared business capabilities (with approvals, notifications, people and workplace systems), and its Migration moves audit to app/capabilities/. Today app/infrastructure/audit/ holds AuditEvent and AuditTrailService on RecordStore. integrations/sentinel imports infrastructure.audit.models, one of the integrations -> infrastructure imports import-linter must eventually reject.

Scope:
- create app/capabilities/audit/ with api.py (the Protocol, AuditEvent and the provider function), store.py persisting through the records contract resolved from the registry, an in-memory fake, and a README with its classification and feature consumers;
- repoint every consumer;
- delete app/infrastructure/audit/ with no re-export.
The Sentinel sink moves out of integrations/sentinel into this capability's adapters/ under TASK-25.7, which depends on this ticket. This takes over the audit part of TASK-27.3.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 app/capabilities/audit/ exposes api.py and persists through the records contract; its README states the classification and feature consumers
- [x] #2 An in-memory fake of the audit Protocol lives in the package and is exercised by tests; the write_audit_event monkeypatch doubles are replaced by it
- [x] #3 app/infrastructure/audit/ is deleted with no re-export; grep finds no import of the old path
- [x] #4 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [x] #5 The adapter and the in_memory.py fake explicitly subclass the api.py Protocol; the AuditTrailService line is removed from app/bin/baselines/fake_coverage.txt and make check-fake-coverage passes
- [x] #6 If no earlier cross-area capability built it, this task adds the [plugins.shared] enablement table (plugins.md, product-scope.md, 2026-11-06) and puts the audit capability's key there
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-08, human-approved; one dark PR with TASK-191.1, row 22.6d). A rebuild, not a move: nothing in production calls app/infrastructure/audit.
1. Tests first: event validation (action format, error_code rule, aware time, reason neutralised and capped), the store item round trip and its table layout drift test against terraform, record() logging first and a store failure logged at ERROR without raising, request_id taken from the bound log context, the fake, plugin loading with [plugins.shared].
2. app/capabilities/audit: api.py (AuditOutcome, AuditSurface, AuditTarget, AuditEvent frozen dataclasses; AuditTrail Protocol with record(event) -> OperationResult; build_audit_trail(services)); store on the records contract over the existing sre_bot_audit_trail table (pk '<kind>#<id>', sk '<occurred_at>#<uuid7>', TTL from [audit] retention_days 90; existing indexes declared, unused); an in-memory fake subclassing the Protocol; settings.py ([audit] table_name, retention_days, reason_max_chars); plugin.py (register_requirements -> []); README (generic; feature consumers).
3. Entry point 'audit' in app/pyproject.toml; [plugins.shared] in config/base.toml with audit = true (AC #6); plugins.md records the table as built.
4. Delete app/infrastructure/audit and its tests, integrations/sentinel log_audit_event (no caller), the host_configuration slice import, the import-linter lines and the TASK-122 ignore, the fake_coverage baseline line and the integration autouse mock.
5. No read API until a reader exists. No terraform.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 implemented (plan v2, human-approved): a rebuild, nothing in production called the old package. capabilities/audit: domain.py (AuditEvent, AuditTarget, AuditOutcome, AuditSurface, neutralise_reason), api.py (AuditTrail Protocol, build_audit_trail), store.py (RecordAuditTrail over the existing sre_bot_audit_trail table, logs audit_event on security_audit before the put, audit_store_failed at ERROR on failure or raise, never raises), providers.py, adapters/in_memory.py (InMemoryAuditTrail subclassing the Protocol), settings.py ([audit] table_name, retention_days 90, reason_max_chars 500), plugin.py, README (generic). Entry point audit; [plugins.shared] built (PluginsSettings.shared required; generator now writes a cross-area capability's key there). AUDIT_STORE_FAILED joins the error-code registry. Deleted: app/infrastructure/audit and its tests, integrations/sentinel log_audit_event (no caller), the integration autouse audit mock, three import-linter ignore entries and a source module, the fake_coverage baseline line. No read API until a reader exists; no terraform. Verified: as TASK-191.1's notes (pytest 9569 passed).
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-20T22:04:00Z

---

2026-11-20 (human, TASK-145.10 program-scope rulings): the AuditEvent shape this capability exposes follows the new audit event catalogue task (which events, actor/action/target/outcome/time/request_id). Consumers to repoint include features/incident/response/adapters/sentinel.py and features/incident/postmortem/adapters/sentinel.py.

---

created: 2026-11-20T22:05:00Z

---

2026-11-20: the audit event catalogue task is TASK-191 (depends on TASK-171); this task's AuditEvent adopts its shape.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
capabilities/audit rebuilt on the records contract over the existing audit table (log line first, ERROR log on a failed store write, never raises), with an in-memory fake, an audit entry point and the new [plugins.shared] table; infrastructure/audit and log_audit_event deleted.
<!-- SECTION:FINAL_SUMMARY:END -->
