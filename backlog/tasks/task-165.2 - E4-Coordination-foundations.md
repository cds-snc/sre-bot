---
id: TASK-165.2
title: E4 Coordination foundations
status: To Do
assignee: []
created_date: '2026-11-03T18:58:00Z'
updated_date: '2026-12-11T21:39:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-131
  - TASK-83.4
  - TASK-83.5
  - TASK-83.6
  - TASK-83.16
references:
  - .claude/skills/domain-model-evolution/SKILL.md
parent_task_id: TASK-165
type: feature
ordinal: 463000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Coordinated incidents need a stable service and authorization foundation before engagements can be enabled: a coordination ADR, incident HTTP API, member and engagement records, and a person-based roster. The atomic-record-write/outbox work remains tracked by TASK-34, and E4 uses the people capability from TASK-83.4. The coordination model must not depend on Google group membership being standardized.

The coordination ADR records the work model proposed in large-scale-incident-analysis.md section 5.14, on top of the shared action-item type decided in decisions/incident-management.md (D34): optional findings with an external reference, never a vulnerability register (D35); per-repository fix progress on action items (D36); items on the incident doing the work with root-scoped reporting and preserved ownership/visibility (D37); incident-wide embargo and tracked disclosure dates, never automatic publication (D38). Store the reviewed scenario/cardinality matrix, assumptions and migration questions in the approved task plan. The G1 VDP walk-through can amend these before E6 starts; a pivot must update affected ADRs, consumer tasks, dependencies and delivery maps before implementation.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The coordination decisions are recorded in a new decisions/incident-coordination.md, with required riders to reliability.md, authorization.md, errors-and-http.md, and feature-packages.md.
- [ ] #2 An incident HTTP API base exposes incident read/list operations with the repository error mapping and caller identity boundaries.
- [ ] #3 Member and engagement persistence is available through typed contracts and fakes, with no cross-domain concrete infrastructure imports.
- [ ] #4 A person-based roster supports role-derived and manually added members, and every incident read path, the AI reads included (summarize, draft, status-update drafting, wherever they are run from), enforces the visibility policy; authorization does not expand IdP or platform groups.
- [ ] #5 Atomic multi-item writes and the outbox relay are usable by coordination through TASK-34, and targeted tests cover success, authorization, embargo visibility, and error mapping.
- [ ] #6 The incident HTTP API routes pass the TASK-163 edge test with no terraform change (under /api/v1/, authenticated by get_current_user unless public by decision); if this is the first authenticated /api/v1 route live in production, deploy-checks post edge runs with a Backstage token (bad token 401 with WWW-Authenticate: Bearer, valid token outside 401/403); POST bodies over 8 KB are blocked by the WAF Common Rule Set outside /hook/, so the API sizes requests under it or the epic records a scope-down decision
- [ ] #7 decisions/incident-coordination.md records D35–D38 (findings as optional records with an external reference and never a register, per-repository progress on action items, where action items live with the root incident id, incident-wide embargo with tracked disclosure dates) and adds no task or action-item record type beside the core/ one.
- [ ] #8 The approved task plan retains a human-reviewed six-scenario cardinality matrix (CVE, credentials, platform outage, vendor, privacy, VDP/pentest report), including many issues across many teams/repositories and products with no repository. The ADR records ownership, lifecycle and visibility invariants; exhaustive field lists stay in plans/code. Behavioral tests cover the foundation cases introduced here, with later cases assigned to their owning epics.
- [ ] #9 The incident API distinguishes explicitly extensible classification/display values from closed lifecycle and authorization values. Contract tests preserve existing records/responses, reject unsupported commands and transitions, and never grant access for unknown values. Unknown read classifications must remain visibly unknown, not become success states; surface tasks inherit that compatibility requirement.
- [ ] #10 If app/bin/baselines/package_shape.txt still holds the people capability's readme-consumers entry, it is deleted and the capability README names this consumer
- [ ] #11 POST /api/v1/incidents declares an incident through incident.response's declare service (moved from TASK-145.7.9 on 2026-11-18, superseding the route placement of TASK-145.7.7 R6): Idempotency-Key required, scoped per caller and mapped to the incident id, request fingerprint kept with the claim, 400 missing / 409 in progress / 422 reused with a different body as RFC 9457 problem details, a replay returns the stored incident; the rule is written into decisions/reliability.md in this change (IETF draft-ietf-httpapi-idempotency-key-header); declared permission incident.declare (TASK-131); the declarer is a person reference (TASK-83.4/83.8); one router tag, success and error-mapping tests
- [ ] #12 POST /api/v1/incidents refuses a severity outside [incident_core] offered_severities with a 422 problem detail, checked when the request arrives; a replay of a stored declare is not re-checked (decisions/incident-management.md, TASK-199); success, refusal and replay tests
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-18 (human, TASK-145.7.9 OQ3): the HTTP declare route moved here from TASK-145.7.9, since this task owns the incident HTTP API base, caller identity and the edge test; needs TASK-131 (declared permissions). The declare service it calls is platform-neutral (TASK-145.7.9).

2026-12-01 (human, TASK-145.9.4 assessment): AC #4 names the AI reads. Summarize, draft and status-update drafting read the primary conversation wherever they are run from; not reachable from another conversation while an incident has one.

2026-12-01 (human, TASK-145.9.4.3): the API maps the AI refusals as two kinds: SECURITY_CONFIRMATION_REQUIRED and SECURITY_FLAG_UNREADABLE ask for the confirmation field, SECURITY_INCIDENT_AI_OFF is final (never retried with the field). The HTTP status is decided here; the result status is PERMANENT_ERROR.

2026-12-11 (TASK-215, SEC.2d plan v2, human): the WAF's 8 KB body rule no longer blocks on /api/v1/ (it only labels there; the app's 512 KiB cap is the body limit, security.md Edge limits). This task's API bodies need no scope-down decision; the per-address edge limit on /api/v1/ is waf_api_rate_limit_per_address (default 6,000 per 5 min), to be reset from measured Backstage volume.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-17T20:56:00Z

---

2026-11-17 (human, TASK-145.8.3 OQ2): L6a ships the security flag as editable by anyone who passes the incident's command check (incident-management.md:40 reworded; "the coordinator" was undefined). Decide here, with the visibility policy, whether editing the flag (especially true -> false) is restricted and to whom, and define the coordinator role if one is needed.

---

created: 2026-12-01T20:31:00Z

---

2026-12-01 (TASK-145.12.2 program-scope assessment, proposed): AC #2 (incident list) and AC #4 (visibility) should name listing explicitly: every listing of incidents, over HTTP or in Slack, pages on an index query (cloud-portability.md contract 4; AIP-158: pagination at the outset) and enforces the visibility policy. /sre incident list and stale are proposed for retirement in TASK-145.12.2, so a Slack listing, if wanted, is built here over the HTTP one. Needs the human's AC edit.

---

created: 2026-12-09T15:30:00Z

---

TASK-207.3 (2026-12-09): the declare now has an early part (record, conversation and binding, announcement, the declarer's and groups' invite) and a later part (on-call lookup, report, video call, set-up, links, posts, the on-call people's invite, list row). The later part runs in the Slack listener after the ack until the queue exists (TASK-34); POST /api/v1/incidents should put it on the queue as a consumer. It needs only the record, the placement and the declarer: request-only inputs (policy help) are used in the early part (decisions/incident-management.md Declare, 2026-12-09).

---

created: 2026-12-09T22:00:00Z

---

2026-12-09 (program-scope people review, human-requested): the roster needs populated people, not only the capability, so E4 now also waits on TASK-83.5 (Google identities), TASK-83.6 (Slack accounts linked through sso_email) and TASK-83.16 (Backstage callers linked at the HTTP entry point). E4 is a new consumer, so it reads people directly: the shadow comparison in TASK-83 AC #2 governs existing consumers switching over, not new records. E4 does not need TASK-83.8 (Slack entry-point resolution, which waits on TASK-26.2): it resolves Slack accounts through the people capability's api.py. Open for row 1 (the coordination ADR): how a new record refers to a participant who can never be a person (vendor, external reporter, Slack guest or Slack Connect user); people-and-accounts.md states records store a person id and that accounts may be unlinked, but not what a record stores for an unlinked account; decide it against the vendor and VDP scenarios, amending people-and-accounts.md if needed. Open: E4 waits on all of TASK-131, whose AC #3 needs callers resolved to people (see the TASK-131 comment of the same date).

---
<!-- COMMENTS:END -->
