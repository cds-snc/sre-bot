---
id: TASK-37.6.1
title: >-
  Webhooks slice 6.1: management service and API (coordinator of 37.6.1.1 to
  37.6.1.3)
status: To Do
assignee: []
created_date: '2026-11-25T20:49:00Z'
updated_date: '2026-12-07T17:35:00Z'
labels:
  - migration
  - webhooks
  - phase-4
milestone: m-4
dependencies:
  - TASK-37.2.2
  - TASK-37.4.1
references:
  - decisions/webhooks.md
  - decisions/managed-content.md
  - decisions/authorization.md
  - decisions/security.md
parent_task_id: TASK-37.6
priority: high
ordinal: 547000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The control-plane service and its API (decisions/webhooks.md section 5b; TASK-168 packet section 5 row 37.6a and Q10). Re-cut on 2026-12-07 (plan v2, human-approved) into three slices after the host pieces they need:
- TASK-37.6.1.1 (row 22.6e): WebhookAdmin, revision, legacy readers that prefer state (dark).
- TASK-37.6.1.2 (row 22.6f): /api/v1/webhooks routes, 403 for everyone until TASK-131.2 (developer notice).
- TASK-37.6.1.3 (row 22.8b): create and destination changes, after the cutover (TASK-37.4.3).
Host pieces built first by Lane B: TASK-28.3 (22.6a), TASK-116.1 (22.6b), TASK-131.1 with TASK-28.5 (22.6c), TASK-191.1 with TASK-122 (22.6d); TASK-131.2 (22.6g) lights the API.
Moved out: rotate the secret and set auth_tier (TASK-47); reveal (TASK-37.6.2, audited); sunset_at and expires_at (TASK-48 and the inactivity rule); per-team scope (deferred until teams are modelled, webhooks.md section 5b).
The legacy /sre webhooks surface stays until TASK-37.6.2.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 TASK-37.6.1.1, TASK-37.6.1.2 and TASK-37.6.1.3 are Done
- [ ] #2 The ADR edits of plan v2 have landed with the slices that implement them (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
## Plan v2 (2026-12-07, after the program-scope assessment; approved by the human the same day)

Supersedes plan v1. Each item gives the ADR position, prior decisions, upcoming tasks, the fix and the task-scope changes. Decisions marked **(human)** need a ruling; the rest follow from the ADRs.

### R1 Prerequisites and re-cut of row 22.6
**ADR position**
- plugin-architecture.md: a current-user contract in `contracts/`; capabilities never import `infrastructure/` or `server/`.
- authorization.md: permissions are declared through a host extension point and checked through the contract, deny by default.
- plugins.md: a permission-declaration hookspec is collected by the host.
- managed-content.md and observability.md: audit and authorization denials.

**Gaps and conflicts**
- (a) No ADR says how a route obtains the principal through the contract. dependency-injection.md's svcs `DepContainer` is the answer, as `get_ingress` already does.
- (b) errors-and-http.md places `operation_result_to_response` in `app/server/`, which a capability may not import. This is a conflict.
- (c) The problem body and audit "where" need `request_id`, which nothing binds today (TASK-28.3).
- (d) TASK-131 resolves the caller's person, and no people capability exists (TASK-83).
- (e) authorization.md maps roles only to IdP groups, but TASK-194 AC #5 grants permissions to machine principals.

**Prior decisions**
- TASK-145.7.9 OQ3 (human, 2026-11-18): an interim "scope plus typed declarer" was rejected; Lane A's HTTP declare route waits for TASK-131 and the people capability (now TASK-165.2).
- TASK-122 (human, 2026-11-20): the `AuditEvent` shape follows the audit catalogue, TASK-191 (row Z2a, waiting on 171).
- TASK-113: the first capability-to-capability import brings an import-linter layers contract.

**Upcoming tasks**
- TASK-116 (doc-2 Wave 3), 122 (Wave 4), 131 and 28.3 (doc-2 stack B): no plan, and no row in doc-11 or doc-15.
- TASK-191: row Z2a, P2.
- TASK-165.2 (Lane A, doc-15) needs 131 and the problem contract.
- TASK-194 (row 22.10, marked "ready") actually needs 131.1.

**Practice**
- Backstage declares permissions through a registry and checks them through injected services, so plugins never import an implementation ([permission check](https://backstage.io/docs/permissions/plugin-authors/02-adding-a-basic-permission-check)).
- Argo CD binds subjects or groups to roles ([RBAC](https://argo-cd.readthedocs.io/en/stable/operator-manual/rbac/)).
- FastAPI `Security` scopes are OAuth scopes in OpenAPI, so they are not used for permissions ([FastAPI scopes](https://fastapi.tiangolo.com/advanced/security/oauth2-scopes/)).
- [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457); [NIST AU-3](https://csf.tools/reference/nist-sp-800-53/r5/au/au-3/); [OCSF API Activity](https://schema.ocsf.io/1.3.0/classes/api_activity).

**Re-cut: single PRs from origin/main, taken by Lane B**

| Row | Task | What | Effect | Waits |
| --- | --- | --- | --- | --- |
| 22.6a | TASK-28.3 | request_id middleware (rename from correlation_id, echo X-Request-ID) | prod, additive | - |
| 22.6b | TASK-116.1 (new) | frozen actor reference (kind user or machine, issuer, subject, display email) and an `Authenticator` Protocol in `contracts/security/`, registered in svcs over today's implementation; edge route probe learns the contract dependency | no behaviour change | - |
| 22.6c | TASK-131.1 + TASK-28.5 (new; dark-slices exception) | `register_permissions` host hookspec; `Authorizer` Protocol; deny-by-default policy; typed `[authorization]` roles mapped to IdP groups and machine principals; membership Protocol with a fake; decision logging (decided_at, source, expires_at); `problem_for(result)` and `OperationFailed` in `contracts/`, with one host handler for that exception only (no existing response changes) and the Problem schema for OpenAPI | dark | 22.6b |
| 22.6d | TASK-191.1 (new, split from the 171 wait) + TASK-122 | record shape in observability.md: actor, action, target (kind, id, revision), outcome, occurred-at, request_id, surface, source address, optional reason. `capabilities/audit` rebuilt as a frozen event with a fake (it has no production consumer today, so this is a rebuild, not a move) | dark | 22.6a, 22.6b |
| 22.6e | TASK-37.6.1.1 (new) | `WebhookAdmin`, store writes, the legacy reader prep (R6), audit wiring, the capability layers import contract | dark; legacy readers unchanged while no record holds `state` | 22.6c, 22.6d |
| 22.6f | TASK-37.6.1.2 (new) | `/api/v1/webhooks` routes via `register_routes`, OpenAPI, developer notice | prod; 403 for everyone | 22.6e |
| 22.6g | TASK-131.2 (new) | Directory `members.hasMember` adapter, decision lifetime and privileged re-check, IdP-outage rule, the production role for `webhooks:admin` | prod; lights the API | 22.6c |
| 22.8b | TASK-37.6.1.3 (new) | create, and destination changes (R2) | prod | 22.8 (TASK-37.4.3) |

- TASK-116.2 (the move) and TASK-191.2 (the emitter catalogue, behind 171) stay off the critical path.
- Row 22.10 (TASK-194) waits 22.6c.
- Lane A hand-off: TASK-165.2 consumes 22.6b, 22.6c and 22.6g. Shared files: `contracts/plugins`, `server/lifespan.py`, the import-linter section of `app/pyproject.toml`, authorization.md, errors-and-http.md, observability.md, people-and-accounts.md.

**ADR fixes**
- errors-and-http.md: the status map moves to `contracts/` as a pure function; routes raise `OperationFailed`, which one host handler renders. Add 412 and 428 to the table (R7).
- authorization.md: roles may also bind machine principals (for TASK-194). The Migration section names TASK-131 only, per governance.md.
- dependency-injection.md: routes obtain the principal and the authorizer from svcs.

**(human) R1-D1 Interim actor identity.**
- Until TASK-83 resolves people, the audit actor is the typed actor reference (issuer and subject).
- Role membership is checked with the IdP-asserted email (`hasMember` accepts an email).
- Recorded as tolerated lines in people-and-accounts.md and authorization.md, ending at TASK-83.
- Without this, `webhooks:admin` can never be granted, since authorization.md gives an unlinked caller only `everyone`.

**(human) R1-D2 Lane B takes the host rows.** Recorded in doc-11's open decisions for Lane A.

### R2 Create waits for the pipeline (corrects v1 Q2)
**ADR position**
- security.md says "every newly issued webhook is signed from day one", but its own Migration section moves secure-by-default issuance to Phase 4. That is a conflict inside one record.
- incident-management.md rule 1: "rebuilt writers write only the end-state shape (no dual-write)". v1's dual-write broke it.

**Facts**
- Until an instance is `pipeline`, the legacy route serves it, checking only `active`. So a "signed" `aws_sns` instance created now would be a secret-URL instance in practice, with its token in button values.
- The legacy list reads `invocation_count` and `acknowledged_count` without a default, so an API-created record would break `/sre webhooks list`.

**Fix: TASK-37.6.1.3 after 22.8**
- Create issues only protocols the pipeline verifies, and the instance is served by the pipeline from birth.
- `aws_sns` requires `topic_arns`: a signature proves AWS sent the message, not which topic.
- Create stamps `record_version`.
- The legacy list gets a tolerant read (a rule-1 rollback guard, `TODO(TASK-37.6.2)`).
- security.md Migration is reworded: the control plane issues only instances verified from their first delivery; the legacy Slack create keeps issuing within the risk-accepted population until TASK-37.6.2.

**Scope changes**
- TASK-37.6.2: wait 22.13 (TASK-47), so a create exists for non-SNS senders. Its named changes gain "create issues signed instances" (kind b, user announcement).
- TASK-37.4.3: instances `WebhookAdmin` created start in `pipeline`.

### R3 Rotate to TASK-47; legacy leak = disable, then a replacement instance (corrects v1 Q3's wording)
**ADR position**
- webhooks.md §7 says a legacy rotation means a new URL. The TASK-168 review assumed `instance_ref` survives a rotation.
- The URL token is the table key, `by_ref` reads two records as ambiguous, and the records contract has no transaction.

**Practice**
- OWASP Secrets Management: revoke first, then rotate quickly ([cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)).
- Slack revokes a leaked webhook URL and issues a new one ([incoming webhooks](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks)).
- Power Automate regenerates the signature in place, and the old URL stops at once ([SAS](https://learn.microsoft.com/en-us/power-automate/regenerate-sas-key)).
- Stripe rolls a secret with up to 7 days of overlap ([webhooks](https://docs.stripe.com/webhooks)).
- Standard Webhooks signs with several secrets during rotation ([spec](https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md)).

**Fix**
- webhooks.md §7: a leaked legacy URL is answered by disabling the instance, then issuing a replacement instance (a new URL), not by rotating in place.
- Changes line: corrects the TASK-168 assumption that a legacy rotation keeps `instance_ref`.

**Scope changes**
- TASK-47 gains an AC: issue a first secret to an existing legacy instance on the same URL (needed by TASK-48 phase 5). Its revert blast radius is restated.
- Risk until TASK-37.6.2: the unpermissioned legacy toggle can re-enable a disabled instance. Named in the PR body; R6 narrows it.

### R4 Set auth_tier to TASK-47, and define it for provider-signed protocols (gap)
**Gap**
- TASK-37.4.1.1 wrote `auth_tier: legacy` on all 123 records, including the SNS ones. No ADR defines `auth_tier` for a protocol the provider signs.
- TASK-48 AC #1, the legacy-population report, would count SNS instances. TASK-49's overrides key on the tier too.

**Fix**
- webhooks.md: `auth_tier` applies to protocols that can arrive unsigned (`legacy_slack_json`, `standard_webhooks`).
- A provider-signed protocol is always `enforce`, since SNS is verified in every environment.
- TASK-37.4.2.2 (assignment) sets `enforce` with `aws_sns`.
- TASK-48 AC #1 excludes provider-signed instances.

### R5 No reveal on the API, with its reason stated
**ADR position**
- webhooks.md §5b: reveal is audited for the legacy tier.
- TASK-36.1.4 D5 (human, 2026-11-30): reveal stays for the legacy tier, audited.

**Fix**
- The API never returns a URL token, because every URL is a credential until its instance is `pipeline`. After that, a signed tier's URL is a public address, and what is shown once is the HMAC secret (TASK-47).
- AC #4 loses its reveal half.
- TASK-37.6.2 names an audited reveal over `WebhookAdmin`.

### R6 Disable and enable write `state`; the legacy readers learn `state` first (corrects v1 Q6)
**ADR position**
- incident-management.md rules 1 and 5: a rebuilt writer writes only the end-state shape, and legacy attributes are not authoritative.
- v1's write of `active` from `WebhookAdmin` broke both.
- Rule 1 names the conformant path: legacy readers are cut over first (a prepared legacy path; migration.md rule 1 permits the tagged legacy edit).

**Fix in 22.6e**
- The legacy route, legacy toggle and legacy list read `state` when present, else `active`, tagged `TODO(TASK-37.5)` or `TODO(TASK-37.6.2)`.
- The legacy toggle writes `state` and bumps `revision`.
- `WebhookAdmin` writes `state`, guarded.

Readers ship before any writer (22.6e is before 22.6f). The revert target of 22.6e reads `active` only, and no record holds `state` until 22.6f: one revert each, in reverse order.

**(human) R6-D Alternative: write `active` as a dated exception to rules 1 and 5.**
- Cheaper: no edit to the legacy data path.
- It rests on a written exception, and v2 recommends against it.

### R7 Concurrency: a `revision` that 37.8 adopts (corrects v1 Q7)
**ADR position**
- webhooks.md: conditional updates until TASK-37.8.
- managed-content.md: an audit "what" carries a version.
- outbound-clients.md: a lost guard means a new read-modify-write.
- Gap: no ETag rule, and 412 and 428 are absent from errors-and-http.md.

**Facts**
- `record_version` is already the schema marker.
- The legacy toggle, the observation and the upgrade steps change what GET returns, so a counter only `WebhookAdmin` bumps would not be a strong validator (RFC 9110 §8.8.1).

**Fix**
- `revision` starts at 1 on create, and absent reads as 0. Every writer of an admin-visible attribute bumps it: `WebhookAdmin`, the legacy toggle (R6) and the upgrade job, which gets an edit in 22.6e plus a hand-off to TASK-37.4.2.2.
- TASK-37.8 adopts `revision` as the managed-content version.
- The ETag is opaque.
- `If-Match` is required on PATCH: 412 on a mismatch, 428 when missing. It is optional on disable, enable and replay, which are target-state writes.
- A per-call `last_write_id` turns an SDK-retried write that finds its own change into a 2xx, not a false 412 (RFC 9110 §13.1.1).
- Observations are a sub-resource outside the ETag.

Sources: [AIP-154](https://google.aip.dev/154), [RFC 9110](https://httpwg.org/specs/rfc9110.html), [Kubernetes resourceVersion](https://kubernetes.io/docs/reference/using-api/api-concepts/).

### R8 Update: PATCH with a field mask; drop the dead fields
**Settled already** (human, on the task notes): destinations checked against ConfiguredSystems; protocol and `topic_arns`; owner required on create and update, optional when stored.

**Fix**
- PATCH with an explicit field mask ([AIP-134](https://google.aip.dev/134)). A PATCH that leaves the record unclaimed must set `owner`.
- 22.6e updates: owner, name, protocol, sender kinds (registered, capped; a handler kind is refused on an unsigned protocol) and `topic_arns`. None of these is read by the legacy route as a different attribute.
- Destinations move to TASK-37.6.1.3: changing them on a legacy-served instance would need `channel` dual-written (rule 1).
- GET returns `topic_arns`.
- `sunset_at` and `expires_at` are dropped. Nothing reads them, so they would be dead fields; TASK-48 and the inactivity rule add them, and AC #5 is amended.

### R9 Listing: `read_all` under the kind's item limit, paged in memory (corrects v1 Q9)
**ADR position**
- cloud-portability.md contract 4: `read_all` is never a user-facing listing, "which pages on an index query".
- TASK-27.5 (human, 2026-10-20): a paginated cursor read was rejected for now.
- managed-content.md requires an item-count limit per kind.

**Facts**
- A DynamoDB cursor carries the table key, which here is the URL token. [AIP-158](https://google.aip.dev/158): page tokens are opaque.
- The table holds 123 records.

**Fix**
- `read_all(instances, max_items=[webhooks] max_instances)`, sorted by `instance_ref`, paged in memory with an opaque token over the last `instance_ref`, with a defaulted and capped `page_size`. AIP-158 accepts in-memory paging for small collections; paging exists from day one, since adding it later is breaking.
- cloud-portability.md contract 4 gains that exception for a managed kind's admin listing.
- Records without `instance_ref` are not addressable, so the human reruns the upgrade job before 22.6g (lower the interval in the PR that sets the mode; hold deploying merges until its report is read; TASK-204 may change how).

### R10 Deliveries and replay
**Facts**
- The inbox item does not store the matched sender kind.
- `last_error` holds a closed set (transient, attempts, instance_not_found, instance_disabled, permanent, unmatched, render_failed).
- Delivery ids may contain `/`.
- The sweeper registers only at TASK-37.4.3, so deliveries and replay hold no data before 22.8.
- TASK-37.4.3 AC #13's runbook ("fix the cause, replay") needs replay by then.

**Fix**
- `last_error` becomes a `StrEnum`, read tolerantly, and is exposed as the outcome code.
- Fields: an opaque URL-safe item id, received_at, item kind, state, outcome code, attempts. The list states that it is truncated (7-day TTL, `[webhooks]` default 50, maximum 200).
- Replay builds the key from the path, so another instance's item cannot be addressed (OWASP API1). It resets attempts, extends `expires_at`, and keeps targets and steps (AC #9; TASK-37.3.1 R1-R5).
- Hand-off to TASK-37.4.3: store the matched kind id on the item, then expose it.

### R11 Per-team scope: deferred, homed correctly (corrects v1 Q11)
- authorization.md: object-level checks stay in the feature's service.
- managed-content.md: a per-team kind is scoped to the team.
- So team scope is `WebhookAdmin`'s object-level check, not TASK-131's. It is deferred because teams are not modelled yet (an owner team is a string; TASK-203 covers content ownership).
- Recorded in webhooks.md §5b and on TASK-37.6.

### R12 Audit shape
- The shape follows R1's TASK-191.1. "reason" comes from managed-content.md, not AU-3. AU-3's "source" is the caller's address.
- Refusals are audited, per managed-content.md Checks. 403s are not audited twice, since 131.1's decision log is the authorization record.
- `reason` is neutralised (control characters removed) and capped by a setting.
- The event carries no URL token and no secret.

### ADR edits (with the first PR that implements each)
- webhooks.md §5b, §7 and §10, and Migration.
- security.md Migration wording.
- errors-and-http.md: helper location, 412 and 428.
- authorization.md: machine principals, interim email membership.
- people-and-accounts.md: interim actor.
- cloud-portability.md: contract 4.
- observability.md: the audit record shape.
- dependency-injection.md: routes resolve the principal from svcs.
- managed-content.md: the revision is the future version.
- incident-management.md: no change under R6 (conformant).

### Task-file changes (after approval, through the CLI, on the implementing branch)
- New: 116.1, 131.1, 131.2, 28.5, 191.1, 37.6.1.1, 37.6.1.2, 37.6.1.3.
- TASK-37.6.1 becomes the coordinator.
- Edited: 37.6.2 (wait 22.13; create kind b; audited reveal; `state`), 37.4.2.2 (revision; `enforce` for SNS), 37.4.3 (pipeline from birth; matched kind id), 37.8 (adopts revision), 47 (first secret on an existing URL; revert), 48 (AC #1 excludes provider-signed; owns `sunset_at` and `expires_at`), 194 (waits 131.1), 122 (rebuild, 191.1 shape), 191 (split).

### Blast radius
- 22.6a: additive header.
- 22.6b to 22.6d: no behaviour change.
- 22.6e: legacy readers prefer an absent attribute, so behaviour is identical until 22.6f writes one.
- 22.6f: routes answer 403.
- 22.6g: opens them to one role.
- 22.8b: creates pipeline instances.
- Each is one revert. Ingest is untouched.

### Change notices
- 22.6a: developer FYI (X-Request-ID).
- 22.6f: developer notice, no action (packet §7.4).
- 22.6g: follow-up naming who holds `webhooks:admin`.
- 22.8b: developer notice (create).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-26 (TASK-37.2.3, human-approved S1): destinations are workplace references (system, tenant, conversation_id, triage); create and update validate a destination's system and tenant against ConfiguredSystems.

2026-11-27 (TASK-37.2.2 implementation): instances are read by instance_ref through RecordWebhookStore.by_ref (the by_instance_ref index, TASK-37.2.4); the delivery list reads the inbox's by_instance index (instance_ref, received_at in ms). Replay of a dead or render_failed item is a guarded replace from its terminal state (owner None) to retry with a due_at, through InboxStore.replace.

2026-11-30 hand-off from TASK-37.3.1 (plan v2 R1-R5, human-approved): without the reset, the sweeper dead-letters a replayed item at the attempt cap again without processing it.

2026-12-01 (TASK-37.4.1 evidence, human-approved): update also sets the optional topic_arns of an SNS instance, since most topics are learned from the TASK-37.4.2 shadow after the backfill.

2026-12-01 (human-approved): the stored owner is optional (none means unclaimed, contact = the destination channel); create and update still require and set one, and update also sets protocol and topic_arns.

2026-12-01 (TASK-37.4.1.1, human-approved): the API reads by instance_ref, so records without one are missing from it: rerun the upgrade job (dry run, apply, off) before it lists instances.

2026-12-07 (plan v2, human-approved after a program-scope assessment): R1-D1 yes (interim actor = token issuer and subject; role membership by the IdP-asserted email, until TASK-83), R1-D2 yes (Lane B builds the host rows 22.6a to 22.6g), R6 option a (legacy readers prefer state; WebhookAdmin writes state). Plan v1 superseded: it dual-wrote legacy attributes (incident-management.md rule 1), wrote active (rules 1 and 5), proposed a DynamoDB cursor (it would carry the URL token) and missed the host prerequisites.
<!-- SECTION:NOTES:END -->
