---
id: TASK-221.3
title: >-
  Schedules carry a purpose, on_call or point_of_contact, with weekday coverage
  hours in each member's time zone; incident declare invites only on_call
  schedules
status: Done
assignee: []
created_date: '2026-12-15T21:49:00Z'
updated_date: '2026-12-16T17:12:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.1
references:
  - app/capabilities/oncall/api.py
  - app/capabilities/oncall/domain.py
  - decisions/oncall.md
parent_task_id: TASK-221
priority: medium
ordinal: 617000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. The on-call capability models every schedule as on-call: Schedule, Rotation and Shift carry no purpose, and a shift covers the whole week. The CanadaLogin website ATC is a point-of-contact duty: weekdays only, 09:00-17:00 in the member's own IANA zone (one member is in Mountain time), no evenings or weekends, no paging. If a product's schedule reference ever pointed at it, incident declare would invite the ATC as on-call. The usergroup sync should still project it, and the schedule view and announcement need the coverage hours, including the team-zone equivalent the website post prints ("In Eastern that's 11 a.m. to 7 p.m. EDT").

CLASSIFICATION. canadalogin-website-atc is point_of_contact. Its members are the subset of the CanadaLogin team specialised in the static website, and @canadalogin-website-atc is how website questions reach them. A CanadaLogin product incident is routed as today: declare reads the product's schedule (the placement folder's genie_schedule, an Opsgenie reference, until the TASK-165.1 catalogue) and invites that on-call team. The purpose guard keeps that true once the catalogue can hold self-managed references.

DOMAIN-MODEL GATE. Purpose and coverage are independent axes: an on_call rotation may be business-hours only, and a point_of_contact rotation may in future be daily. The plan records the scenario matrix (24/7 on-call, business-hours on-call, the ATC, weeks_per_shift > 1, one person on several rotations) and how Opsgenie schedules map (always on_call). Purpose is a closed enum: an unknown or missing value is never treated as on_call by incident declare (fail closed); existing rotation files without a purpose keep their current behaviour for the usergroup sync.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A rotation declares its purpose and coverage hours; Opsgenie schedules are on_call; each member may name an IANA time zone, defaulting to the rotation's
- [x] #2 Incident declare invites only members of on_call schedules; a point_of_contact or unknown purpose invites nobody and says so, never failing the declare
- [x] #3 oncall_sync projects both purposes into their usergroups; in a coverage gap the group keeps its person
- [x] #4 /sre rotations view shows each week's start and end in the reader's own time (Slack date tokens) and its coverage hours as text in the member's zone, correct across daylight saving
- [x] #5 The plan records the scenario matrix and fail-closed rule before implementation
- [x] #6 cl-atc-website.json declares purpose point_of_contact; a declare for a CanadaLogin product incident invites the members of the product's Opsgenie schedule and nobody from cl-atc-website, even when a product's schedule reference names the ATC rotation
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-16 (human, H137): plan v2, all as recommended, G1-G3 included. Split by the size gate into TASK-221.3.1 (purpose and the declare guard: ACs #2, #3 purpose part, #6, #1 purpose part) and TASK-221.3.2 (coverage hours, member zones, the view: ACs #1 rest, #3 gap part, #4). AC #5 is met by this plan (section 3).

v2, 2026-12-16. Every open question was reassessed at program scope (section 5): the ADRs, the open backlog docs (doc-1, doc-2, doc-11, doc-15, stack handoffs doc-17 to doc-20), prior task rulings, upcoming tasks, and cited current practice where a gap showed. Three recommendations changed from v1 (kept as plan-v1.md):
- **Q2 and Q5:** `on_call_now` becomes coverage-aware, as PagerDuty's restrictions are. This replaces a second "on duty" method.
- **Q4:** the view shows the member's zone as text and the reader's own zone through Slack's date token. This replaces a fixed team zone.

**Approved 2026-12-16 (human, H137): plan v2, all as recommended, G1-G3 included.** The human added: Canadian time zones changed this year for some provinces, and the provinces have not all taken the same position. That is complex but manageable (section 6, time-zone data).

Section 7 proposes three ADR gaps and their fixes. Read against #2020's head 370ebdff in clone /home/vscode/clones/oc2213plan-002828.

## 1. Starting point (read in code)

- `Schedule`, `Rotation`, `Shift` and `ScheduleReference` carry no purpose and no coverage (app/capabilities/oncall/domain.py:18-78). A shift covers the whole week.
- The rotation file (adapters/rotations.py:44-95, `RotationFile`, `extra="forbid"`) has handle, name, members (bare Slack ids), weeks_per_shift, and the required `time_zone` and local `rotation_start` from TASK-221.2. The only file is cl-atc-website.json (4 members, America/Toronto, 2026-09-07T09:00).
- `OnCallLookup` (api.py:39-57) has `on_call_now`, `get_schedule` and `list_schedules`. `OpsgenieSource.get_schedule` is `UNSUPPORTED_OPERATION` (adapters/opsgenie.py:91-93), so a consumer cannot read an Opsgenie schedule's attributes through `get_schedule`.
- Declare's on-call stage (features/incident/response/service/declare.py:460-474):
  - It asks the placement lookup for a reference, then calls `on_call_now`.
  - Any outcome but DONE posts `declare.post.on_call_unavailable` (EN: "Nobody on call was invited: this product has no on-call schedule, or the on-call service could not be reached.").
  - The interim lookup (core/adapters/legacy_schedule.py:46) builds only `OPSGENIE` references. **No production declare can reach a rotations schedule today.**
- oncall_sync (packages/oncall_sync/adapters/rotations.py:26-59) lists the rotations, then calls `get_schedule(horizon_weeks=0)` for the name and `on_call_now` for the person. When nobody comes back, it logs the WARNING `oncall_sync_user_rotation_skipped` (`no_slack_user_on_call`) and leaves the group as it was.
- `/sre rotations view` (entrypoints/slack.py:101-122) shows each shift as `<!date^…>` tokens. Its strings are hard-coded English: a private modal, which i18n.md (2026-11-17) says carries its opener's locale. capabilities/webhooks has its own `locales/`, loaded by its plugin, which is the precedent for a capability catalogue.
- The website's rotation.yml (read 2026-12-16):
  - It has `coverage: {start: "09:00", end: "17:00"}` "in each member's own local timezone".
  - It has `team_timezone: America/Toronto` ("When the ATC is somewhere else, the Slack post also spells out their hours in this timezone").
  - Each member has a `timezone`: three are America/Toronto, and Cheyenne (U0ALJ25B604) is America/Yellowknife (a tzdata link to Edmonton; resolves in the app's Python). In tzdata 2026e (system) and 2026f (Python package), Edmonton is UTC-6 all year, abbreviated CST, so Cheyenne's 09:00 is 10:00 EST in winter and 11:00 EDT in summer. The website's "11 a.m. to 7 p.m. EDT" is the summer case. The view must take offsets from tzdata, never from a fixed MT/ET difference.

## 2. Program scope (summary; the per-question assessment is section 5)

- **oncall.md** (as amended in #2020) settles that purpose is a closed set, that declare reads only `on_call`, and that missing or unknown is never `on_call`.
  - A `point_of_contact` rotation reaches an incident only as a TASK-165.1 product contact, within coverage hours.
  - Coverage is "weekdays in each member's IANA time zone", "a separate axis from purpose".
  - Opsgenie schedules are `on_call`. Checks line 6 names the declare test.
  - It does not say where purpose is held per source, what "on call now" means outside coverage, or what the public surface adds (section 7, gap G1).
- **organisation-content.md :56-58, :79, :87.** "Self-managed rosters (members and cadence)" are a **managed** kind (owner: the TASK-146 re-cut). The in-code files are tolerated until then. So purpose, coverage and member zones are fields of the roster's model: in the file now, in a managed record later. managed-content.md: the same model validates both, every write is permission-checked, versioned and audited, and schemas evolve expand-then-contract.
- **people-and-accounts.md :42.** Profile attributes (display name, email, manager) come from the person's primary identity. No ADR names a person's time zone (gap G3).
- **i18n.md :31** and the TASK-145.8.3 ruling N13 (2026-11): a per-user Slack lookup (`users.info`) only where a surface needs one, through a contract. The incident update modal dropped the legacy `users.info` tz lookup and shows instants through Slack's date token. incident-management.md :217 renders times "for no particular reader" in `[incident_core] time_zone`. No ADR states the rule for times shown to a reader (gap G2).
- **configuration.md :81.** One fact, one key. `[incident_core] time_zone` belongs to the incident feature; a capability cannot read a feature's slice (plugin-architecture.md).
- **Upcoming tasks.**
  - TASK-221.4: whole-week policy for point_of_contact swaps; the view marks swapped weeks.
  - TASK-221.5: availability in the member's zone, less federal holidays (its own port) and time off; the Monday announcement.
  - TASK-165.1 AC #9: product contacts within coverage hours, with "when coverage resumes".
  - TASK-146 re-cut: managed rosters (its note: "If Opsgenie's replacement supports overrides, self-managed rosters may not be needed").
  - TASK-83 chain: people and profile attributes. No child owns a time zone.
  - TASK-146.3 is Done; its "nobody, and say so" rule stays.
- **doc-15.** D33 (team and role membership source) is untouched: a rotation's members are people, not a team source. E5 (TASK-165.3) takes product contacts through TASK-165.1 and reads nothing new. A2/E2's GoAlert remains undecided: a future vendor source answers purpose by the rule in G1.

## 3. Domain model (AC #5): scenario matrix and the fail-closed rule

- `SchedulePurpose` is a closed `StrEnum` (`on_call`, `point_of_contact`) on `Schedule`; the schedule's source owns it.
- `Coverage(weekdays, start, end)` is optional on `Rotation`. `None` means every hour of the shift. The times are local, read in each member's zone.
- Member zones are optional on `Rotation` and default to the rotation's zone.
- `ScheduleReference` stays system plus id, so whoever holds a reference cannot assert a purpose.
- **"On call now" means covered now**, as PagerDuty's restrictions create "coverage gaps in a schedule when no one is on call". Outside coverage, `on_call_now` is empty, and `coverage_resumes` says when it resumes.

| Scenario | purpose | coverage | declare (on-call invite) | oncall_sync | `on_call_now` / `coverage_resumes` | view |
| --- | --- | --- | --- | --- | --- | --- |
| Opsgenie 24/7 product on-call | on_call (source answers, no call) | none in our model; Opsgenie applies its own restrictions | invites `on_call_now`'s people (today) | unchanged | Opsgenie's answer; no resume time | n/a (get_schedule unsupported) |
| Self-managed business-hours on-call | on_call | weekdays 09-17 | inside hours: the week's person; outside: nobody and the notice, never failing | keeps the group through a gap (below) | person inside hours; empty plus resume time outside | hours per week |
| CanadaLogin website ATC | point_of_contact | weekdays 09-17, member zones | **nobody**; notice posted; never fails the declare | the week's person: the group changes at coverage start, then holds through evenings and weekends | as above, for TASK-165.1 | Cheyenne's rows: her zone's text plus the reader's own time |
| weeks_per_shift 2 | either | either | by purpose and hours | as above | coverage on each covered day of both weeks; resume time can be in the shift's second week | one row per shift |
| One person on two rotations | per schedule | per rotation | invited only through the on_call reference | in both groups | independent | independent |
| Member zone with other DST rules (America/Regina against Toronto) | either | yes | by purpose and hours | as above | the member's local hours, by absolute time | correct each week (member text; reader token per instant) |
| Member east of the rotation zone (Halifax: Monday 09:00 AT = 08:00 ET, before the 09:00 ET handover) | either | yes | by purpose | as above | evaluated for the person whose shift contains the instant; that hour is in the previous person's shift, outside their hours | as computed |
| Missing or unknown purpose in a roster | - | - | the roster fails validation (boot for the file; a refused write for a future managed record) | - | - | - |
| A source that cannot say (rotation not found, unknown system, failure) | unknown | - | nobody; notice posted | skipped as today | the error result | error reply as today |
| Future daily point_of_contact | point_of_contact | all seven days | nobody | as above | by hours | by hours |

**Fail-closed rule.** Declare invites on-call people only after the source has answered `on_call` for that reference. A failed purpose read, an unknown system, a missing rotation or `point_of_contact` all invite nobody and post the existing notice. Each logs `incident_declare_on_call_skipped` with `reason` (`not_on_call_purpose`) or the error code. The stage is never an exception. A roster cannot hold a missing or unknown purpose.

**oncall_sync in a coverage gap.** An empty `on_call_now` already makes the sync skip the rotation and keep the group. Slack cannot empty a group anyway: `usergroups.users.update` refuses an empty list (`no_users_provided`; "You cannot use this method to remove all members from a user group. Instead, use the usergroups.disable method", docs.slack.dev). The skip is logged at INFO with reason `outside_coverage` when `coverage_resumes` names a time, instead of the WARNING, so evenings do not raise twelve warnings an hour.

## 4. Size gate: two subtasks

One PR would touch about 15 files (10 Python, JSON, two locale catalogues, README, ADRs) across three areas: the capability, incident response and oncall_sync. That exceeds the gate. The guard goes first, alone and small; the coverage model and its consumers go second.

### TASK-221.3.1: schedule purpose and the declare guard (ACs #2, #3, #6; AC #1 purpose part)

Branch `task-221.3.1-schedule-purpose` from main after #2020. About 110 production lines in 9 files, plus the ADR and task edits of section 7. Nothing in production changes: declare builds only Opsgenie references, which answer `on_call`.

1. **domain.py.** `SchedulePurpose(StrEnum)`: `ON_CALL = "on_call"`, `POINT_OF_CONTACT = "point_of_contact"`. `Schedule.purpose: SchedulePurpose`, required, with no default.
2. **adapters/rotations.py.** `RotationFile.purpose: SchedulePurpose`, required. An unknown value fails load naming the file, as `time_zone` does. It is carried into `to_schedule`. `RotationsSource.schedule_purpose(reference)` returns the purpose, or NOT_FOUND.
3. **interfaces.py, api.py, service.py.** `ScheduleSource` and `OnCallLookup` gain `async def schedule_purpose(reference) -> OperationResult[SchedulePurpose]`, routed by system (an unknown system is `ADAPTER_NOT_FOUND`). api.py exports `SchedulePurpose`.
4. **adapters/opsgenie.py.** `schedule_purpose` answers `ON_CALL` without a call.
5. **adapters/in_memory.py.** `purposes: Mapping[ScheduleReference, SchedulePurpose] | None`. Opsgenie answers `ON_CALL`; rotations answer their seeded schedule's purpose, otherwise NOT_FOUND. The conformance suite runs both.
6. **declare.py `on_call()`.** After the reference it reads `schedule_purpose`:
   - a failure returns `stage_result(...)`;
   - anything but `ON_CALL` returns `StageResult(SKIPPED, reason="not_on_call_purpose")` and logs `incident_declare_on_call_skipped` (`schedule_system`, `schedule_id`, `purpose`);
   - only then does it call `on_call_now`.

   The notice is reused (OQ-B).
7. **cl-atc-website.json.** `"purpose": "point_of_contact"`.
8. **capability README.md.** `purpose` in the example; declare never invites a point_of_contact rotation.
9. **decisions/oncall.md.** G1's text and a Changes line.

Tests (failing first):
- File load: a file without purpose, or with `"pager"`, fails and names the file.
- Conformance: `schedule_purpose` on both systems; an unknown system is `ADAPTER_NOT_FOUND`; a missing rotation is NOT_FOUND.
- Declare run, with the fake placement lookup returning `ScheduleReference(ROTATIONS, "cl-atc-website")`:
  - (AC #6) nobody from it is invited, the notice is posted, and the declare completes;
  - (AC #2) the same for a reference whose purpose read fails;
  - an Opsgenie reference still invites its people;
  - `on_call_now` is not called for a point_of_contact reference.
- Sync (AC #3): a point_of_contact rotation is projected with its week's person.

### TASK-221.3.2: coverage hours, member zones and the view (AC #1 rest, AC #4)

Branch `task-221.3.2-coverage-hours` from main after 221.3.1. About 230 production lines across 9 Python files, the JSON file, two locale catalogues and the README. Areas: the capability, plus one log line in oncall_sync. User-visible: the view and the group's handover time for a member outside Toronto.

1. **domain.py.**
   - `Coverage(weekdays: frozenset[int], start: time, end: time)` with `start < end`; a window across midnight is refused (no scenario needs one).
   - `Rotation` gains `coverage: Coverage | None = None` and `member_zones: tuple[tuple[OnCallPerson, ZoneInfo], ...] = ()`. Both default, so existing constructors stay valid.
   - Pure functions:
     - `member_zone(rotation, person)`;
     - `whos_on` gets a coverage-aware partner `on_duty(rotation, at) -> OnCallPerson | None`;
     - `coverage_resumes(rotation, at) -> datetime | None`: walks forward up to one cycle, across shifts;
     - `coverage_window(shift, rotation)` for display.
2. **adapters/rotations.py.**
   - Optional `coverage: {"weekdays": ["mon",…], "start": "09:00", "end": "17:00"}`, validated.
   - `members` accepts a bare id or `{"id": "U…", "time_zone": "…"}`, the zone validated like the rotation's.
   - `on_call_now` answers `on_duty`.
   - New `coverage_resumes(reference)`.
3. **interfaces.py, api.py, service.py, opsgenie.py, in_memory.py.** `async def coverage_resumes(reference) -> OperationResult[datetime | None]`. Opsgenie answers `None` without a call: its own restrictions already shape its `on_call_now`. `on_call_now`'s docstring says "covered now: empty outside coverage hours or with nobody assigned".
4. **packages/oncall_sync/adapters/rotations.py.** On an empty answer it asks `coverage_resumes`. With a time, it logs INFO `oncall_sync_user_rotation_skipped` with reason `outside_coverage` and `resumes_at`. Otherwise it keeps today's WARNING. The group is never written in a gap.
5. **cl-atc-website.json.** Coverage mon-fri 09:00-17:00. Cheyenne `{"id": "U0ALJ25B604", "time_zone": "America/Yellowknife"}`; the others take the rotation's America/Toronto.
6. **entrypoints/slack.py and capabilities/oncall/locales/oncall.{en-US,fr-FR}.yml.**
   - Each row: the person, the shift's dates, and the coverage hours written in the member's zone with its abbreviation, as `format_incident_time` prints one. "09:00-17:00 CST" is the member's own fact, the same for every reader.
   - When the member's zone differs from the reader's, the row adds that week's first covered window as `<!date^…^{time}|… CST>` tokens. Slack shows "the local timezone of the person seeing the text", from the device; the fallback carries the zone, as Slack advises.
   - Shift starts and ends stay tokens.
   - The modal, its three replies and the help move into the capability's catalogue (EN, FR) in the opener's locale (i18n.md), registered as capabilities/webhooks does.
7. **README.md** and **decisions/oncall.md** (Changes line). **decisions/i18n.md:** G2's rule.

Tests:
- Domain:
  - inside and outside hours, Monday before the handover, Friday after 17:00 local, the weekend;
  - weeks_per_shift 2;
  - America/Regina against Toronto across 2027-03-14;
  - Halifax at Monday 08:30 AT;
  - `coverage_resumes` from Friday 18:00 in Cheyenne's zone lands on Monday 09:00 in the next person's zone.
- File: coverage validation, the member object form, an unknown member zone.
- Conformance: `coverage_resumes` on both systems; `on_call_now` empty outside hours (fake seeded the same way).
- Sync:
  - outside hours: INFO `outside_coverage`, no write;
  - inside hours: the week's person;
  - a failure: WARNING as today.
- View (AC #4), clock pinned:
  - Cheyenne's row reads "09:00-17:00 CST" in January and in June (tzdata's year-round UTC-6);
  - the token's epoch is 15:00Z in both;
  - a Regina-like member against a Toronto reader shows the hour change across 2027-03-14;
  - a Toronto member has no extra token;
  - a French opener gets French strings;
  - a rotation without coverage shows the shift's start and end.

## 5. Open questions, assessed at program scope

Each question below answers: is there an ADR, was it settled before, is an upcoming task on it, and is there a gap.

**Q1. Where purpose lives, and how declare reads it fail-closed.**
- *ADR:* oncall.md settles the closed set and fail-closed reading, not the place. organisation-content.md makes rosters a managed kind, so purpose is a field of the roster model; managed-content.md makes a change to it a permission-checked, audited write.
- *Prior:* TASK-146.1.1 settled that lookups return `OperationResult` with `ADAPTER_NOT_FOUND` for an unknown system, which the new call follows.
- *Upcoming:* TASK-165.1 holds references only; the TASK-146 re-cut makes rosters managed.
- *Gap:* how a vendor source knows purpose (G1).
- **Recommendation (a):** on the roster model (the file now), answered by each source through `schedule_purpose`, read by declare before `on_call_now`.
  - *Real-life impact:* whoever edits a product's catalogue entry cannot make the ATC look like on-call. No extra Opsgenie call. A forgotten purpose stops the file load in CI, not a declare. Later, turning a roster into on-call is an audited, permissioned change.
- (b) On `ScheduleReference`. *Impact:* one wrong catalogue entry invites the ATC to incidents; AC #6 fails.
- (c) A provisioned purpose mapping per schedule for every source. *Impact:* the ATC file and a second file must agree. Kept only for a future vendor hosting point-of-contact schedules (G1).

**Q2. The coverage check** (changed from v1).
- *ADR:* oncall.md says coverage is a separate axis, not what "on call now" means outside it.
- *Prior:* none.
- *Upcoming:* TASK-165.1 AC #9 needs "within hours" and "when coverage resumes". TASK-221.5 needs coverage days.
- *Practice:* PagerDuty restrictions "create coverage gaps in a schedule when no one is on call" (docs.pagerduty.com, Schedule Basics). The vendors' "who is on call now" is coverage-aware; the page does not say which zone restrictions use. Opsgenie's page says rotations "can be restricted to a certain day and time of the week" and does not state the zone either.
- **Recommendation:** `on_call_now` is covered-now (empty in a gap), plus `coverage_resumes(reference)` on `OnCallLookup`, with the rules in pure domain functions.
  - *Real-life impact:* one meaning of "on call now" for every source and consumer. A business-hours on-call rotation invites nobody at 22:00 and says so, rather than inviting someone who is off. TASK-165.1 reads the same two calls for the ATC. The view and any invite cannot disagree.
- v1's alternative (`on_call_now` always the week's assignee, plus a separate `on_duty_now`). *Impact:* two "now" answers that consumers must choose between. A business-hours on-call rotation would be invited off hours.

**Q3. A member's zone.**
- *ADR:* people-and-accounts.md has no time-zone attribute (gap G3). i18n.md :31 allows a per-user Slack lookup only where a surface needs one, through a contract.
- *Prior:* TASK-145.8.3 N13 removed the legacy `users.info` tz lookup in favour of Slack's date token.
- *Upcoming:* none owns a person's zone (TASK-83 chain checked).
- *Practice:*
  - OIDC Core's standard claim `zoneinfo` ("String from IANA Time Zone Database representing the End-User's time zone") and SCIM's `timezone` (RFC 7643, IANA format) make a zone a person attribute.
  - Google's Directory `users` resource has no time-zone field, so the primary IdP import cannot supply one.
  - Microsoft Graph has it in `mailboxSettings.timeZone` (needs `MailboxSettings.Read`; Windows or IANA format by tenant).
  - Slack's user object has `tz` (IANA-style examples, `users:read`). Slack's help on automatic zones was not readable (404).
- **Recommendation (a):** written in the roster per member, only where it differs from the rotation's zone (one entry: Cheyenne). This is tolerated until people carry a zone attribute (G3).
  - *Real-life impact:* works without Slack, reviewed, stable while travelling, and matches the website's file.
  - *Privacy:* a member's zone in the public repo is personal information, though low sensitivity and already public in the website's own repository. It leaves the repo when rosters become managed records or the person record holds it.
- (b) Slack profile `tz`. *Impact:* every coverage answer depends on a Slack call, and a failure is "unknown", never covered, so the ATC is not invited. A travelling member's hours move with the device.
- (c) Profile with file fallback. *Impact:* both costs.

**Q4. The second rendering in the view** (changed from v1).
- *ADR:* configuration.md :81 (one key) and incident-management.md :217 cover times "for no particular reader". Nothing covers a time shown to a reader (gap G2).
- *Prior:* TASK-145.8.3 N13 shows instants with Slack's date token.
- *Upcoming:* TASK-221.5's Monday announcement is a shared post with the same need.
- *Practice:* Slack: "Text containing a date or time should display that date in the local timezone of the person seeing the text", from the device's setting, with the zone in the fallback (docs.slack.dev, formatting).
- **Recommendation:** the member's hours as text in their zone, plus the same window as date tokens, so each reader sees their own time.
  - *Real-life impact:* for Cheyenne's week in January a Toronto reader sees 10:00-18:00 and a Vancouver reader 07:00-15:00, with nobody doing arithmetic or knowing about Alberta's year-round time. No team-zone key or fact is needed. The website's "In Eastern that's…" line becomes "in your time", which is what it approximated.
  - AC #4 is reworded from "in the configured team zone" to "in the reader's own zone".
- Alternative: the rotation's `time_zone` as the team zone (v1). *Impact:* right for Toronto readers only.

**Q5. oncall_sync outside coverage hours** (follows Q2).
- *ADR:* oncall.md (2026-11-17 Changes): the sync skips a rotation whose lookup fails instead of emptying its group.
- *Practice:* Slack cannot empty a group (`no_users_provided`; use `usergroups.disable`).
- *Upcoming:* TASK-221.5 lists "whether a Slack usergroup can be emptied (verify before relying on it)", answered here: it cannot.
- **Recommendation:** in a coverage gap the sync writes nothing and keeps the group (INFO `outside_coverage`). The group changes when the new week's person is first covered.
  - *Real-life impact:* @cl-atc-website holds the week's ATC all week, as today. For Cheyenne's weeks, the switch moves from Monday 09:00 ET to her 09:00 (UTC-6 all year in tzdata 2026e: 10:00 ET in winter, 11:00 in summer), so a mention between 09:00 and 11:00 ET still reaches last week's ATC. Nothing writes the group on evenings.
- Alternative: disable the group outside hours. *Impact:* a mention after 17:00 reaches nobody, and the group would be re-enabled every morning.

**Q6. AC #6.** No choice once Q1 (a) is taken. *Real-life impact:* none today (the interim lookup reads only Opsgenie ids). Once TASK-165.1 holds self-managed references, a mis-pointed product cannot pull the ATC in as on-call.

**OQ-A. Purpose required.**
- *ADR:* managed-content.md: the same model validates files and records, and schemas evolve expand-then-contract.
- *Prior:* TASK-221.2 OQ2 (b) made `time_zone` required.
- No managed roster records exist yet, so required costs no expand step.
- **Recommendation:** required. *Real-life impact:* whoever adds a rotation states whether it is on-call; a forgotten purpose fails in CI.

**OQ-B. The notice for a point_of_contact reference.**
- *ADR:* oncall.md Consumers: "a missing or failing source invites nobody and says so".
- *Prior:* TASK-146.3 built that notice.
- **Recommendation:** reuse `declare.post.on_call_unavailable` (it says the product has no on-call schedule, which is accurate), with the precise reason in the log. *Real-life impact:* no new strings.

## 6. Order and blast radius

1. **221.3.1, after #2020 merges** (same files). Nothing changes in production. One `git revert` undoes it.
2. **221.3.2, after 221.3.1.**
   - Blast radius: the /sre rotations view, and the ATC group's switch time in a non-Toronto member's week. One revert undoes it.
   - A user announcement in #cl-website: the view shows each member's hours in your time, and the group moves at the new ATC's 09:00.
   - A developer change notice: the rotation file gains `purpose` (slice 1), `coverage` and member zones (slice 2); `on_call_now` is empty outside coverage hours.
3. **TASK-221.4 follows.**

**Time-zone data (human, 2026-12-16).** Canadian provinces changed their rules in 2026 and not in the same way: tzdata 2026e puts America/Edmonton, and America/Yellowknife with it, on UTC-6 all year, while Toronto and Regina keep their rules. The app does not hard-code an offset, abbreviation or "Mountain/Eastern" difference anywhere; every offset comes from `ZoneInfo`.
- **The runtime's source:** Python reads the system zone files first (`zoneinfo.TZPATH`: /usr/share/zoneinfo, the image's Debian tzdata, 2026e in the devcontainer). The `tzdata` Python package (2026f here) is only a fallback. No pin exists in pyproject or the Dockerfile.
- **Keeping it current:** the base-image digest updates (TASK-211's Renovate rules) keep it current. A province's next change reaches the bot with the next base-image bump, with no code change.
- **Tests:** they build their cases from ZoneInfo at run time and compare against the same rules (for example, Cheyenne's row against `ZoneInfo('America/Yellowknife')`'s own offset). They never pin an offset that a tzdata release could change. A rule-stable zone (America/Regina, no DST) covers the cross-DST cases.
- **The view:** the member's text carries the abbreviation tzdata gives. The reader's time comes from Slack on their device, so a reader whose device data is older than the image's may see an hour's difference until the device updates. The member's own text stays right.
- **Change notice (slice 2):** a rotation member's zone is an IANA name of their city, never a fixed offset or abbreviation.

## 7. ADR gaps and task scope changes (ride with 221.3.1's PR, except where marked)

**G1, decisions/oncall.md.**
- Purpose and coverage are fields of the roster model (file now, managed record later), answered by each source. A vendor on-call source (Opsgenie, a future GoAlert) answers `on_call` for every schedule; a vendor that hosts a point-of-contact schedule needs a provisioned mapping naming its purpose before declare can read it.
- "On call now" is covered now. A coverage gap is an empty answer with a resume time, never an error. The sync keeps a group through a gap (Slack cannot empty one).
- The public surface adds `schedule_purpose` and `coverage_resumes` (slice 2).
- Checks gain a test that a point_of_contact rotation is empty outside its hours and not invited inside them.
- Cited: PagerDuty Schedule Basics, Slack `usergroups.users.update`.

**G2, decisions/i18n.md (slice 2).** "A time shown to a reader in Slack is a date token, shown in the reader's own zone, with the zone in its fallback; a time that belongs to a person or a schedule (a member's working hours) is written in that zone; a time for no particular reader (a document, a stored report) uses the feature's configured zone." Cited: Slack's formatting page; precedents TASK-145.8.3 N13 and incident-management.md :217.

**G3, decisions/people-and-accounts.md.**
- A person may carry a working time zone (IANA), as OIDC's `zoneinfo` and SCIM's `timezone` do. Its source is open: Google's Directory has none, and Graph's `mailboxSettings` needs a scope service-accounts.md does not grant.
- Tolerated until then: the roster's per-member zone (owner: the TASK-83 child below). Added to the tolerated list.

**Task edits** (CLI, in 221.3.1's clone):
- Create TASK-221.3.1 and TASK-221.3.2.
- TASK-221.3:
  - plan v2;
  - AC #4: "in the member's zone and, for a reader in another zone, in the reader's own zone";
  - AC #3: "projects both purposes; in a coverage gap the group keeps its person".
- TASK-221.5 note:
  - the Monday announcement uses G2 (date tokens, no team zone);
  - a Slack group cannot be emptied (answered);
  - the holiday port extends `on_call_now` and `coverage_resumes`, so a holiday is outside coverage before TASK-165.1 reads it.
- TASK-165.1 note: contacts call `schedule_purpose`, `on_call_now` and `coverage_resumes`.
- TASK-146 note: the managed roster model carries purpose, coverage and member zones; changing a purpose is a permissioned, audited write.
- A TASK-83 child, "a person's working time zone", with its source to be decided. The task id is checked on main and in Lane B's worktree before creation.

Handbook and the website's ATC-ROTATION.md are their owners' content: no edit here.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 (human, TASK-221.2 plan v2): (1) OQ1 (c): TASK-165.1 invites a product's point_of_contact contacts within coverage hours, so the coverage check built here is a capability function on capabilities.oncall.api (who is on duty now, and when coverage resumes), not private to the /sre rotations view. Declare's on-call invite stays on_call only (ACs #2, #6). (2) OQ2: rotation files now require time_zone and a local rotation_start (TASK-221.2). No vendor documents per-member coverage hours (PagerDuty, Opsgenie and incident.io use member zones for display and notifications only); at planning, weigh reading a member's zone from the Slack profile (users.info tz) against writing it in the file.

2026-12-16 (human): the ATC group handle is cl-atc-website (was canadalogin-website-atc), following the cl-oncall-<role> handles of the Opsgenie mappings; renamed in TASK-221.2's PR (rotation file cl-atc-website.json). Read the old handle in this task's description as the new one.

2026-12-16 (human, H137): plan v2 approved, all as recommended, G1-G3 included. AC #3 reworded (projects both purposes; in a coverage gap the group keeps its person, since Slack cannot empty a usergroup) and AC #4 reworded (the reader's own zone through Slack date tokens, replacing a configured team zone). Canadian provinces changed time-zone rules in 2026, not all alike (tzdata 2026e: America/Edmonton and Yellowknife UTC-6 all year): offsets only from ZoneInfo, tests derive from it. Subtasks TASK-221.3.1 and TASK-221.3.2 created; TASK-83.18 created for a person's working time zone.

2026-12-16 (TASK-221.3.1 review, human): the fail-closed rule's logging is settled as in TASK-221.3.1's notes: a point_of_contact skip is INFO incident_declare_on_call_skipped; a failed purpose read is WARNING incident_declare_on_call_failed (observability.md levels; same event as a failed on_call_now). TASK-221.3.2 removes the oncall.md Migration line tolerating on_call_now without coverage.

2026-12-16: AC #4 reworded after the E1 ruling (human, H145): the reader's own time through the week's start and end tokens, the member's hours as text in their zone (decisions/i18n.md times shown to a reader). ACs met by TASK-221.3.1 (#2022: #2, #5, #6 and the purpose part of #1) and TASK-221.3.2 (#1, #3, #4).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Schedules carry a purpose (TASK-221.3.1, #2022) and rotations carry coverage hours and member zones, with covered-now on_call_now, coverage_resumes, the sync's gap handling and the view's hours (TASK-221.3.2).
<!-- SECTION:FINAL_SUMMARY:END -->
