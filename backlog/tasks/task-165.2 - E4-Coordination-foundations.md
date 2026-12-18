---
id: TASK-165.2
title: E4 Coordination foundations
status: To Do
assignee: []
created_date: '2026-11-03T18:58:00Z'
updated_date: '2026-12-18T16:27:00Z'
labels:
  - incident
milestone: m-7
dependencies:
  - TASK-131.2.1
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
- [ ] #3 Member persistence is available through typed contracts and fakes, with no cross-domain concrete infrastructure imports (engagement persistence moved to TASK-165.3, 2026-12-14).
- [ ] #4 Members are persons, derived from roles or added manually. Every incident read path, the AI reads included (summarize, draft, status-update drafting, wherever they are run from) and every listing, enforces the visibility policy: a security incident is seen by its members and by holders of incident.read_restricted, and listings page on an index query. Authorization does not expand IdP or platform groups.
- [ ] #5 Targeted tests cover success, authorization, the visibility of security incidents and error mapping; an incident the caller may not see answers the same 404 as one that does not exist (the outbox consumers and the embargo moved to TASK-165.3, 2026-12-14).
- [ ] #6 The incident HTTP API routes pass the TASK-163 edge test with no terraform change (under /api/v1/, authenticated unless public by decision); if this is the first authenticated /api/v1 route live in production, deploy-checks post edge runs with a Backstage token (bad token 401 with WWW-Authenticate: Bearer, valid token outside 401/403); POST bodies over 8 KB are blocked by the WAF Common Rule Set outside /hook/, so the API sizes requests under it or the epic records a scope-down decision
- [ ] #7 decisions/incident-coordination.md records D35–D38 (findings as optional records with an external reference and never a register, per-repository progress on action items, where action items live with the root incident id, incident-wide embargo with tracked disclosure dates) and adds no task or action-item record type beside the core/ one.
- [ ] #8 The approved task plan retains a human-reviewed six-scenario cardinality matrix (CVE, credentials, platform outage, vendor, privacy, VDP/pentest report), including many issues across many teams/repositories and products with no repository. The ADR records ownership, lifecycle and visibility invariants; exhaustive field lists stay in plans/code. Behavioral tests cover the foundation cases introduced here, with later cases assigned to their owning epics.
- [ ] #9 The incident API distinguishes explicitly extensible classification/display values from closed lifecycle and authorization values. Contract tests preserve existing records/responses, reject unsupported commands and transitions, and never grant access for unknown values. Unknown read classifications must remain visibly unknown, not become success states; surface tasks inherit that compatibility requirement.
- [ ] #10 If app/bin/baselines/package_shape.txt still holds the people capability's readme-consumers entry, it is deleted and the capability README names this consumer
- [ ] #11 POST /api/v1/incidents declares an incident through incident.response's declare service (moved from TASK-145.7.9 on 2026-11-18, superseding the route placement of TASK-145.7.7 R6): Idempotency-Key required, scoped per caller and mapped to the incident id, request fingerprint kept with the claim, 400 missing / 409 in progress / 422 reused with a different body as RFC 9457 problem details, a replay returns the stored incident; the rule is written into decisions/reliability.md in this change (IETF draft-ietf-httpapi-idempotency-key-header); declared permission incident.declare (TASK-131); the declarer is a person reference (TASK-83.4/83.8); one router tag, success and error-mapping tests
- [ ] #12 POST /api/v1/incidents refuses a severity outside [incident_core] offered_severities with a 422 problem detail, checked when the request arrives; a replay of a stored declare is not re-checked (decisions/incident-management.md, TASK-199); success, refusal and replay tests
- [ ] #13 Only holders of the roles [incident_response] security_flag_change_roles names (default the incident commander), or the declarer when none is held, turn the security flag from yes to no; turning it on stays open to everyone who passes the command check, and each change is logged with who made it.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
# TASK-165.2 plan (E4, coordination foundations), v2

2026-12-14. doc-11 row 18.L15, doc-15 rows 1 and 4. **Approved 2026-12-14, every question as recommended.** v1 is kept in plan-v1.md. Planned from origin/main 99cb38ef. No code, decision record or task file is changed yet: the edits below are made on the first slice's branch, so the plan ships with its code.

## Summary

- What E4 needs from the incident rebuild is on main. It is too big for one PR and splits into seven slices.
- Slices 1 and 2 can start now, then 3. Slices 4 and 5 wait for the queue and people, 6 and 7 for people.
- v2 checks the eight questions of v1 against every decision record, doc-11, doc-15, earlier tasks and upcoming tasks. Three are closed by existing rulings (OQ3, OQ5, OQ7). Five remain: one about order (OQ1), three real gaps (OQ2, OQ4, OQ8), and one conflict between a decision record and this task (OQ6).

### What changed from v1

| v1 said | v2 says | Why |
| --- | --- | --- |
| Holders of any of the five roles may turn the security flag off, in code | A setting, by default the incident commander | `incident-management.md` already rules that which roles may change something is configuration |
| A new "outside contact" type for vendors and reporters | No new type; members are people | `people-and-accounts.md` already covers people with an account, and doc-15 says rosters contain person identities |
| The Idempotency-Key contract ships now | It ships just before the POST route | It has no consumer before that. The rule that closes OQ5 applies to it too |
| A page may be short when incidents are hidden, with a token from the last row read | The service fills the page, and the token names the last row returned | A short page, or a token naming a hidden row, reveals that a hidden incident exists |
| Paging "on the index" | Described against the real store contract, which has no cursor | `RecordQuery` offers equals, less-than and a limit only |

## Does E4 need what doc-15 says it waits for?

| Named dependency | State on main | Needed by E4? |
| --- | --- | --- |
| A1/E1 target-shape contract (TASK-145.7.x: bindings, platform-neutral declare, deterministic incident id) | Done (TASK-145.7.1 to 145.7.13) | Yes, and available |
| Rest of TASK-145 (M4b.3 145.10.6.3, 145.11, 145.12.5, 145.13) | Open | No. None adds a contract E4 reads. 145.13 deletes legacy code E4 never calls. Overlap: `core/api.py`, `response/plugin.py` and the Changes list of `incident-management.md` |
| TASK-131 (authorization) | 131.1 and 131.2.1 done: permissions, roles, Google group check, 403 and 503 behaviour | Only those two parts. Its AC #3 needs people; E4 does not wait for it |
| TASK-116.1 / TASK-28.5 / TASK-37.6.1.2.1 (bearer actor, problem details, ETag and If-Match) | Done, proven by `/api/v1/webhooks` | Yes, and available |
| TASK-83.2 to 83.6, 83.16 (people) | All To Do | Only for members and the roster (slices 6 and 7), and for the declarer of an API declare (slice 5) |
| TASK-34 (queue, outbox), with the atomic multi-item write (also TASK-83.2) | To Do, no plan | Only for slice 5 (the later part of declare) and for E5's events |

**Proposed change to doc-15:** row 1's gate becomes "none", and row 4 splits by slice. The task's dependency on the whole of TASK-131 becomes TASK-131.2.1, and the people dependencies move to the slices that need them.

## Facts found in the code

1. **No incident HTTP route exists**, no permission is declared for incidents, and no visibility function exists. `check_incident_role` (`core/api.py:910`) covers changes to a booked meeting only. `check_security_confirmation` (`core/api.py:961`) covers sending content to a model only.
2. **A security incident's Slack channel is created public.** `ensure_conversation` takes `private: bool = False` (`response/service/conversation.py:53`) and `declare.py` never passes it. Anyone in the workspace can find and join it today. See OQ8.
3. **`declared_by` and the five role fields are bare Slack user ids** (`core/domain.py`, `Incident`), with no system or tenant. A Backstage caller is `(issuer, subject)` and cannot go in them.
4. **Only open incidents can be listed by index.** The table has `open` (`open_bucket`, `opened_at`, every attribute projected) and `by_channel`. `list_open` returns every row, unpaged. `read_all` is for batch jobs only.
5. **A level of `authenticated` admits any signed-in Backstage user** (`server/security/authorizer.py`, `require`). It does not check for an active person yet, whatever the ADR says.
6. **`offered_severities` is applied only in the Slack forms.** `declare` does not check it, so the API has to (AC #12).
7. **`IdempotencyStore` has no request fingerprint** (`contracts/coordination/idempotency.py`). Declare already derives the incident id from its key, so a replay finds the same record.
8. A route counts as authenticated in the edge test when it depends on an `ActorReference` (`tests/unit/server/edge_route_probe.py`), so AC #6's "by get_current_user" is out of date. The wording is corrected in slice 1.

## Scenario and cardinality matrix (AC #8)

"Coordinating incident" is the one declared for the event. An engagement is one product or party asked to take part.

| Scenario | Issues per incident | Products engaged | Repositories per product | People who are not in the IdP | Visibility | Lifetime |
| --- | --- | --- | --- | --- | --- | --- |
| CVE | 1, or several in a chain | many, often all | 0, 1 or many | none usually | often restricted at first, then open | days to weeks |
| Credential compromise | 1 or many credentials | several | 0 or 1 | possible: the credential's external owner | always restricted | hours to days |
| Shared-platform outage | 1 cause, several failed parts | many | usually 0 | vendor support | open | hours |
| Vendor incident | 1 notice, several products or versions | the users of the vendor | 0 or 1 | **yes: the vendor's contact** | sometimes restricted | days |
| Privacy breach | 1 exposure, several datasets | holders of the data | 0 | possible: the institution's privacy office | always restricted | days to weeks |
| VDP or pentest report | **many findings** | several | many | **yes: the reporter** | restricted until disclosure | weeks to months |

Edge cases and what each decides:

- **One finding touches three products, and one fix touches two findings.** The finding keeps no list of products. Which products it touches is read from its action items (D35, D36).
- **A product with no repository** (vendor, privacy, outage). An engagement names a product, never a repository.
- **The vendor contact or the VDP reporter takes part but can never be a person.** They are named by the finding or engagement they relate to and get no access (OQ6).
- **A lead leaves during a restricted incident.** Access is checked on each read against current membership, never copied to children or to a token.
- **A restricted incident is linked to an open one.** The link never shows the restricted side's title to someone who may not see it.
- **Two products recover at different times.** Closing one engagement never closes the incident.
- **The security flag cannot be read.** The incident is treated as a security incident.

Contrasting pair to walk through at review: the platform outage (open, fast, no repository) and the VDP report (restricted, long, many findings, an outsider involved).

## What the decision record says (`decisions/incident-coordination.md`)

Rules and reasons only; field lists stay in code.

1. **One incident per event.** A coordinating incident is an ordinary incident. Products take part through engagements, which it owns.
2. **D35.** Findings are optional records inside a coordinating incident, each with a reference to its source. They are never a vulnerability register, and nothing is imported from scanners.
3. **D36.** Fix progress per repository lives on action items.
4. **D37.** An action item lives on the incident doing the work and carries the root incident's id. No second task record exists beside the `core/` one (AC #7).
5. **D38.** Embargo covers the whole incident. Disclosure dates are tracked and reminded, and never publish anything.
6. **Visibility.** One function in `core/` decides who may see an incident, and every read path calls it. An incident is *open* or *restricted*. A security incident (flag true or unreadable) is seen by its members and by holders of `incident.read_restricted`. An embargoed one (E5) is seen by its members only: the permission does not bypass an embargo. Refusal and absence look the same from outside.
7. **Being a member never changes IdP or platform groups** (AC #4).
8. **Classification and display values may grow; lifecycle, command and authorization values may not.** An unknown stored classification is shown as unknown. An unknown command or status is refused (AC #9).
9. **Members are people** (OQ6). Membership is what grants access. Someone outside the organisation is named by the source reference of a finding or an engagement, never as a member.
10. **Who may lower the protection of an incident** is configuration, by default the incident commander (OQ4). The coordinator is the incident commander of the coordinating incident; E5 adds the deputy.

The edits to the other records are listed under "Decision record changes".

The doc-15 gate says "one docs PR". Under the standing rule that decision records ship with the code that implements them, the record rides in slice 1.

## Slices

| # | Slice | What changes in production | Waits on | Size (production lines, files) |
| --- | --- | --- | --- | --- |
| 1 | TASK-165.2.1: decision record, visibility policy, `GET /api/v1/incidents` and `GET /api/v1/incidents/{id}` | Two routes that answer 403 to everyone | nothing | ~380, 9 |
| 2 | TASK-165.2.2: Slack and AI reads go through the policy; turning the security flag off is limited to the configured roles | One new refusal in Slack | 1 | ~180, 9 |
| 3 | TASK-165.2.3: production roles that open the read API | The API answers for the groups named | 1; OQ8's task; the human's group choice; TASK-163 AC #4 | ~15, 1 |
| 4 | TASK-165.2.4: Idempotency-Key in `contracts/http`, the request fingerprint, the `reliability.md` rule | Nothing | next to slice 5, its only consumer | ~150, 5 |
| 5 | TASK-165.2.5: `POST /api/v1/incidents` | Declaring from Backstage | 1, 4, TASK-34, TASK-83.16 | ~350, 8 |
| 6 | TASK-165.2.6: the members table | A new empty table (terraform only) | 1 | ~30, 2 |
| 7 | TASK-165.2.7: member records, the roster, members see restricted incidents | Members gain read access | 6, TASK-83.4, 83.5, 83.6, 83.16 | ~380, 10 |

Order: 1, 2, 3, then 4 and 5 together when the queue and people are ready, and 6 and 7 when people are. TASK-165.2 stays as the coordinator and closes when all seven are done. Each slice is one `git revert`. Slice 6's revert would delete its table, so it is only reverted while the table is empty.

Slices 5 and 7 are outlines. Each gets its full plan when its blockers are merged.

### Slice 1 in detail (TASK-165.2.1)

Steps, tests first:

1. **`features/incident/core/visibility.py`** (new, pure, no I/O).
   - `IncidentViewer`: what the caller may do, already decided: `may_read`, `may_read_restricted`.
   - `is_restricted(incident)`: true when the security flag is true.
   - `can_view(incident, viewer) -> bool`. Anything not explicitly allowed is refused.
   - Exported from `core/api.py`.
2. **`features/incident/core/store.py` and `core/adapters/in_memory.py`**: `list_open_before(position, limit)` on the existing `open` index, newest first. The store contract has no cursor, so a position is the opening time and id of a row: one query reads the rows with that same opening time and a later id, a second reads the older ones (`LT`, descending, limit). Two incidents opened at the same instant are then neither skipped nor repeated. The store contract does not change. `list_open` stays for the stale nudge. An unreadable record is skipped and logged, and never fails the page.
3. **`features/incident/response/service/read.py`** (new): `get_visible(incident_id, viewer)` and `list_visible(page, viewer)`.
   - `get_visible` answers the same `NOT_FOUND` for an unknown incident, for a restricted one the caller may not see, and for a record that cannot be read when the caller lacks the restricted permission.
   - `list_visible` reads on until the page is full or no open incident is left. The token is opaque and versioned, like the webhooks one, and names the last row returned, never a hidden one. No total is returned.
4. **`features/incident/response/entrypoints/http.py`** (new): the router `/api/v1/incidents`, one tag, the actor dependency, response models, `ETag` on the single read. Same shape as `capabilities/webhooks/entrypoints/http_admin.py`.
   - Severity and status are returned as stable codes, not labels. The schema says clients must show an unknown code as unknown.
   - Resource links (report, call, conversation) are returned as typed references.
5. **`features/incident/response/plugin.py`**: `register_permissions` (`incident.read`, `incident.read_restricted`) and `register_routes`.
6. **`features/incident/response/settings.py` and `app/config/base.toml`**: default and maximum page size.
7. **`decisions/`**: the record above and its riders. AC #6's wording is corrected.

Permissions: both at level `role`, action `read`. `incident.read_restricted` is also `privileged`, so membership is re-checked with the IdP on every use and an outage refuses it. The restricted check runs only when a restricted incident is actually on the page or asked for, so ordinary reads make no extra IdP call. A failed restricted check hides the incident, and never fails the whole list.

| Test file (`app/tests/`) | Covers | AC |
| --- | --- | --- |
| `unit/features/incident/test_incident_visibility_decide.py` | every combination of viewer and flag; default refusal | 4, 8 |
| `unit/features/incident/test_incident_store_open_page_list.py` | order, page bounds, equal opening times across a page boundary, unreadable record skipped; the fake and the real adapter give the same answers | 2 |
| `unit/features/incident/test_incident_read_visible.py` | restricted and missing give the identical result; a page with hidden rows is still full, and its token names no hidden row; restricted check unavailable hides the incident | 4, 5 |
| `integration/features/incident/test_incident_api_read.py` | 200, 401, 403, 404, 400 bad token; the 404 bodies of a hidden and a missing incident are equal apart from the request id | 2, 5 |
| `integration/features/incident/test_incident_api_unknown_values.py` | records stored before this change read unchanged; unknown codes are never shown as a known state | 9 |
| existing edge, fuzz and permission inventory tests | the new routes are picked up with no terraform change | 6 |

The fuzz test gives its user `webhooks.admin` only. The slice grants it `incident.read` too, so the handlers are exercised and not just the 403.

### Slice 2 in outline (TASK-165.2.2)

- The rule for chat: a command run in the incident's own conversation may read that incident, because the answer goes where its content already is. Reads that reach an incident any other way use the policy of slice 1.
- Call sites: the thirteen modules that call `find_incident_for_conversation` (`response/service/` summary, status, roles, fields, capture, archive, conversation; `slack_show.py`; `comms/service/` draft and history; `postmortem/service/` meeting and schedule; `scribe/service.py`). The stale nudge posts in the incident's own channel and needs no change. The list sheet is checked against the rule, and the finding is reported at planning.
- A test fails when a new read path does not go through the policy.
- Turning the security flag from yes to no uses `check_incident_role` with the configured roles (OQ4), and is logged with who did it. This one needs a user announcement.

### Slice 4 in outline (TASK-165.2.4)

- `contracts/http/idempotency.py`: one parser for the header: 400 when missing or malformed.
- The scoped key is a hash of caller, route and key, so one caller's key never matches another's.
- A fingerprint of the validated body is stored with the claim. Same key with a different body: 422. Same key still running: 409. Both get their rows in `errors-and-http.md`.
- The rule goes into `reliability.md`, with how long a key is kept: draft -09 asks the server to publish that. The draft is not an RFC yet, so the record names the revision it follows.

## Questions, checked at program scope

| | Decision record today | Settled before? | Upcoming task | Result |
| --- | --- | --- | --- | --- |
| OQ1 order of work | none; a map matter | Partly: 2026-12-10 pulled only the *planning* forward | - | **Your call** |
| OQ2 who sees security incidents | **Gap**, assigned here by `incident-management.md` | No | TASK-165.3 covers embargo only | **Ruling needed** |
| OQ3 404 or 403 | **Gap**: `errors-and-http.md` has no rule for a hidden resource | Yes, 404 in TASK-165.3 AC #5 | TASK-165.3, TASK-37.6.3 | Closed, one rule added |
| OQ4 who turns the flag off | **Gap**, assigned here | The method is settled (configured roles) | TASK-165.3 lifts embargo | **Ruling needed** |
| OQ5 engagement and embargo records | No gap | Yes: a store arrives with its first consumer | TASK-165.3 | Closed, scope moves |
| OQ6 outsiders | **Conflict** on the roster; otherwise covered | Partly (doc-15 D33) | DRAFT-15 | Fix the record |
| OQ7 what the list returns | No gap (`cloud-portability.md` contract 4) | Yes, TASK-145.12.2 | TASK-165.7 for closed ones | Closed |
| OQ8 public Slack channel | **Gap**: no rule anywhere | No: the work was dropped | TASK-165.3 covers embargo only | **Ruling needed** |

### OQ1. Start slices 1 and 2 before the rest of doc-11?

- **Already decided.** On 2026-12-10 you ordered security first, then large-scale incidents, then the rest of doc-11, but pulled forward only the planning of this task. doc-15 still says doc-11 finishes first. Of the two waits doc-11 set for this task, the permission contract is done. The other, the Directory membership's production role (TASK-131.2.2), matters for slice 3 only.
- **Options.** (a) Slices 1 and 2 go after the security rows and before M4b.3 (TASK-145.10.6.3). (b) Finish doc-11 first.
- **Impact.** (b) postpones the visibility rule that OQ4 and OQ8 depend on. (a) delays M4b.3 by about two sessions and changes no production data.
- **Recommended: (a).** doc-15 rows 1 and 4 are updated to match.

### OQ2. Who sees a security incident through the API?

- **Gap.** `incident-management.md` leaves "who may see or change a security incident" to this task. `authorization.md` gives the means (a declared permission, then a check on the object in the feature) but not the answer.
- **Practice.** NIST SP 800-61r3 (RS.AN-06, R1): safeguard the confidentiality of incident response records and "ensure that only authorized personnel have access". OWASP: deny by default and check each object on each request. incident.io gives access by invitation, team or a permission; Rootly by a role permission or an invitation; Grafana to the creator and people added. No Government of Canada text on this point could be confirmed: the Directive on Security Management refused the fetch.
- **Limit of the flag.** It marks a security incident, not a confidential one, and a vendor incident can be the first without the second. Products keep the two apart. Embargo in E5 is our confidential state, and is stricter.
- **Options.** (a) Security incidents are seen by a named group, and by their members once slice 7 exists; embargoed ones by members only. (b) Everyone who may read incidents sees them until E5.
- **Impact.** Under (b) a leaked credential shows in every reader's list for months. Under (a), until slice 7, a responder outside the group uses Slack for a security incident and gets "not found" in Backstage.
- **Recommended: (a).** E5 then adds a stricter state and reverts nothing.

### OQ3. 404 or 403? Closed: 404

- TASK-165.3 AC #5 and the large-scale incident analysis already say 404. RFC 9110 §15.5.4 allows it to hide a resource, and GitHub does it for private repositories. Google's AIP-211 prefers a 403 that does not confirm existence; that is the contrary view.
- **Fix.** One rule in `errors-and-http.md`: an object the caller may not see answers the same 404 as one that does not exist, and a caller without the permission for the route gets 403.
- TASK-37.6.3 AC #1 (webhooks) says "404 or 403". It is Lane B's, so the rule is handed over, not edited from here.

### OQ4. Who may turn the security flag from yes to no?

- **Gap.** TASK-145.8.3 shipped "anyone who passes the command check" and left the restriction, and what a coordinator is, to this task.
- **The method is settled.** `incident-management.md` rules for booked meetings that the allowed roles are configuration with a default, checked by `check_incident_role`, and that the declarer may act when nobody holds one of them.
- **Practice.** Slack lets more people make a channel private than public, where only owners and admins can. TLP 2.0 needs the source's permission to share more widely. incident.io names no role for this switch.
- **Options.** (a) `[incident_response] security_flag_change_roles`, default the incident commander. (b) The same setting, defaulting to the five roles. (c) Leave it open to all.
- **Impact.** Once the flag hides an incident, (c) lets one click by anyone in the channel show it to every API reader. (a) can make a team wait for its commander, who can be reassigned in one command.
- **Recommended: (a).** Turning the flag on stays open to everyone. The same person lifts an embargo in E5, so there is one rule to learn.

### OQ5. Engagement records and embargo state. Closed: they move to TASK-165.3

- A bindings reader waits for its first consumer (`incident-management.md`), and TASK-34 says not to build ahead of one. An engagement points to a product id that TASK-165.1 has not defined yet. TASK-165.3 already sets and lifts the embargo.

### OQ6. People outside the organisation

- **Covered.** `people-and-accounts.md` says records store a person id, and lets an account stay unlinked. That handles Slack guests and Slack Connect users. doc-15 (D33) says rosters contain person identities.
- **Conflict.** `incident-management.md` lists the participant roster as "reference only, not scheduled" (DRAFT-15), while AC #4 here requires one. They are two things: *members*, who get access, and *everyone who was involved*, for the postmortem.
- **Practice.** incident.io counts only users as participants, and guests cannot hold a role. Nothing found requires a record type for outsiders.
- **Options.** (a) Members are people, decided here. The "everyone involved" list stays in DRAFT-15. An outsider with no account is named by the finding or engagement they relate to. (b) v1's outside-contact type.
- **Impact.** (a) stores no personal data about outsiders, but there is no list of them. The VDP walk-through at checkpoint G1 tests whether one is missed.
- **Recommended: (a).**

### OQ7. What the list returns. Closed: open incidents, newest first

- TASK-145.12.2 settled it, with paging on an index query. Closed incidents are read by id; listing them belongs to reporting (TASK-165.7). The old Slack list had no use in 30 days.

### OQ8. A security incident's Slack channel is public

- **Gap, and dropped work.** TASK-145.6 expected security incidents to be private and left it to TASK-145.7. TASK-145.7.5 built the `private` option, and TASK-145.7.9 never used it. No ruling says why. The announcement also names the incident and its channel to everyone. The handbook and the runbook say nothing about it.
- **Practice.** The NIST rule in OQ2 applies to the channel as well. Grafana makes a private incident's channel private by default.
- **Slack's limits.** A channel can be created private. Changing an existing one by API needs an Enterprise plan; otherwise a person does it by hand. A bot cannot join a private channel by itself. So the setting covers incidents declared as security incidents, and a flag turned on later can only post a reminder.
- **Options.** (a) A separate task: `[incident_response] security_incident_conversation`, `public` or `private`, default `public`. When private, the announcement says only that a security incident is open and who to contact. Production switches by a one-line PR after the security team answers. (b) Leave it to embargo in E5. (c) Make every security incident private now.
- **Impact.** (c) changes how responders find an incident without asking them. (b) leaves channels public until E5 and, for security incidents that are not embargoed, for good.
- **Recommended: (a)**, merged before slice 3 opens the API. Ask the security officer together with the open question on AI (H16).

## Decision record changes

All in slice 1 unless noted.

| Record | Change |
| --- | --- |
| `incident-coordination.md` (new) | The ten rules above |
| `incident-management.md` | "Who may see or change a security incident is revisited" is replaced by a link to the new record; the roles that turn the flag off (slice 2); membership leaves the "reference only" list; the conversation privacy setting (OQ8's task) |
| `authorization.md` | Incident permissions as an example of permission first, then object check; a hidden object is not a permission refusal |
| `errors-and-http.md` | The 404 rule (OQ3); the 400, 409 and 422 rows for Idempotency-Key (slice 4) |
| `people-and-accounts.md` | One line: access is granted to a person, never to an unlinked account |
| `feature-packages.md` | `coordination/` as the next subdomain, created by E5 |
| `reliability.md` | The Idempotency-Key rule (slice 4) |

## Task scope changes

| Task | Change |
| --- | --- |
| TASK-165.2 | AC #3: member records only. AC #4: the three visibility states, and every listing pages on an index and applies the policy. AC #5: the outbox and embargo parts move out. AC #6: "authenticated", not "by get_current_user". New AC: the flag can be turned off only by the configured roles. Dependency on TASK-131 narrows to TASK-131.2.1; people and TASK-34 move to the slices that need them |
| TASK-165.3 | Gains the engagement record and the embargo state (domain-model gate first). AC #5 adds: the read permission does not bypass an embargo; the commander or deputy lifts it; an embargoed incident always gets a private channel |
| New task (OQ8) | Conversation privacy for security incidents. The id is checked on both lanes just before the commit |
| DRAFT-15 | Keeps the "everyone involved" list and feedback; membership for access is removed |
| TASK-37.6.3 | Handed to Lane B: align "404 or 403" with the rule |
| doc-15 | Row 1 has no gate, row 4 splits by slice, and E5 gains the engagement record |
| `declare.py` | `TODO(TASK-165.2)` becomes `TODO(TASK-165.2.5)` |

Handbook, for your team: it cites NIST SP 800-61 revision 2, which revision 3 replaced in April 2025.

## Assumptions to verify while implementing

| Assumption | How it is checked |
| --- | --- |
| A Slack slash command cannot be run in a channel the caller cannot see | Slack documentation, before slice 2 |
| Backstage tokens reach the app and the key set is readable from ECS | TASK-163 AC #4 and the valid-token edge check, before slice 3 |
| The production Google groups for the two roles exist | the human names them for slice 3 |

## Risk and rollback

- Slice 1 lights two routes that refuse everyone. The worst case is a wrong refusal. One revert.
- Slice 3 is where information becomes visible. Before it merges, the human checks the two groups' members. One revert closes the API again at the next deploy.
- No stored record changes before slice 7.

## Sources

- Access to incident records: [NIST SP 800-61r3](https://csrc.nist.gov/pubs/sp/800/61/r3/final), RS.AN-06 R1 (read in the document); [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html); [TLP 2.0](https://www.first.org/tlp/).
- Private incidents: [incident.io](https://docs.incident.io/incidents/private-incidents), [Rootly](https://docs.rootly.com/incidents/private-incidents/private-incidents), [FireHydrant](https://docs.firehydrant.com/docs/private-incident-access), [Grafana](https://grafana.com/docs/grafana-cloud/observe-and-act/respond-to-incidents/manage-incidents/customize-incident-response/private-incidents/).
- Participants: incident.io [participants](https://docs.incident.io/incidents/participants-vs-observers) and [guests](https://docs.incident.io/incidents/slack-guest-users).
- Hiding a resource: [RFC 9110 §15.5.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.4), [GitHub REST](https://docs.github.com/en/rest/using-the-rest-api/troubleshooting-the-rest-api); contrary: [AIP-211](https://google.aip.dev/211).
- Slack: [conversations.create](https://docs.slack.dev/reference/methods/conversations.create), [convertToPrivate](https://docs.slack.dev/reference/methods/admin.conversations.convertToPrivate), [who can convert a channel](https://slack.com/intl/en-gb/help/articles/213185467-Convert-a-channel-to-private-or-public).
- Paging: [AIP-158](https://google.aip.dev/158).
- Idempotency-Key: [draft -09](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-idempotency-key-header-09) (November 2026, expires 2027-05-25): 400 missing, 422 reused with another payload, 409 still running, all as SHOULD; the fingerprint is optional.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-18 (human, TASK-145.7.9 OQ3): the HTTP declare route moved here from TASK-145.7.9, since this task owns the incident HTTP API base, caller identity and the edge test; needs TASK-131 (declared permissions). The declare service it calls is platform-neutral (TASK-145.7.9).

2026-12-01 (human, TASK-145.9.4 assessment): AC #4 names the AI reads. Summarize, draft and status-update drafting read the primary conversation wherever they are run from; not reachable from another conversation while an incident has one.

2026-12-01 (human, TASK-145.9.4.3): the API maps the AI refusals as two kinds: SECURITY_CONFIRMATION_REQUIRED and SECURITY_FLAG_UNREADABLE ask for the confirmation field, SECURITY_INCIDENT_AI_OFF is final (never retried with the field). The HTTP status is decided here; the result status is PERMANENT_ERROR.

2026-12-11 (TASK-215, SEC.2d plan v2, human): the WAF's 8 KB body rule no longer blocks on /api/v1/ (it only labels there; the app's 512 KiB cap is the body limit, security.md Edge limits). This task's API bodies need no scope-down decision; the per-address edge limit on /api/v1/ is waf_api_rate_limit_per_address (default 6,000 per 5 min), to be reset from measured Backstage volume.

2026-12-14 (human, plan v2, every question as recommended): split into TASK-165.2.1 to TASK-165.2.7; this task coordinates them and closes when all are done. The waits on people and on TASK-34 sit on the slices that need them. Order: .1, .2, then .3 after TASK-218; .4 rides next to .5, its only consumer; .6 and .7 wait for people. Decisions are in decisions/incident-coordination.md. The incident read API sends no ETag: nothing writes an incident over HTTP yet and the record has no change counter, so a tag would promise a condition no write can check; the first HTTP write decides it.

2026-12-18 (TASK-165.2.6, Copilot on #2052): the Slices section's "Slice 6's revert would delete its table, so it is only reverted while the table is empty" does not hold: the table has deletion protection, so a revert's apply fails. Slice 6 rolls back by reverting its IAM change alone; removing the table is two PRs (protection off, then delete).

2026-12-18 (TASK-165.2.7, plan v2, human): TASK-83.16 removed from TASK-165.2.7's dependencies (Backstage deferred; Slack-first). Slice 7 as built: role membership computed on each read from the incident's role holders through the person's linked Slack accounts; the members table holds only members added by hand; /sre incident members in the incident's conversation; the read API names roles and members by person id; dark behind [incident_response] members_enabled. HTTP callers are no members until TASK-83.8 resolves them to people.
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
