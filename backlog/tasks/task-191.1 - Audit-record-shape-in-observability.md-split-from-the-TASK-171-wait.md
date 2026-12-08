---
id: TASK-191.1
title: Audit record shape in observability.md (split from the TASK-171 wait)
status: Done
assignee: []
created_date: '2026-12-07T16:36:00Z'
updated_date: '2026-12-08T19:21:00Z'
labels:
  - audit
  - observability
dependencies:
  - TASK-28.3
  - TASK-116.1
parent_task_id: TASK-191
priority: high
ordinal: 571000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Carved out of TASK-191 on 2026-12-07 (TASK-37.6.1 plan v2 R1/R12, human-approved), row 22.6d, one PR with TASK-122. The 2026-11-20 ruling on TASK-122 makes its AuditEvent follow TASK-191's shape; the shape does not depend on TASK-171's transport decision, the emitter catalogue does (TASK-191 remainder).

Shape (NIST SP 800-53 AU-3 what, when, where, source, outcome, identity; OCSF API Activity as a cross-check; managed-content.md adds the reason):
- actor (the actor reference from TASK-116.1; interim issuer and subject until TASK-83), action, target (kind, id, revision), outcome (applied, refused with a code, failed), occurred_at, request_id, surface, source address, optional reason (neutralised, capped by a setting).
- Never a secret, a token or a payload.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 observability.md records the audit record shape with its AU-3 mapping and the reason field (review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-08, human-approved; one dark PR with TASK-122, row 22.6d).
1. decisions/observability.md gains an 'Audit records' section: actor (kind, issuer, subject; never an email; person id after TASK-83), action (<entry-point root>.<entity>.<verb>, lowercase dotted, like permission ids), target (kind, id, optional revision), outcome (applied, refused, failed; an error_code on refused and failed), occurred_at (UTC), surface (api, chat, job), source address (HTTP only), request_id, optional reason (single line, neutralised, capped by [audit] reason_max_chars); never a secret, token, payload or email. NIST AU-3 mapping per field; OCSF API Activity as a cross-check (user -> type_id 1, machine -> 4; issuer -> idp; subject -> uid).
2. Denials: every decision stays an authorization_decision on security_audit; a 403 makes no audit record (TASK-37.6.1 ruling); other refusals of an audited action do. The audit stream sent off-host is audit records plus security_audit events, so denials reach the SIEM (OWASP authz_fail).
3. Failure: the record follows the commit; a failed store write logs the whole event at ERROR on security_audit (AU-5 alert, AU-5(5) alternate) and never undoes the change; atomic with TASK-34 or TASK-83.2. managed-content.md gains the same rule.
4. Close observability.md:20's interim rule and :57's correlation_id tolerated line; tolerate the table's physical names and unused indexes.
5. security.md: the app trusts forwarded headers only from the load balancer subnets; request.client is the caller.
6. outbound-clients.md: the Sentinel sink becomes a capabilities/audit adapter (TASK-25.7).
7. Comments on TASK-191, 25.7, 34, 171 and 83.4.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-08 implemented (plan v2, Q1-Q10 human-approved). observability.md gains 'Audit records' (field table with AU-3 and OCSF mapping, the action grammar, the one-line capped reason, no email), the 403 rule (the authorizer's decision event, shipped by the audit sink with the records), 'An audit record follows the commit' (ERROR log of the whole record, never undoing the change, atomic with TASK-34 or 83.2), the audit table as a log destination, and the tolerated table names; managed-content.md, security.md (proxy trust as deployed), outbound-clients.md, plugins.md and plugin-architecture.md updated. display_email is excluded (people-and-accounts.md:31). Comments on TASK-191, 25.7, 34, 171, 83.4. Verified: ruff; check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references, check-fake-coverage OK; mypy 30 errors in 9 untouched files (baseline); pytest tests --ignore=tests/smoke 9569 passed.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
observability.md records the audit record shape (actor kind, issuer, subject; action; target; outcome with error code; occurred_at; surface and source address; request_id; capped one-line reason; no email) with its AU-3 and OCSF mapping, the 403 rule and the follow-the-commit rule; managed-content, security, outbound-clients and plugins ADRs updated.
<!-- SECTION:FINAL_SUMMARY:END -->
