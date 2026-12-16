---
id: TASK-221.2
title: >-
  Rotation handover stays at the local start time across daylight saving,
  rotation files name their time zone, and the CanadaLogin ATC roster matches
  the website's
status: Done
assignee: []
created_date: '2026-12-15T21:49:00Z'
updated_date: '2026-12-16T00:19:00Z'
labels:
  - oncall
  - bug
dependencies: []
references:
  - app/capabilities/oncall/domain.py
  - app/capabilities/oncall/adapters/rotations.py
  - app/capabilities/oncall/adapters/rotation_files/canadalogin-website-atc.json
parent_task_id: TASK-221
priority: high
ordinal: 616000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. Reproduced 2026-12-15: with a real UTC clock, whos_on in app/capabilities/oncall/domain.py hands over at 10:00 EDT in summer because it divides elapsed absolute time by a week, while shift_windows (which feeds /sre rotations view) adds weeks on the local clock and shows 09:00. The usergroup and the view disagree for an hour every summer Monday. A rotation_start written with a fixed UTC offset would also drift an hour at each change. The rotation file format has no time zone: DEFAULT_ROTATION_START in adapters/rotations.py hard-codes America/Toronto.

The CanadaLogin ATC file (rotation_files/canadalogin-website-atc.json) has 2 members and no rotation_start, while the website's rotation.yml has 4 members and anchor_week 2026-09-07, so @canadalogin-website-atc and the Monday post can name different people. Aligning roster and start removes that divergence except for weeks with declared time off or swaps, which only the website applies until TASK-221.4. Independent of the ADR amendment: no new behaviour, a bug fix and a content correction.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With a UTC clock, whos_on and shift_windows name the same person at 08:59, 09:00 and 09:01 local on a summer Monday and a winter Monday, including the weeks containing the spring-forward and fall-back dates
- [x] #2 A rotation file names its IANA time_zone and its rotation_start as local time, both required and validated at load (an unknown zone, a missing field or an offset start fails the load with a clear error)
- [x] #3 The CanadaLogin ATC rotation file (cl-atc-website.json, formerly canadalogin-website-atc.json) has the website roster's members in rotation.yml order and starts on the week of 2026-09-07, so for every week with no time off or swap the bot and rotation.py who name the same member
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-16 (human, plan v2: OQ1 (c) product contacts, OQ2 (b) required time zone). After approval (human, 2026-12-16): the group handle is cl-atc-website, file cl-atc-website.json (see notes).

Row 8 (OC), doc-11 Lane A. Branch `task-221.2-rotation-handover-local-time` from main **after #2018 merges** (TASK-221 and its subtasks land on main with it). Single PR. Closes TASK-221.1 in the same PR (section 6).

### 1. What is wrong today (reproduced 2026-12-15 in clone oc2212-233802 at #2018's head d7e6fa36)

- `whos_on` (app/capabilities/oncall/domain.py:74-77) computes `(at - rotation.start) // period`. `at` is UTC (rotations.py `_now`) and `start` is in America/Toronto, so Python subtracts absolute instants. With the default start 1970-01-05 09:00 EST (14:00 UTC), on 2027-06-07 the week index is still 2995 at 09:00, 09:01 and 09:59 EDT and only turns to 2996 at 10:00 EDT. **In summer, the usergroup hands over at 10:00 local.**
- `shift_windows` (domain.py:80-89) adds `timedelta` weeks to an aware Toronto datetime, which Python does on the local clock, so `/sre rotations view` shows 09:00. Inside `shift_windows`, `whos_on(rotation, start)` gets two datetimes with the same tzinfo, which Python also subtracts on the local clock. So the view and the usergroup disagree for one hour every summer Monday. The view's first window is also chosen with the absolute index, so between 09:00 and 10:00 on a summer Monday the view starts with last week's shift.
- A `rotation_start` written with a fixed offset (README example `-04:00`) gives a fixed-offset tzinfo, which drifts an hour at each daylight saving change. The file has no time zone field: `DEFAULT_ROTATION_START` (adapters/rotations.py:38) hard-codes America/Toronto.
- **The roster is wrong in production today.** rotation_files/canadalogin-website-atc.json has 2 members (U09E9LBGN7P Melody, U084FJKLE3V Afonso) and the 1970 default start. The website's .github/rotation.yml (cds-snc/canadalogin-static-website, read 2026-12-15) has 4 members (Afonso, Cheyenne, Melody, Sami), `anchor_week: 2026-09-07`, `team_timezone: America/Toronto`, and `user_group_id: ""`, so SRE Bot is the only writer of the group. The two sides compared week by week (scratch computation):

  | Week of | Bot's group today | Website (rotation.py `pick`) |
  | --- | --- | --- |
  | 2026-12-07 | Melody | Cheyenne |
  | 2026-12-14 | Afonso | Melody |
  | 2026-12-21 | Melody | Sami |
  | 2026-12-28 | Afonso | Afonso |
  | 2027-01-04 | Melody | Cheyenne |

  Only 1 week in 4 agrees. Separately, the website's ATC-ROTATION.md table (Aug 31 Afonso, Sep 7 Cheyenne) disagrees with its own rotation.py (Sep 7 = week 0 = Afonso). That table is the website team's content and stale. AC #3 is measured against rotation.py `who`, as the AC says.

### 2. Program-scope assessment

- **ADR.** decisions/oncall.md as merged with #2018: schedule sources, purpose and coverage hours (221.3), overrides and time off (221.4), availability (221.5). It says nothing about how a weekly rotation's week boundary is computed, or the zone it is computed in. That is a gap this task fills with one Changes line: "a self-managed rotation hands over at its start's local time in its named IANA zone, across daylight saving". configuration.md:184 (one IANA zone per feature, checked at boot) is followed: the zone is checked at load, and the load runs at boot.
- **One fact, one key (configuration.md:81).** The rotation's zone is per-rotation content, not a deployment setting. `[incident_core] time_zone` is the incident feature's render zone and stays separate: a rotation in Vancouver is not an incident render zone. No new settings key.
- **Upcoming tasks.** 221.3 adds per-member zones (defaulting to the rotation's) and coverage hours (09:00-17:00 in each member's zone). This task adds only the rotation-level zone that 221.3's AC #1 defaults to. 221.4 overrides and 221.5 time off build on `whos_on` and `shift_windows` per week, so this task fixes the week index once in the domain and gives them a helper that 221.4 can key overrides on (the week's local start). 221.6 compares the bot to rotation.py for two weeks; this task's roster alignment is its precondition.
- **Consumers.** `RotationsSource.on_call_now` is used by `packages/oncall_sync` (every 5 minutes) and `features/incident/response` declare. Declare only ever builds `opsgenie` references today (legacy_schedule.py), so declare is not affected. `get_schedule` serves `/sre rotations view`. The Opsgenie adapter does not use `whos_on` or `shift_windows`. Only one rotation file ships, so production impact is limited to @canadalogin-website-atc.
- **Domain model (domain-model-evolution).** No new field on `Rotation`. The zone stays the tzinfo of `Rotation.start`, and the domain documents that week arithmetic runs on that zone's local clock. Scenarios checked:
  - (a) Opsgenie-sourced `Rotation`s: only display, unaffected.
  - (b) A UTC start, as in the tests: local equals absolute, so behaviour is identical.
  - (c) 221.3's per-member zone: coverage hours, a separate axis; the handover stays on the rotation's zone.
  - (d) 221.4 overrides keyed by week: the helper returns the week's local start date.

  A `time_zone` field on `Rotation` would change a public `api.py` type and five test constructors for no consumer. 221.3 can add one if coverage needs it.

### 3. Changes

1. **app/capabilities/oncall/domain.py.** One private helper, `_period_index(rotation, at)`. It converts `at` into `rotation.start.tzinfo` and divides the difference between the two naive local wall-clock times by the period. `whos_on` and `shift_windows` both use it. `shift_windows` builds each window's start and end as local wall time plus k periods, re-attached to the zone. With ZoneInfo, an hour that does not exist resolves forward and an ambiguous hour takes the first occurrence (fold 0). A 09:00 start never hits either, and the docstring states the rule. The module docstring states that the handover is at the start's local time in its zone. Net: about 15 lines.
2. **app/capabilities/oncall/adapters/rotations.py** (written for OQ2 (b); under OQ2 (a) it keeps a default instead).
   - `RotationFile.time_zone: str` becomes **required**. Its validator loads `ZoneInfo(value)`, catching `ZoneInfoNotFoundError` and `ValueError` (malformed keys such as `../x`), and raises "time_zone must be an IANA time zone name, got '<value>'". The load re-raises a file's validation error with `rotation_files/<name>` as its title (corrected 2026-12-16 after review: before, only invalid JSON named the file), so boot stops naming the file and the field.
   - `rotation_start` becomes **required** and is **local time without an offset**, read in `time_zone`, as RFC 5545 reads a DTSTART with a TZID. An offset is refused with "rotation_start is local time in time_zone; remove the UTC offset", so the file has one source of truth.
   - A start inside a spring-forward gap takes the offset before the gap, and a repeated time takes its first occurrence. That is RFC 5545 section 3.3.5 and ZoneInfo's `fold=0`, stated in the docstring.
   - `to_schedule` builds `start = rotation_start.replace(tzinfo=ZoneInfo(time_zone))`.
   - `DEFAULT_ROTATION_START` and its hard-coded America/Toronto are deleted (dead code).
   - Net: about 10 lines.
3. **app/capabilities/oncall/adapters/rotation_files/canadalogin-website-atc.json.** Members in rotation.yml order `["U084FJKLE3V", "U0ALJ25B604", "U09E9LBGN7P", "U0B532B2G10"]`, `"time_zone": "America/Toronto"`, `"rotation_start": "2026-09-07T09:00:00"` (local). The week of 2026-09-07 is week 0, as `anchor_week`. The Slack ids are the website's own (member ids, not handles).
4. **app/capabilities/oncall/README.md.** The example file names `time_zone` and a local `rotation_start`; both are required. One sentence covers the handover at that local time across daylight saving.
5. **decisions/oncall.md.** Changes line `2026-12-xx: a self-managed rotation file names its IANA time_zone and its rotation_start as local time (both required, checked at load); the week turns at the start's local time across daylight saving; the CanadaLogin ATC roster matches the website's (TASK-221.2)`. The 2026-12-15 line drops "Proposed, pending human review" (section 6).
6. **decisions/organisation-content.md.** Line 15's "(pointers only; who is on call and every swap live in Opsgenie)" gains "; self-managed rotations take managed overrides and declared time off from TASK-221.4". The 2026-12-15 Changes line drops "Proposed, pending human review" (section 6).

### 4. Tests (TDD, failing first)

- **tests/unit/capabilities/oncall/test_oncall_domain_rotation_assignment.py** (extended; Toronto start, UTC clock):
  - AC #1: parametrised over a summer Monday (2027-06-07), a winter Monday (2027-01-11), the Monday ending the spring-forward week (2027-03-15; DST starts Sunday 2027-03-14) and the Monday ending the fall-back week (2026-11-02 and 2027-11-08). At 08:59, 09:00 and 09:01 local, `whos_on` names the previous, next and next member, and equals the person of the `shift_windows` window that contains the instant.
  - A sweep: every hour from 2026-09-07 to 2028-09-07, `whos_on(at)` equals the containing window's person and that window satisfies start <= at < end. Pure functions, about 17,500 iterations, well under a second.
  - The view's first window at 09:30 local on a summer Monday is this week's shift.
  - The existing UTC-start tests stay green unchanged (scenario b).
- **tests/unit/capabilities/oncall/test_oncall_rotations_adapter_load.py** (extended; AC #2):
  - A file naming `America/Vancouver` with start `2026-09-07T09:00:00` hands over at 09:00 Vancouver time in summer and in winter.
  - An unknown zone, a malformed zone, a missing zone, a missing start and a start with an offset each fail the load with the message.
  - The existing tests' files gain a zone and a local start. Today's naive-start refusal test is inverted: an offset is now what is refused.
  - The shipped-files test (line 149) stays unchanged.
- **AC #3 is checked by a scratch comparison, not a committed test.** Tests never pin organisation values (no Slack ids of real people in app/tests). Run once in the clone: `load_rotation_schedules()` against the website's rotation.py `who --date <Monday 12:00>` for every week from 2026-09-07 through 2028-09-04, with empty vacations and overrides, as today. Expected: 105 of 105 equal. The script and its output go in tmp/task-221.2/ and the result in the task notes.

### 5. Gates and verification

ruff and the two test files during TDD. Then `make check-import-contracts`, `check-settings-key-ownership`, `check-package-shape` and `check-test-seams` (in the clone: `uv run --no-sync` equivalents). Then, at the end, full mypy and then full pytest under `flock /tmp/sre-bot-heavy-gates.lock`, one after the other. ACs are checked one by one, with notes.

### 6. TASK-221.1 closes in this PR

Each AC checked against the text #2018 merges:

| AC | Verdict |
| --- | --- |
| #1 | Met: oncall.md:20 purpose and declare only `on_call`; :22 overrides replace, never shift, past never changes; :24 declared time off and holidays, unknown never free, substitute written only on confirmation |
| #2 | Met: organisation-content.md:58-59 both kinds, Owner column TASK-221.4, time off deleted after its period ends |
| #3 | One gap: organisation-content.md:15 "every swap live in Opsgenie" reads as if self-managed rotations had no swaps. Fixed by change 3.6. Everything else is consistent: product-scope.md:22, DRAFT-12 lines 21-23 (shifts and escalation only; its Slack commands overlap 221.4 only as a later extension), and the TASK-146 children (no purpose wording) |
| #4 | Met once #2018 is merged: the human reviews and merges it. The two "Proposed, pending human review" Changes lines then read as accepted (changes 3.5 and 3.6) |
| #5 | Met: oncall.md:20 |

`backlog task edit 221.1 --check-ac 1..5 --notes ... --status Done --final-summary ...` goes in the clone before the commit.

### 7. Size gate, blast radius, rollback

- **Size gate.** About 35 production LOC in 3 code files, plus 1 JSON file, the README, 2 ADR lines, 2 test files and 2 task files. One subsystem (the on-call capability). Passes.
- **Blast radius on merge (deploys).** @canadalogin-website-atc switches to the website's member for the current week at the first sync after deploy, within 5 minutes. A merge in the week of 2026-12-21 moves it from Melody to Sami. Cheyenne (U0ALJ25B604) and Sami (U0B532B2G10) join the rotation. `/sre rotations view canadalogin-website-atc` shows the same 12 weeks as the website's `schedule` command, without time off or swaps. Those stay website-only until 221.4, and none are recorded today (vacations [], overrides []). No other rotation file exists. Declare is untouched.
- **Rollback.** One `git revert`; the group returns to the 2-member roster at the next sync.
- **Monday window.** The website counts a week from Monday 00:00. The bot hands over at 09:00 local, the start of coverage. The website's post (13:00 UTC, 08:00 EST in winter) names the new ATC while the group still names last week's until 09:00. This is expected; 221.5 moves the post into the bot and 221.6 retires the website's.
- **User announcement** (#cl-website, EN and FR; drafted at implementation): @canadalogin-website-atc now follows the rotation in rotation.yml (all four members, same order and start), and hands over at 09:00 Eastern on Mondays in summer too. Time off and swaps still go through the website until SRE Bot takes them over. Screenshots: `/sre rotations view canadalogin-website-atc`, and the group's member list.
- **Change notice** (no action needed): rotation files must name `time_zone` (an IANA name) and `rotation_start` as local time without an offset, both required and checked at boot; handover follows local time across daylight saving (corrected 2026-12-16 after review: v1's wording said the zone was optional).

### 8. Open questions (v2: assessed at program scope, 2026-12-16)

### OQ1. Can an incident reach a product's point-of-contact rotation, and how?

Raised 2026-12-15: in products with large teams, the specialists are the points of contact for incidents in their area.

**ADRs.**
- oncall.md, as #2018 merges it, settles the paging half: a `point_of_contact` rotation "is never paged and never stands in for a product's on-call", and "incident declare invites only `on_call` schedules".
- Nothing addresses the informing half: the specialists for an incident's product joining its conversation without being paged. That is a gap, and incident-management.md already holds two partial answers:
  - **Configured groups at declare** (Declare paragraph, :40). The policy group joins only when the declarer ticks "policy help" in the modal (declare.py:108), so the declarer opts in per incident. The **Notify management group** is invited automatically to every incident in one placement (:145, tolerated "until the catalogue names the product").
  - **TASK-165.1 AC #8** moves that Notify trigger onto the product id. The product catalogue is therefore already the planned home of "groups an incident of this product invites, besides the on-call".

**Rulings and prior tasks.**
- The human ruling recorded on TASK-221 (2026-12-15) reads "Incident declare never invites a point-of-contact schedule *as on-call*". The ADR sentence is narrower than the ruling.
- TASK-221 AC #4: a CanadaLogin product incident invites nobody from the ATC rotation.
- TASK-146.3's note (2026-12-09): naming a commander from a product's on-call is decided with TASK-165.1.
- doc-15 D33: never infer people from groups; rosters hold person identities.
- doc-15 E5 (TASK-165.3): products are engaged by hand.
- No prior task decided specialists at declare.

**Upcoming tasks.**
- TASK-221.3 builds purpose and coverage hours (weekdays, in each member's zone). Its AC #2 and #6 keep the on-call invite to `on_call`.
- TASK-165.1 builds the catalogue and moves the Notify trigger.
- TASK-165.6 (E3b) scopes engagements to assets.

**Current practice (read 2026-12-16).**
- Paging and informing are separate mechanisms:
  - Rootly: "Owning a service does not page the team by itself". Workflows invite a service's Slack user groups into the channel "so subject matter experts join" without being paged ([Rootly service ownership](https://rootly.com/incident-response/service-ownership.md)).
  - FireHydrant: "Auto-add responding team" per service ([FireHydrant teams](https://docs.firehydrant.com/docs/associating-teams); the page does not say whether that pages).
  - Jira Service Management: service responders are added automatically, and the commander can search for more ([JSM responders](https://support.atlassian.com/jira-service-management-cloud/docs/add-and-manage-incident-responders/)).
  - PagerDuty: subscribers get status updates and are not paged ([PagerDuty stakeholders](https://docs.pagerduty.com/incident-management/communicate/communicate-with-stakeholders)).
- The mapping lives in a catalogue: service, then owning or responding team, then escalation or Slack group ([incident.io dynamic escalation](https://docs.incident.io/alerts/dynamic-escalation)).
- None of these vendors documents a suggest-then-confirm step; the only one found is New Relic's ML-suggested responders.
- Working hours appear only on escalation paths (incident.io's "Delay until working hours", [escalation paths](https://docs.incident.io/on-call/escalation-paths)), never on non-paged contacts.

**Options and real-life impact.**
- **(a) Keep as merged: never.**
  - Nothing to build, and nobody is reached out of hours.
  - In a large team the declarer must know that @canadalogin-website-atc exists and mention it. A website incident at 10:00 on a Tuesday may wait for someone to think of it.
- **(b) Offer per incident.** After declare, the channel shows the product's points of contact (current person, coverage hours) with an Invite button.
  - Follows the policy-help precedent: the declarer chooses each time.
  - Adds a step under stress, and no vendor practice backs it.
  - Needs TASK-165.1's product field plus one message and button.
- **(c) A product contact, invited within coverage hours (recommended).**
  - The catalogue entry lists the product's contacts besides its on-call, generalising the Notify management group.
  - A `point_of_contact` schedule listed there is invited into the conversation when declare falls within its coverage hours (TASK-221.3). Outside them, the announcement names the rotation and its next coverage without inviting anyone.
  - Never paged, never made commander, never counted as on-call.
  - The product's owners opt in once when they list the contact, instead of the declarer choosing per incident. Matches Rootly, FireHydrant and JSM, and the Notify precedent.
  - Specialists are in the channel of their product's incidents during their working hours, with no action from the declarer. They may get incidents they are not needed for, and can leave the channel.
  - TASK-221 AC #4 still holds: the ATC is listed only on the product that is the static website, if the catalogue models it as its own product or asset (TASK-165.6), and never on the CanadaLogin product.
- **(d) Auto-invite whenever, ignoring coverage hours.**
  - Pings people with no out-of-hours duty, against the ATC's own rule ("no ATC in the evenings or at weekends").

**Recommendation: (c), built with TASK-165.1, nothing in TASK-221.2 or 221.3's code.** Scope changes, all riding in this PR as text:
- oncall.md: the purpose sentence becomes "incident declare invites only `on_call` schedules as on-call; a `point_of_contact` rotation reaches an incident only as a product contact named in the product catalogue (TASK-165.1), invited into its conversation within its coverage hours and never paged", plus a Changes line.
- incident-management.md: one Changes line saying the Notify management invite generalises to catalogue product contacts.
- TASK-165.1: a CLI note and AC. Product contacts are `point_of_contact` schedule references or the existing group invite; declare invites a schedule's current people within coverage hours and names the rotation otherwise; the Notify trigger becomes one such contact. The plan of 165.1 may split it into a subtask.
- TASK-221.3: a CLI note that coverage hours are also read by TASK-165.1's product contacts, so the coverage check is a capability function (`on_duty_now`-style) and not private to the view.

### OQ2. The rotation file's time zone and start: required, or defaulted?

**ADRs.**
- configuration.md :81 (one fact, one key) and :184: a feature's IANA zone is a typed setting checked at boot. `[incident_core] time_zone` has its America/Toronto default in config/base.toml, not in code.
- No ADR covers a self-managed rotation's zone. That is a gap.
- organisation-content.md: rosters are organisation content.

**Prior decisions.**
- The language-policy ruling (2026-11-25): organisation policy that changes with jurisdiction is configuration, never code.
- product-scope.md: the app is reusable by other organisations.
- Tests never pin organisation values.
- America/Toronto in `DEFAULT_ROTATION_START` is an organisation value in code.

**Evidence from production.** The ATC file omitted `rotation_start` and silently got 1970-01-05. That is half of why the group and the website disagree 3 weeks in 4 today. A silent default is how this bug happened.

**Practice.**
- Opsgenie: a schedule time zone is "mandatory" ([Opsgenie time zones](https://support.atlassian.com/opsgenie/docs/time-constraints-and-timezones/)).
- GoAlert: `timeZone: String!` and `start` are required on a rotation ([GoAlert schema](https://raw.githubusercontent.com/target/goalert/master/graphql2/schema.graphql)).
- PagerDuty defaults a new schedule to the account's zone ([PagerDuty time zones](https://docs.pagerduty.com/account-admin/time-zone-settings)). We have no account-level zone, only a feature's.
- Grafana IRM: shifts in the schedule's zone handle DST automatically ([Grafana schedules](https://grafana.com/docs/grafana-cloud/alerting-and-irm/irm/guides/best-practices/schedules/)).
- RFC 5545 §3.3.5: a local DATE-TIME with a TZID; a time in the gap takes the offset before it ([RFC 5545](https://www.rfc-editor.org/rfc/rfc5545)).
- Python: same-tzinfo aware arithmetic is wall-clock, and ZoneInfo handles DST with no further intervention ([datetime](https://docs.python.org/3/library/datetime.html), [zoneinfo](https://docs.python.org/3/library/zoneinfo.html)). The domain fix relies on this.

**Options and real-life impact.**
- **(a) Optional zone, America/Toronto default, as v1 and AC #2 as written.**
  - A file without a zone keeps working.
  - An organisation in Halifax or Vancouver gets Toronto hand-overs silently. The org value stays in code. A missing start still means 1970.
- **(b) Zone and start required; start is local time with no offset (recommended).**
  - Every rotation states where and when its week 0 began. A missing or wrong value stops boot, naming the file, instead of naming the wrong person for months.
  - No organisation value in code: `DEFAULT_ROTATION_START` is deleted.
  - The one shipped file is rewritten in this PR, so nothing breaks. Anyone adding a rotation writes two more lines.
- **(c) An `[oncall]` default-zone setting.**
  - A new key and a settings slice for a fallback no file would use. It would also be a second zone key beside `[incident_core] time_zone`, against :81, without a consumer.

**Recommendation: (b).** For TASK-221.3: no vendor documents per-member coverage hours (they use member zones only for display and notifications). Its AC #1's per-member zone could come from the member's Slack profile `tz` instead of the file. That is noted for 221.3's planning, not decided here.

### 9. Scope changes proposed (CLI edits in this PR's clone)

- **TASK-221.2 AC #2** reworded for OQ2 (b): "A rotation file names its IANA time_zone and its rotation_start as local time, both required and validated at load (an unknown zone, a missing field or an offset start fails the load with a clear error)".
- **TASK-165.1:** the product-contacts AC and note (OQ1 (c)).
- **TASK-221.3:** the coverage-check note (OQ1 (c)) and the Slack-profile-zone note (OQ2).
- **ADR lines:** oncall.md (purpose sentence and two Changes lines: TASK-221.2, OQ1) and incident-management.md (one Changes line, OQ1).
- **Size gate.** Still well under: the additions are text only.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented 2026-12-16 on main ae5c2f62 (plan v2 approved, human: OQ1 (c), OQ2 (b)).
- AC #1: domain.py counts shifts on the local clock of start's zone (_shift_index), then checks against the shift starts as UTC instants, so whos_on and shift_windows agree. Tests: 08:59/09:00/09:01 local on winter, summer and both Mondays of each DST-change week 2026-2027; 30-minute sweeps over 15 months for Monday 09:00, Sunday 02:30 (gap) and Sunday 01:30 (repeated hour); windows meet; an instant in the rotation's own zone during the repeated hour. Before the fix, 15 of these failed (a September start handed over at 08:00 in winter).
- AC #2: RotationFile.time_zone (IANA, validated) and rotation_start (local, no offset) are required; DEFAULT_ROTATION_START deleted. Tests: Vancouver handover at 09:00 local in winter and summer; unknown, malformed or empty zone, missing zone or start, and an offset start each fail the load.
- AC #3: canadalogin-website-atc.json = rotation.yml members in order, time_zone America/Toronto, rotation_start 2026-09-07T09:00:00. Scratch comparison (/workspace/tmp/task-221.2/compare_atc.py, output compare_atc-*.txt) against the website's rotation.py pick at 12:00 Eastern every Monday 2026-09-07 to 2028-09-04, no overrides or vacations: 105 of 105 weeks the same member. Not a committed test (tests never pin real people's ids).
- ADRs: oncall.md (zone rule, Checks line, point_of_contact as product contact, accepted 2026-12-15 line, two 2026-12-16 lines), organisation-content.md (:15 gap, accepted line), incident-management.md (Notify invite becomes a product contact; Changes line). Tasks: TASK-221.1 Done, TASK-165.1 AC #9 and note, TASK-221.3 notes.
- Gates: ruff ok; lint-imports 20 kept; settings-key ownership, package shape, test seams, task references OK; full mypy 28 errors in 8 files (baseline, none in touched files); full pytest 11007 passed, 8 skipped.

2026-12-16 (human): the ATC group handle is cl-atc-website (was canadalogin-website-atc), following the cl-oncall-<role> handles of the Opsgenie mappings; renamed in this PR (rotation file cl-atc-website.json). The old group has existed since #1480 (2026-09-18, the bot's sync creates it); Slack refuses a second group with the same name, so its handle is renamed in Slack right after the deploy (it keeps its id); until then the ATC rotation's sync is skipped each 5 minutes with name_already_exists, the other rotations unaffected.

2026-12-16 review (#2020, Copilot): (1) a file's validation error now carries rotation_files/<name> as its title (boot's plugin_boot_failed names file and field); test test_a_file_that_fails_validation_is_named_in_the_error. (2) the plan's change-notice line corrected to say time_zone and rotation_start are both required.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Self-managed rotations hand over at their start's local time across daylight saving (the usergroup turned an hour late in summer); rotation files must name an IANA time_zone and a local rotation_start, checked at boot; the CanadaLogin website ATC file now has the website's four members and start, matching rotation.py for 105 of 105 weeks.
<!-- SECTION:FINAL_SUMMARY:END -->
