---
id: TASK-145.10.5
title: 'M4a Dark: core incident-role check for changes to the postmortem meeting'
status: Done
assignee: []
created_date: '2026-11-20T22:05:00Z'
updated_date: '2026-12-09T00:39:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.10.4
parent_task_id: TASK-145.10
priority: medium
ordinal: 536000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M4a. Dark. A check in core/api.py: changes to the postmortem meeting (reschedule, cancel, follow-up) are allowed to the incident commander, operations lead or postmortem owner on the record, falling back to declared_by when no role is set; a refusal is answered privately with an explicit error code. The first booking stays open to any channel member. ADR: incident-management.md rule (authorization.md: object-level checks stay in the feature; feature-packages.md rule 4). Branch stack-m/task-145.10.5-meeting-role-check.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 core/api.py exposes the role check with an explicit refusal error code; roles read from the record with declared_by fallback
- [x] #2 Tests cover each allowed role, the fallback, a non-role member refused, and an incident with no roles
- [x] #3 incident-management.md states who may change a booked meeting and who is commander at declare; ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan (2026-12-08, Stack M layer M4a, above M3b #1938 at 17bcf0f3; branch stack-m/task-145.10.5-meeting-role-check). Dark: nothing calls the check until M4b (TASK-145.10.6).

Grounding (at 17bcf0f3)
- Record: core/domain.py:297 Incident (frozen): declared_by: str (:332, the declarer's platform user id); incident_commander, operations_lead, communications_lead, policy_lead, postmortem_owner: str | None (:340-344). IncidentRole StrEnum, common/vocabulary.py:44-52, values equal the field names.
- Writers: declare sets declared_by and incident_commander to request.declarer (response/service/declare.py:216, :219); roles manage writes the five roles through IncidentStore.set_roles (core/store.py:344; IC and OL required, response/entrypoints/slack_roles.py:135); the legacy upgrade maps declared_by from the item's user_id (core/adapters/legacy_items.py:112) and copies the Drive report's ic_id/ol_id onto the record (core/legacy_upgrade.py:305 with_legacy_roles, row 18.L12's rerun).
- core/api.py (927 lines): checks every subdomain applies are find_incident_for_conversation (:852) and conversation_is_writable (:916), both OperationResult; check_security_confirmation (:878) logs where it decides. No role or permission check exists in features/incident. The nearest rule: postmortem/service/schedule.py:163-164 defaults required attendees to the IC, OL and PO holders, or the opener when none is set.
- Error codes: contracts/operations/codes.py:19 ErrorCode (SCREAMING_SNAKE, one-line reviewed addition, registry test); incident codes read as outcomes (CONVERSATION_NOT_WRITABLE :38, SECURITY_CONFIRMATION_REQUIRED :103). PERMISSION_DENIED (:94) is reserved for the caller's own permissions from the Authorizer (decisions/errors-and-http.md:28; contracts/http/problem.py:31 maps it to 403).
- ADRs: feature-packages.md rule 4 (:65: core/ holds the checks every subdomain applies, "may it still be changed"); authorization.md:40 (object-level checks stay in the feature's service layer; the platform RBAC model is IdP-group roles, not incident roles); incident-management.md:28 (five roles), :32 (the record holds the roles and the declarer), :60 (on-call is consumed at declare), :81 (attendees default to role holders or the opener); no ADR states who may change a meeting or who is commander at declare. Rulings: TASK-145.10 D5 (2026-11-20: first booking open to any channel member; later changes limited to IC, OL or PO, declared_by fallback); TASK-145.7.10 comment (2026-11-20: declare writes the commander as the declarer when on-call names none; the incident-role rule lands with TASK-145.10.5; until then the core role check falls back to declared_by).

Decisions
- D1 One generic pure check in core/api.py: check_incident_role(incident: Incident, user_id: str, roles: Collection[IncidentRole]) -> OperationResult[IncidentRole | None]. Allowed when user_id holds one of `roles` on the record (data: that role, the first in IncidentRole order); when none of `roles` is held by anyone, allowed when user_id is declared_by (data: None, the declarer fallback); otherwise PERMANENT_ERROR with ErrorCode.INCIDENT_ROLE_REQUIRED, logged once at info as incident_role_refused (incident_id, user_id, roles), where it is decided (errors-and-http.md). An empty `roles` raises ValueError. Generic over roles because the set is the caller's policy: M4b passes IC, OL, PO (from a typed [incident_postmortem] setting with that default, added in M4b with its consumer, policy-values rule); TASK-147.8's capture permission can reuse it if it picks "the incident roles only".
- D2 The fallback applies only when no allowed role has a holder (D5's "when no role is set", the same rule as schedule.py:163's required attendees). Once anyone holds IC, OL or PO, the declarer who holds none of them is refused. Today declare always sets IC and roles manage requires IC and OL, so the fallback reaches only legacy records whose report carried no ic_id/ol_id.
- D3 Record only, no I/O: read_incident_roles' Drive read (core/api.py:801, deleted by TASK-145.13) is not consulted. M4b's reschedule/cancel need a meeting reference, which a legacy record gets only through a booking after row 18.L12's upgrade, and that upgrade copies the Drive roles onto the record (with_legacy_roles).
- D4 New code INCIDENT_ROLE_REQUIRED, PERMANENT_ERROR, not PERMISSION_DENIED/UNAUTHORIZED: the caller's credentials and platform permissions are fine; the record refuses the change (errors-and-http.md:28 keeps 401/403 to the Authorizer). Gap: no ADR says how an object-level refusal maps over HTTP; today it would be a 400 (errors-and-http.md:26, PERMANENT_ERROR without a row). The first HTTP route that applies the check adds its reviewed status row (403 is the likely one); no route exists or is planned in Stack M. The private Slack wording and its EN/FR catalogue keys ship with M4b's handlers (their first consumer).
- D5 Compare platform user ids as stored: the record's roles and declared_by are platform user ids, the Slack payload gives the actor's. When TASK-83 moves the record to person references (people-and-accounts.md:31), the check compares those; no change of signature beyond the id's type.
- D6 Who is commander at declare (OQ1 below): recorded in incident-management.md with this layer, as the 2026-11-20 ruling asks.

Steps
1. contracts/operations/codes.py: add INCIDENT_ROLE_REQUIRED (alphabetical, one line). (AC #1)
2. core/api.py: check_incident_role (about 35 lines with docstring), its name in __all__, one sentence in the module docstring beside find_incident_for_conversation. (AC #1)
3. decisions/incident-management.md: a "Who may change what" paragraph after :32: the first postmortem booking is open to any member of the incident conversation; a change to a booked meeting (reschedule, cancel, follow-up) needs one of IC, OL, PO on the record, or the declarer when none of them is held; the check is core/api.py check_incident_role, refusing with INCIDENT_ROLE_REQUIRED, answered privately; the declare's commander rule as OQ1 decides; a Changes line (2026-12-xx, TASK-145.10.5). (AC #3)
4. Tests first (TDD), app/tests/unit/features/incident/core/test_incident_core_role_check.py (pure; incidents built with the existing record factory, no fakes needed; structlog capture for the refusal log):
   - each of IC, OL, PO held by the actor is allowed and names that role (parametrized);
   - the actor holds two allowed roles: allowed, the first in IncidentRole order;
   - the declarer with none of the allowed roles held by anyone: allowed, data None;
   - the declarer when another person holds IC: refused;
   - a channel member holding no role: refused, PERMANENT_ERROR, INCIDENT_ROLE_REQUIRED, one incident_role_refused log;
   - the communications lead when the allowed roles are IC, OL, PO: refused;
   - an incident with no role at all and an actor who is not the declarer: refused;
   - an empty roles collection raises ValueError.
   test_incident_core_api_surface.py: add the name to the expected __all__ list. The registry test covers the new code. (AC #2)
5. Gates: ruff and the two targeted files during TDD; then the make checks (check-import-contracts, check-package-shape, check-test-seams, check-task-references, check-fake-coverage); then, under the shared lock, full mypy (no new errors in touched files; main carries 30/9, M3b 28/8) and full pytest. (AC #3)
6. Bookkeeping: notes, ACs, Done in the closing commands before git add (nothing human is left open: dark, no deploy check); doc-17 M4a row in review, M3b's merge window opens once #M4a is submitted; doc-11 row 18b.4; comment on TASK-145.10.6: the meeting-change roles setting and the catalogue keys ride with it, and it calls check_incident_role before each change.

AC changes proposed (applied on approval, through the CLI)
- AC #3 becomes: "incident-management.md states who may change a booked meeting and who is commander at declare; ruff, mypy (no new errors in touched files), the make checks and pytest tests --ignore=tests/smoke pass" (gate wording, human 2026-12-08).
- Description: branch name stack-m/task-145.10.5-meeting-role-check (the skill's <stack>/<task-id>-<slug>).

AC traceability: AC #1 steps 1-2 (tests: every case in step 4); AC #2 step 4; AC #3 steps 3 and 5.

Size gate: 3 production files (codes.py +1, api.py about +40, incident-management.md about +8), about 50 production lines; 1 new and 1 changed test file; one subsystem; no refactor. Under every limit.

Domain-model evolution: no new entity or field; the check reads existing fields. Cardinality: one actor, 0..1 holder per role, one declarer always present (item_upgrade.py:253 refuses a record without it). Edge cases: one person holding several roles (first role reported); a role holder who left the channel is still allowed (the check reads the record, not membership; leaving the channel does not hand over a role, roles manage does); a legacy record before 18.L12 has no roles (declarer fallback, D3).

Blast radius and rollback: none in production (dark, no caller); one git revert removes the function, the code and the ADR paragraph. Merge: M4a stays above M3b; M3b merges alone in a quiet window once M4a is submitted (ruling 3); M4a merges only once M4b is submitted above it.

Assumptions to verify at implementation
- A1 The ErrorCode registry test only demands membership and naming (open tests/unit/contracts/operations/test_error_code_registry.py).
- A2 The record factory used by test_incident_core_incident_record.py builds an Incident with chosen roles (else build Incident directly).
- A3 The import contract lets core/api.py use structlog's logger as check_security_confirmation does (it already logs).

Open question OQ1 (TASK-145.10.5 comment #1, 2026-11-26): is the on-call person or an alert's acknowledger ever made commander at declare?
Evidence: declare makes the declarer commander (declare.py:219); on-call people are invited, never made commander (decisions/oncall.md "Consumers"; TASK-145.7.10 S3(b)); the alert flow records no acknowledging person (AlertAcknowledgements only counts, and TASK-37.6.2 deletes it), and Lane B's alert "call incident" button makes whoever presses it the declarer; Opsgenie support ends 2027-04-05 and its replacement is undecided (oncall.md, DRAFT-12); doc-15 leaves coordinated-incident leads to on-call or manual assignment (D33 open). Practice: incident.io sets the Reporter to the declarer automatically and fills the Lead by hand or by a workflow, e.g. "the person who acknowledges the escalation" (docs.incident.io/incidents/roles; it does not say what happens when no workflow runs); PagerDuty draws the IC from an IC on-call schedule (docs.pagerduty.com ops-guides, different-roles; it does not say how one is chosen at declaration); Google SRE hands command over explicitly and live ("You're now the incident commander, okay?", sre.google/sre-book/managing-incidents). None of the three says who may change the postmortem meeting or falls back to the declarer.
- (a) Recommended: the declarer stays commander; on-call people are invited only; command moves by roles manage. The ADR says so, and says that naming the commander from an on-call or acknowledgement source needs its own decision, taken with the on-call replacement (TASK-146 / DRAFT-12) or doc-15's D33. Real-life impact: the person who runs the declare (often the on-call SRE, or whoever pressed "call incident") leads and can change the meeting; when a product person declares and an SRE takes over, the SRE becomes IC by roles manage and the declarer can no longer reschedule. No code change.
- (b) The on-call person is made commander when the product's schedule names exactly one. Impact: a product declare makes someone commander who may not have joined yet, the declarer loses meeting changes once IC is set, and a failing on-call source silently changes who leads; needs a response change (declare.py) outside this layer and a schedule per product (TASK-165.1 is still interim).
- (c) The acknowledger is made commander (incident.io's workflow). Impact: impossible today, no acknowledging person is recorded; it would need the alert flow to capture the person (Lane B, TASK-37.x) first.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-09: implemented above M3b's 1b7a5575 (branch stack-m/task-145.10.5-meeting-role-check), tests first: test_incident_core_role_check.py (ImportError, and the api surface test failing on the missing name), then green. contracts/operations/codes.py INCIDENT_ROLE_REQUIRED; core/api.py check_incident_role (record only, roles in IncidentRole order, declarer fallback only when no allowed role is held, refusal logged once as incident_role_refused, empty roles raises ValueError) with its __all__ entry and a docstring sentence; incident-management.md Who may change what plus a Changes line (OQ1 (a): the declarer is commander for now; an on-call-named commander waits on TASK-146.3). Assumptions A1-A3 held. Gates (own venv, M3b adds incident.postmortem): ruff and format clean; the eleven make checks OK; mypy 28 errors in 8 files (M3b baseline, no touched file); pytest tests --ignore=tests/smoke 9609 passed. Comments added on TASK-145.10.6 (calls the check, roles setting and refusal keys ride with it) and TASK-146.3 (the on-call commander enhancement). doc-17 updated. Dark: no caller, nothing to check after deploy.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-26T19:33:00Z

---

2026-11-26 (TASK-145.7.10 OQ4, open product question, no ADR covers it): declare sets incident_commander to the declarer unconditionally (TASK-145.7.10 comment #4). Should the incident-role rule ever make the on-call person or the alert's acknowledger the commander (incident.io assigns the lead by workflow: on-call schedule, escalation acknowledger, or by hand; docs.incident.io/incidents/roles)? Decide when this task is planned; until then nobody but the declarer is commander at create.

---

created: 2026-12-09T00:31:00Z

---

2026-12-09 (human): plan approved as written. OQ1 answered (a): the person who declares the incident is the commander by default for now, pending further enhancements to how the on-call subfeature works with the incident feature. Reason: an incident on a product whose on-call lists predetermined people for incident commander could assign them, but only a minority of product teams have such lists today. Declaring a commander from an on-call source is a later decision with TASK-146.3 (declare invites the on-call people) and the product catalogue (TASK-165.1).

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
core/api.py check_incident_role and ErrorCode.INCIDENT_ROLE_REQUIRED: a change limited to incident roles is allowed to a holder of an allowed role, or to the declarer when none is held; incident-management.md records who may change a booked meeting and that the declarer is commander for now. Dark until M4b calls it.
<!-- SECTION:FINAL_SUMMARY:END -->
