# Audit

One record per audited action: who acted, what they did to which target, when, from which surface,
and how it ended. The record shape is decisions/observability.md's (Audit records); which actions
are audited is TASK-191's catalogue. `api.py` exposes:

- `AuditCaller`: who calls an audited service (the actor, the surface and, on the HTTP API only,
  the source address); a service that audits its writes takes one first, whichever binding called
  it, and the request id comes from the bound log context;
- `AuditEvent`, `AuditTarget`, `AuditOutcome` (`applied`, `refused`, `failed`) and `AuditSurface`
  (`api`, `chat`, `job`): frozen values that refuse a malformed record when built;
- the `AuditTrail` Protocol: async `record(event)` returning an `OperationResult[None]`, never
  raising;
- `build_audit_trail(services)`: the trail on the resolved records contract and the `[audit]` table.

An emitter records after its change commits, and when it refuses one for a reason other than a
missing permission: a 403 is already the authorizer's `authorization_decision` line. The trail
logs the event as one `audit_event` line on the `security_audit` logger, then stores it in
`sre_bot_audit_trail` under `<target kind>#<target id>`, sorted by time, expiring after
`[audit] retention_days`. A failed store write logs `audit_store_failed` with the whole event at
ERROR and never undoes the emitter's change.

The actor is its kind, issuer and subject (the person id after TASK-83), never an email. A reason
is made one line without hidden characters and capped at `[audit] reason_max_chars`. No secret,
token or payload enters a record.

Tests record through `adapters/in_memory.py`'s `InMemoryAuditTrail`, which keeps the events in
order and can be told to fail.

## Classification

generic

## Feature consumers

- features.incident.response
- features.incident.postmortem

Prose consumers: both incident subdomains move their Sentinel events onto audit records under
TASK-191's catalogue. The webhooks capability's `WebhookAdmin` records every instance write and
refusal (TASK-37.6.1.1), and the people capability records identity links (TASK-83.4).
