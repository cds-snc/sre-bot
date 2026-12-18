---
id: TASK-165.2.7
title: >-
  Incident members: records, role-derived and added members, and their access to
  security incidents
status: Done
assignee: []
created_date: '2026-12-14T20:23:00Z'
updated_date: '2026-12-18T17:03:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-165.2.6
  - TASK-83.4
  - TASK-83.5
  - TASK-83.6
parent_task_id: TASK-165.2
ordinal: 606000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Last slice of TASK-165.2: an incident's members are people, from a role held (computed on read) or added by hand in Slack; members see their security incident on every read path; the read API names roles and members as person references. Ships dark behind [incident_response] members_enabled.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A member is a person, from a role held or added by hand; an unlinked account is never granted access.
- [x] #2 A member sees their security incident on every read path without incident.read_restricted; losing membership ends that on the next read.
- [x] #3 Membership changes no IdP or platform group.
- [x] #4 The read API returns the roles and members as person references.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-18 (human, plan v2, D1-D10 as recommended). Assessed against every ADR, doc-11, the planning documents (large-scale-incident-analysis.md whole, the handbook, runbook, briefing, access-vs-team analysis), the archived doc-11 and doc-15 rulings, prior tasks (completed and archived) and upcoming tasks of both lanes, and current practice (sources in the ADR edits). Slack-first: no Backstage dependency.

Decisions:
- D1 role membership is computed on read: a person is a role member when one of their linked Slack accounts holds a role or is declared_by on the incident in hand (roles stay Slack ids, incident-management.md:32; TASK-83.11:60 forbids a write-time copy; OpenFGA computed usersets). The members table holds only members added by hand: IncidentMember(incident_id, person_id, source, added_by, added_at), source a closed set {added} open to engagement (TASK-165.6). When the role fields move to person ids (planned next as its own task under TASK-83.11's rules), the Slack-account match is deleted.
- D2 every membership check reads fresh (the caller's person and links once per request, one GetItem per security incident); the 15-minute verdict covers IdP answers only (authorization.md:45-50). An inactive person is no member; a failed read is no.
- D3 a CallerPerson port: a Slack actor resolves through People.person_for(Account.slack(<people Slack tenant>, user_id)); any other issuer is None (TODO(TASK-83.8)), so HTTP membership fails closed until entry-point resolution.
- D4 [incident_response] member_change_roles, default incident_commander, the declarer when nobody holds one. /sre incident members in the incident's conversation opens a private modal: role holders read-only, added members as a multi_users_select editable only for those roles. Unlinked, inactive, bot, guest and Slack Connect picks are refused privately; the submitter must resolve to a person. A privileged incident.member.manage tier waits until a Slack caller can hold declared permissions (after TASK-83.8; TASK-165.3).
- D5 in a private incident conversation the bot invites a member added by hand and removes one taken off, as followers after the write; a Slack refusal is told privately and logged, and never undoes the change. Public conversations and role changes are not synced. incident-coordination.md:48 is clarified (IdP groups and platform user groups, not the conversation).
- D6 audit incident.member.add and incident.member.remove: target kind incident_member, id <incident id>/<person id>, Slack actor reference, outcomes applied, refused, failed; the incident feature's first AuditTrail dependency.
- D7 not TASK-34's first consumer (one conditional single-item write); reliability.md:107 and TASK-34 re-pointed to TASK-165.3's planning; incident-management.md:36 stale line fixed.
- D8 GET /incidents/{id} gains roles (five roles and declared_by: null when unheld, else {status: linked, person_id} | {status: unlinked} | {status: unavailable}) and members ([{person_id, roles, added}], by person id); no Slack id, email or name (AIP-122, OWASP API3:2023). The list endpoint is unchanged; member=me goes to TASK-165.3. New line in people-and-accounts.md.
- D9 release toggle [incident_response] members_enabled = false (configuration.md:197); exit criterion: on in production a week with no refusal fault, then TASK-165.2.8 deletes the key and the off path. While off: no grant, the command answers not on yet, API members is [].
- D10 one PR with a size exception (~690 production lines, ~12 files), all dark, no terraform, no Slack scope change.

Changes: features/incident/core (domain, member store and records adapter, IncidentViewer.is_member), response/service (members.py, read.py _Sight), response/entrypoints (http.py, slack_members.py, registration), core/adapters/slack.py (kick), settings, config/base.toml, providers, EN/FR strings; tests per the plan file; ADR edits (incident-coordination.md :42, :48 and Members; incident-management.md:36; reliability.md:107; people-and-accounts.md); task notes (TASK-165.2, 83.11, 83.8, 191, 34, 83.6/83.14, 165.3); TASK-165.2.6 closing edits.

Rollout: merge deploys a dark app change. Turning on is a one-line production.toml PR after Lane B's people rollout (H194, H198). Rollback: git revert; the table stays (deletion protection), empty while off.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-18 (TASK-165.2.6 plan, M1/M6): the members table is sre_bot_incident_members, PK = the incident id (the root's for a coordinated incident), SK = the person id, strings, no index, no TTL; the task role can already use it. Open for this task's plan, when TASK-83.16 merges:
(a) the five roles are stored on the incident as Slack user ids (features/incident/core/domain.py Incident role fields), while people-and-accounts.md says records naming a human store the person id: role-derived membership needs the roles as person ids or a resolution step;
(b) whether a membership check reads fresh on every use (incident-coordination.md: incident.read_restricted is privileged, membership re-checked on every use) or uses authorization.md's 15-minute verdict.

2026-12-18: TASK-83.16 removed from the dependencies (Backstage deferred, human 2026-12-18; Slack-first). Plan v2 approved; full assessment in /workspace/tmp/task-165.2.7/plan.md (untracked).

2026-12-18 implementation decisions approved (human, I1-I10 as recommended): I1 the people plugin registers People on the service registry and the people API gains slack_account(user_id) applying the [slack.tenant] rule, so features never read Slack settings; I2 [incident_core] members_table = sre_bot_incident_members; I3 MemberStore protocol and records adapter in features/incident/core, tests on the in-memory records store; I4 one refusal rule, not linked to a person (bots, guests, Slack Connect never link), no users.info per pick; I5 one conditional write per change, each audited, partial success reported; I6 a submission applies only the editor's own changes against the members shown at modal open (private metadata); I7 [incident_response] members_max_added, typed with bounds checked against Slack's limit; I8 one conversations.info read when a submission changes something, kick as a new Slack adapter method beside invite; I9 membership checked before incident.read_restricted, both fresh; I10 one refused record per submission for an editor outside member_change_roles.

- As built (2026-12-18): I1 reaches People through the existing build_people(services) builder, wrapped with build_audit_trail as public providers.people and providers.audit_trail in incident/response/providers.py (the sanctioned test seam); the Slack tenant comes from ConfiguredSystems, so the people capability gained no API. The member record types live in core/domain.py, the item layout in core/adapters/member_items.py and RecordMemberStore in core/store.py (the layout table has no members.py). The conversation port gained remove (conversations.kick); not_in_channel and cant_kick_self count as done, restricted_action, enterprise_is_restricted and leave_failed as CONVERSATION_NOT_WRITABLE.
- TASK-165.2.8 (delete members_enabled and its off path) is created when this PR merges, per D9; turning members on is a one-line production.toml PR after Lane B's people rollout (H194, H198).

- AC #1: test_incident_response_members_membership.py (a role holder through the person's linked Slack account, a hand-added person, an inactive person and an unlinked account are no member, a failed person read is no member) and test_incident_response_members_change.py (unlinked and inactive picks are refused and audited, nothing stored): pass.
- AC #2: test_incident_response_read_visible.py (a member's restricted incident is listed and got without incident.read_restricted; membership is asked on every call, so a removed member loses it on the next read) and test_incident_response_api_read_routes.py (a Slack-actor member sees the security incident only with members on; an HTTP caller is no member until TASK-83.8): pass. The Slack read paths go by the conversation they run in (incident-coordination.md, Members).
- AC #3: membership is the members table and the role fields only; the private conversation follows hand additions by invite and kick (test_incident_response_members_change.py, test_incident_core_conversation_operations.py); no directory, IdP or group call exists in the change.
- AC #4: test_incident_response_api_read_routes.py: GET /api/v1/incidents/{id} returns roles and members as {status, person_id} with no Slack id; the OpenAPI test covers the new schemas: pass.
- Gates (2026-12-18, clone): ruff check and format clean; targeted suites (incident, legacy_surface, server, contracts, capabilities people and audit, bin) 6347 passed; lint-imports 21 kept; settings-key ownership, package shape, test seams, task references, fake coverage, exactly-once and production deploy configuration OK; full mypy 28 errors in 8 files, the main baseline, none in changed files.
- Size: about 940 production lines across 15 files (D10 size exception, human 2026-12-18).

- Copilot review of #2054 (2026-12-18): removing a person now kicks every Slack account linked to them in the tenant, not just the picked one (the row is per person); if their links cannot be read, the picked account is kicked and the channel step reports failed. A pick whose person read fails is audited as failed (INCIDENT_MEMBER_WRITE_FAILED, target <incident>/slack:<user id>), on add and remove. members_max_added stays a per-submission bound with no shared counter (I5: one conditional write per change); concurrent editors can overshoot by at most one submission's picks each.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Incident members, dark behind [incident_response] members_enabled. A member is a person: role holders are computed on each read from the incident's role fields through the person's linked Slack accounts; others are added by hand with /sre incident members (roles in member_change_roles, incident commander by default, declarer fallback) and kept in the members table. A member sees their security incident without incident.read_restricted; an inactive or unlinked person never does. A private incident conversation follows hand additions by invite and kick, and a refused invite never undoes the change. Every change and refusal is audited (incident.member.add/remove). GET /api/v1/incidents/{id} returns roles and members as person references with a link status. ADRs: incident-coordination, incident-management, reliability, people-and-accounts.
<!-- SECTION:FINAL_SUMMARY:END -->
