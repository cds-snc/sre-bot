---
id: TASK-191
title: >-
  Audit event catalogue: which bot actions are audited and the record shape
  every audit event carries
status: To Do
assignee: []
created_date: '2026-11-20T22:05:00Z'
updated_date: '2026-12-10T16:30:00Z'
labels:
  - audit
  - observability
  - security
dependencies:
  - TASK-171
priority: medium
type: feature
ordinal: 538000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Created 2026-11-20 (human, TASK-145.10 OQ2): the Sentinel events the bot sends today carry little (legacy {event, message} envelope; few actions emit). TASK-122 moves the audit trail into a capability and TASK-25.7 fixes the transport; neither defines the content. TASK-171 (row Z2) rules whether the bot keeps writing to Sentinel and where.

Scope (decision + catalogue, small code):
- The catalogue of auditable actions: incident declare, severity/status/role changes, close/archive, a responder's confirmation to send a security incident to the AI model (incident_security_confirmed, TASK-145.9.4.2), postmortem meeting scheduled/rescheduled/cancelled, access grants and revocations, webhook receipts, plugin/admin actions; each with its event name.
- The record shape: actor, action, target (type and id, e.g. incident id), outcome, occurred-at time, request_id, source surface; never a request body or secret (OWASP Logging Cheat Sheet when/where/who/what; OWASP Logging Vocabulary).
- observability.md amended (audit events section; replaces the interim minimal-fields rule at observability.md:20 once TASK-122 lands).
- TASK-122's AuditEvent adopts the shape; TASK-25.7 sends it.

Sources: https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html, https://cheatsheetseries.owasp.org/cheatsheets/Logging_Vocabulary_Cheat_Sheet.html, https://docs.aws.amazon.com/prescriptive-guidance/latest/logging-monitoring-for-application-owners/event-attributes.html
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 observability.md records the audit event catalogue (event names per auditable action) and the record shape (actor, action, target, outcome, occurred-at, request_id, source; no bodies or secrets)
- [ ] #2 TASK-122's AuditEvent and TASK-25.7's sink are re-scoped against the catalogue (comments on both)
- [ ] #3 Every existing emitter (legacy log_to_sentinel callers, response/ and postmortem/ Sentinel adapters) is mapped to a catalogue entry or marked for removal
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-37.6.1 plan v2, human-approved): the record shape is carved out as TASK-191.1 (row 22.6d, no wait on TASK-171); the emitter catalogue (which bot actions are audited, and the Sentinel sink) stays here behind TASK-171.

2026-12-08 (TASK-131.1): authorization decisions log as authorization_decision on the security_audit logger (observability.md). Decide whether denials join the audit record catalogue; per-request grants should not.

2026-12-10 (INF-039, TASK-210 plan v2, human-approved): webhook security events for the catalogue: SNS subscription confirmed and unsubscribed (audit records, surface webhook), SNS sender refused (security_audit event), instance create, enable and disable (legacy Slack admin, row 22.0d; WebhookAdmin already audits its writes), the API-key revoke handler's revocation.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-25T20:12:00Z

---

2026-11-25 (TASK-145.10.3 M2b plan, approved): incident_retro_scheduled (incident/postmortem/adapters/sentinel.py) is now sent once per booked or recreated meeting, not when the schedule button is pressed, with incident_id, conversation_id, user_id, meeting_id and at. It matches this catalogue's 'postmortem meeting scheduled' action; rescheduled and cancelled arrive with TASK-145.10.6.

---

created: 2026-12-08T18:53:00Z

---

2026-12-08 (TASK-191.1, human-approved): the record shape is in observability.md (Audit records). For this catalogue: (1) a 403 is not an audit record; the authorizer's authorization_decision event is, and the audit sink ships audit records plus security_audit events, so list denials as a log-sourced catalogue entry (OWASP authz_fail); every other refusal of an audited action is a record with outcome refused. (2) Action names follow the permission id grammar (<entry-point root>.<entity>.<verb>); legacy snake_case events (incident_security_confirmed, incident_retro_scheduled, incident_channel_archived) stay log events until this catalogue maps them to records.

---
<!-- COMMENTS:END -->
