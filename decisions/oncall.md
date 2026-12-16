---
status: Accepted
date: 2026-10-09
applies: target
scope: Who is on call or on point-of-contact duty, where schedules come from, how overrides and declared time off apply, and how the incident feature and the Slack usergroup sync consume them.
---

# On-Call

## Context

`packages/oncall_sync` reads Opsgenie schedules and self-managed rotations and writes the current people into Slack usergroups every five minutes (`rotations.json`, user token per [service-accounts.md](service-accounts.md)). It imports `packages.user_rotations` in three places (`providers.py`, `__init__.py`, `ports.py`), a live breach of "features never import each other". `packages/user_rotations` holds the self-managed rotation logic, one JSON file per rotation, with Slack handlers under `platforms/`. The incident declare flow invites on-call people from a product's Opsgenie schedule reference held in the product catalog. Opsgenie is used by a small subset of teams, its vendor ends the service on 2027-04-05, and no replacement has been chosen. TASK-123 planned `user_rotations` as a `rotations` capability on its own, which would have left "who is on call" split between a capability and a feature.

## Decision

**On-call is a capability**, `app/capabilities/oncall/`. "Who is on call for this schedule right now" has a vocabulary free of any feature, two consumers (incident at declare, the usergroup sync) and vendors behind it, which is [plugin-architecture.md](plugin-architecture.md)'s test. Its public surface is `api.py`: an `OnCallLookup` interface (who is on call now for a schedule reference; the schedule's members), the domain types `Schedule`, `Rotation`, `Shift`, `OnCallPerson` (a person reference, [people-and-accounts.md](people-and-accounts.md)) and `ScheduleReference` (system and id), and the provider function.

**Schedule sources are adapters selected by the reference's system, never by a setting.** Two ship: `opsgenie` (over the client of TASK-25.6, the only importer of `integrations.opsgenie`, marked with its end date: Atlassian ends Opsgenie support on 2027-04-05, [Opsgenie licensing](https://www.atlassian.com/licensing/opsgenie)) and `rotations` (the self-managed weekly rotations from `user_rotations`, which is deleted as a package). The capability works in full with the self-managed source alone. Growing that source into schedules with shifts and an escalation chain is the fallback for Opsgenie's end and is an optional enhancement (DRAFT-12), not built before the organisation decides on a replacement. Overrides and declared time off on the self-managed source are built now (TASK-221), since they serve any replacement.

**A schedule has a purpose: `on_call` or `point_of_contact`.** An `on_call` schedule is who responds to a product's incidents. A `point_of_contact` rotation names the specialists who answer questions in one area of expertise during working hours; it is never paged and never stands in for a product's on-call. The CanadaLogin website ATC (`cl-atc-website`) is `point_of_contact`: the subset of the CanadaLogin team specialised in the static website, reached through its usergroup for website questions, while a CanadaLogin product incident still goes to the product's on-call schedule (Opsgenie today). Purpose is a closed set: incident declare invites only `on_call` schedules as on-call, and a missing or unknown purpose is never treated as `on_call`. A `point_of_contact` rotation reaches an incident only as a contact the product catalogue lists for the incident's product (TASK-165.1), as the Notify management group is invited today: its current people are invited into the incident's conversation within the rotation's coverage hours, and outside them the announcement names the rotation and when its coverage resumes. It is never paged, never made commander and never counted as on-call. Paging and inviting experts into the conversation are separate mechanisms in current incident platforms; Rootly, for one, invites a service's Slack groups "so subject matter experts join" while "owning a service does not page the team" ([Rootly service ownership](https://rootly.com/incident-response/service-ownership.md)). The usergroup sync projects both. Coverage hours (weekdays in each member's IANA time zone) are a separate axis from purpose. Opsgenie schedules are `on_call`.

**A self-managed rotation names its zone.** Each rotation file names an IANA `time_zone` and its `rotation_start` as local time in that zone, both required and checked at boot, as RFC 5545 pairs a local start with a TZID ([RFC 5545 §3.3.5](https://www.rfc-editor.org/rfc/rfc5545)) and as Opsgenie and GoAlert require a schedule's zone. Every shift starts at that local time across daylight saving; a local start missing on a given day takes the offset before the gap and a repeated one its first occurrence. An instant is placed by its absolute time.

**Overrides replace, never shift.** An override puts another person on one rotation for a period; nobody's later turn moves and a past period never changes, as GoAlert's replace override does ([GoAlert overrides](https://goalert.me/docs)). A roster change applies from a date. Overrides and declared time off are managed content ([organisation-content.md](organisation-content.md)).

**Availability is declared, and unknown is never free.** Whether an assignee can cover is decided from declared time off and federal holidays (the Canada Holidays API, through an on-call-owned port), counting working days against the rotation's `max_away_days`. A conflict found ahead of the period proposes the next eligible member, and a person's confirmation writes the override; nothing is reassigned unasked. A failed lookup flags the period without reassigning anyone; a period with nobody eligible is announced as uncovered with the rotation's fallback contact. Calendar free/busy is not an availability source until people carry their accounts (TASK-83.10): it cannot tell time off from meetings, and reading out-of-office events needs scopes [service-accounts.md](service-accounts.md) does not grant.

**Consumers.** `features/oncall_sync/` stays a feature: projecting who is on call into Slack usergroups is organisation configuration over a workplace system. It consumes `capabilities.oncall.api` and owns no schedule adapter. The incident `response` subdomain asks the capability who is on call for the product's `ScheduleReference` at declare and invites them; a missing or failing source invites nobody and says so, never failing the declare.

**Paging is not on-call.** Notifying the person on call is the notifications capability's concern; this capability answers who, not how to reach them.

## Consequences

- Replacing Opsgenie touches one adapter and no feature; the incident umbrella carries no Opsgenie vocabulary.
- `user_rotations`' Slack commands become the capability's own entry points, the one case where a capability has `entrypoints/`.
- Cost: the self-managed source is thin today; teams that leave Opsgenie before DRAFT-12 lands get weekly rotations with overrides and declared time off (TASK-221) but without escalation.
- A person can be on a point-of-contact rotation without being paged or invited to incidents.

## Checks

- import-linter: `integrations.opsgenie` is imported only by `capabilities/oncall/adapters/opsgenie.py`, besides the host's settings reads in `server/`; `features/oncall_sync` and `features/incident` import the capability only through `capabilities.oncall.api`.
- grep: no module outside `capabilities/oncall/` names Opsgenie or a rotation file format, except the incident's interim placement schedule lookup (`features/incident/core/adapters/legacy_schedule.py`, the `OPSGENIE` constant only), tolerated until TASK-165.1.
- Test: the lookup selects the adapter from `ScheduleReference.system`; the in-memory fake covers both sources.
- Boot test: with no Opsgenie settings the capability registers and the self-managed source answers.
- Test: a rotation hands over at its start's local time on both sides of a daylight saving change, and who is on call always matches the shift window containing the instant; a rotation file without its zone or start, or with an offset start, fails the load.
- Test: incident declare invites nobody from a `point_of_contact` or unknown-purpose schedule; an override leaves every other period's assignee unchanged; a failed availability lookup changes no assignment.

## Migration

Tickets: TASK-146 (the capability, `oncall_sync` over it, incident declare through it), after TASK-25.6 (Opsgenie client) and TASK-114 (the capabilities directory and shape check). TASK-123 and TASK-124.2 are superseded by it.

Tolerated until then:
- `packages/oncall_sync` holding its own Opsgenie adapter and `ports.py` (TASK-146.2);
- the product catalog holding an Opsgenie-specific schedule value and the legacy declare flow calling Opsgenie directly.

**Changes:**
- 2026-10-09: Accepted (TASK-146). On-call is a capability with two schedule sources; rotations are a source, not a capability; Opsgenie's end is a one-adapter change.
- 2026-10-27: Opsgenie's end of support recorded (2027-04-05). Opsgenie is only an adapter behind on-call and user rotations; TASK-146 is re-cut before planning to re-architect both features, choosing the replacement source before that date (human, TASK-111.12 planning).
- 2026-11-16: Built (TASK-146.1.1). Lookups return `OperationResult` (an unknown system is `ADAPTER_NOT_FOUND`, no custom exception); `Account` is shaped as TASK-83.4 specifies; the host's settings reads of `integrations.opsgenie` in `server/` are allowed beside the one adapter.
- 2026-11-17: `packages/user_rotations` deleted (TASK-146.1.2): its rotation files moved byte-identical to `capabilities/oncall/adapters/rotation_files/`, `/sre rotations` is served by `capabilities/oncall/entrypoints/slack.py` under the `oncall` enablement key, and `oncall_sync` reads self-managed rotations only through `capabilities.oncall.api`, skipping a rotation whose lookup fails instead of emptying its usergroup.
- 2026-11-18: TASK-145.7.9 (human OQ6): incident declare asks `on_call_now` for the chosen placement's schedule; until the product catalogue holds it (TASK-165.1), the incident's interim lookup reads the placement folder's `genie_schedule` and builds the reference with the `OPSGENIE` constant, the one tolerated Opsgenie name outside the capability.
- 2026-12-15: Accepted with #2018 (TASK-221.1, human): schedules carry a purpose and incident declare reads only `on_call`, and the CanadaLogin website ATC is `point_of_contact` while CanadaLogin product incidents stay with its on-call; self-managed overrides (replace, never shift) and declared time off are built ahead of the Opsgenie replacement, which stays undecided; a conflict proposes a substitute a person confirms, and unknown availability is never free (human, TASK-221).
- 2026-12-16: TASK-221.2: a self-managed rotation file names its IANA `time_zone` and a local `rotation_start` (both required; the America/Toronto default in code is gone); shifts turn at the start's local time across daylight saving (the usergroup had turned an hour late in summer); the CanadaLogin website ATC roster matches the website's rotation.yml (human, TASK-221.2 plan v2 OQ2 (b)), and its group handle is `cl-atc-website` (was `canadalogin-website-atc`), following the `cl-oncall-<role>` handles of the Opsgenie mappings (human, 2026-12-16).
- 2026-12-16: a `point_of_contact` rotation reaches an incident only as a product contact in the product catalogue, invited within its coverage hours and never paged; built with TASK-165.1, which generalises the Notify management invite (human, TASK-221.2 plan v2 OQ1 (c)).
