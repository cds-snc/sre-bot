---
id: TASK-191
title: >-
  Audit event catalogue: which bot actions are audited and the record shape
  every audit event carries
status: To Do
assignee: []
created_date: '2026-11-20T22:05:00Z'
updated_date: '2026-12-18T16:27:00Z'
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
- [ ] #2 Every existing emitter (legacy log_to_sentinel callers, response/ and postmortem/ Sentinel adapters) is mapped to a catalogue entry or marked for removal
- [ ] #3 A new audit or legacy-event field reaches Sentinel in order: its column in the Sentinel repository, then observability.md's column sources, then the mapping in tests/integration/infrastructure/logging/test_logging_sentinel_tables_line_fields.py
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07 (TASK-37.6.1 plan v2, human-approved): the record shape is carved out as TASK-191.1 (row 22.6d, no wait on TASK-171); the emitter catalogue (which bot actions are audited, and the Sentinel sink) stays here behind TASK-171.

2026-12-08 (TASK-131.1): authorization decisions log as authorization_decision on the security_audit logger (observability.md). Decide whether denials join the audit record catalogue; per-request grants should not.

2026-12-10 (INF-039, TASK-210 plan v2, human-approved): webhook security events for the catalogue: SNS subscription confirmed and unsubscribed (audit records, surface webhook), SNS sender refused (security_audit event), instance create, enable and disable (legacy Slack admin, row 22.0d; WebhookAdmin already audits its writes), the API-key revoke handler's revocation.

2026-12-11 (TASK-25.7, row 22.0f): since TASK-171 plan v3 the bot sends nothing to Sentinel itself and TASK-25.7 is a line conformance test, not a sink; the former AC (re-scope TASK-122's AuditEvent and TASK-25.7's sink) is replaced by the column order AC. The conformance test fails on any audit_event or sentinel_legacy field without a column, so a catalogue field lands with its Sentinel column and ADR line in the same change. SREBot_LegacyEvents_CL gained RequestId (observability.md 2026-12-11).

2026-12-11 (TASK-37.6.4): catalogue entries landed for the legacy Slack admin: webhooks.instance.create, .enable and .disable, surface chat. The chat-surface actor reference is decided in people-and-accounts.md (Slack: user, slack:<the user's own team id>, Slack user id); TASK-145.10.6's events reuse it.

2026-12-11 (TASK-217 plan v2, human-approved, note A3): candidate for the catalogue: a /hook request with an unknown or inactive legacy token is a failed authentication (OWASP Logging Vocabulary authn_fail) and today leaves only CloudWatch lines (webhook_invocation with instance_ref null, the access line's 404 on /hook/{webhook_id}). If it becomes a security_audit event (SREBot_SecurityEvents_CL, no Sentinel change), bound its volume first: one event per address per window, aligned with TASK-49's per-address count and negative cache for unknown ids; never the URL token or a digest of it (security.md).

2026-12-18 (TASK-232): the http_request_completed access event is application log data, not an audit record. It stays out of the catalogue and the Sentinel audit stream.

2026-12-18 (TASK-165.2.7 D6, human): add incident.member.add and incident.member.remove to the catalogue: target kind incident_member, id <incident id>/<person id> (<incident id>/slack:<user id> for a pick linked to no person), Slack actor reference, outcomes applied, refused (PERSON_NOT_LINKED, PERSON_INACTIVE, INCIDENT_MEMBERS_LIMIT; one refused record with target kind incident for a submitter outside member_change_roles or linked to no person), failed (INCIDENT_MEMBER_WRITE_FAILED). Incident role changes are still not audited.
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

created: 2026-12-14T22:56:00Z

---

2026-12-14 (TASK-145.10.6.3): the postmortem meeting now sends three log events through one sink (app/features/incident/postmortem/adapters/sentinel.py): incident_retro_scheduled, incident_retro_rescheduled (plus previous_start and start) and incident_retro_cancelled, each with incident_id, conversation_id, user_id, meeting_id and at. Map them to audit records incident.postmortem_meeting.schedule, reschedule and cancel with outcome applied; a role refusal (INCIDENT_ROLE_REQUIRED, logged once as incident_role_refused) is the same action with outcome refused. The actor is a chat account (workspace and user id): how an audit record names it is a people-and-accounts.md gap to decide with this catalogue.

---
<!-- COMMENTS:END -->
