---
id: TASK-221.3.2
title: >-
  Coverage hours and member zones: on_call_now answers who is covered now with
  coverage_resumes; the rotations view shows each member's hours in their zone
  and the reader's own time
status: Done
assignee: []
created_date: '2026-12-16T15:15:00Z'
updated_date: '2026-12-16T17:12:00Z'
labels:
  - oncall
  - capabilities
dependencies:
  - TASK-221.3.1
parent_task_id: TASK-221.3
priority: medium
ordinal: 623000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
WHY. A shift covers the whole week, so the capability cannot tell that the CanadaLogin website ATC answers weekdays 09:00-17:00 in each member's own zone, and the view cannot show those hours. This slice adds optional coverage hours and per-member IANA zones to the roster, makes on_call_now mean covered now (empty in a gap) with coverage_resumes, has oncall_sync log a gap at INFO and keep its group, and shows each member's hours in their zone plus the reader's own time through Slack date tokens, with the view's strings in an EN/FR catalogue. Offsets come only from tzdata (ZoneInfo); Canadian provinces changed rules in 2026, not alike (tzdata 2026e: America/Edmonton and Yellowknife UTC-6 all year). Slice 2 of TASK-221.3 (plan v2, sections 4 and 6); G2 (i18n.md) rides in its PR. User-visible: the view and the group's switch time in a non-Toronto member's week; user announcement in #cl-website and a developer change notice.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A rotation may state coverage (weekdays, local start and end, start before end) and a member may name an IANA time zone, defaulting to the rotation's; both are validated at load naming the file, and a person given two different zones is refused
- [x] #2 on_call_now is empty outside coverage hours and coverage_resumes names when coverage starts again, across shifts and daylight saving; coverage_resumes is None while covered, for a rotation without coverage, and from Opsgenie without a call; service and fake alike
- [x] #3 oncall_sync logs INFO outside_coverage with resumes_at and writes nothing in a gap; an empty answer with no resume time keeps today's WARNING no_slack_user_on_call, and a failed lookup today's ERROR oncall_sync_user_rotation_lookup_failed
- [x] #4 /sre rotations view shows each shift's start and end as Slack date tokens, which each reader sees in their own time, and its covered weekdays and hours as text in the member's zone with its abbreviation; offsets only from ZoneInfo, tests derive from it
- [x] #5 The view's strings, weekday names included, and the two command descriptions (description_key) come from the capability's EN/FR catalogue in the opener's language (LanguagePolicy.reply_languages); decisions/i18n.md records the rule for times shown to a reader (G2)
- [x] #6 Gates: ruff, targeted tests, make checks, mypy (no new errors in touched files), full pytest
- [x] #7 decisions/oncall.md's Migration no longer tolerates a self-managed on_call_now without coverage hours, member zones or coverage_resumes
- [x] #8 The view gives each shift its own section block (Slack's section text holds at most 3000 characters), so TASK-221.4.2's mark sits on the shift's own row
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Approved 2026-12-16 (human, H137, TASK-221.3 plan v2). Branch task-221.3.2-coverage-hours from main after TASK-221.3.1 merges. Full plan, program-scope assessment and test list: TASK-221.3 plan (sections 3, 4, 6 and 7 G2).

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
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-16 implementation decisions (human, H144; assessment in Lane A tmp/task-221.3.2/decisions.md): E2 coverage_resumes is a time only in a gap, None while covered, without coverage and from Opsgenie (no call), NOT_FOUND for an unknown rotation, windows include their start and exclude their end; E3 one section block per shift, the hours line under the shift's tokens, abbreviation from the shift's first covered day, tokens for that window only, fallback in the member's zone; E4 weekday names in the capability catalogue (time.weekday_short.1-7, time.weekday_range), the file names days mon..sun mapped to ISO numbers; E5 a person given two different zones is refused at load; E6 levels kept (INFO gap, WARNING nobody, ERROR failed lookup), AC #3 reworded; E7 LanguagePolicy.reply_languages through registrar.service_scopes, description_key for the two commands; E8 FR written by the agent, 24-hour HH:MM as the postmortem catalogue, OQLF day abbreviations. E1 (when the reader token shows) pending a common-practice check.

2026-12-16 progress (clone /home/vscode/clones/oc22132-163558, uncommitted): domain Coverage, Rotation.coverage and member_zones, member_zone, on_duty, coverage_resumes (candidates: each zone's local start per day and each handover, over one cycle and a week), coverage_window (first whole covered day of a shift); rotation file coverage (mon..sun, local HH:MM, start before end, no repeated day) and member objects {id, time_zone}, one zone per person; RotationsSource on_call_now answers on_duty, coverage_resumes; OnCallLookup, ScheduleSource, service, Opsgenie (None, no request) and the fake (seeded resumes); oncall_sync logs INFO outside_coverage with resumes_at, WARNING no_slack_user_on_call when no resume time, ERROR lookup_failed when coverage_resumes fails; cl-atc-website.json coverage mon-fri 09:00-17:00 and U0ALJ25B604 America/Yellowknife. Targeted: 268 passed (oncall unit and integration, oncall_sync), ruff clean. Remaining: the view and catalogue (E1 open), README, oncall.md Migration and Changes, i18n.md G2, gates.

2026-12-16 E1 (human, H145, after a check of common Slack-app practice: instants in the reader's zone through date tokens, as Slack's timestamps and PagerDuty's schedules; a person's working hours in their own zone, as Slack's profile local time and work-hours field; their-time-beside-your-time is the least common): the view keeps the shift's start and end as date tokens and writes the member's covered weekdays and hours as text in their zone with its abbreviation, no extra reader tokens; AC #4 and G2 reworded; plan v2 Q4's reader-token window dropped, can be improved later.

Gates on 7327b82d: ruff check and format clean; lint-imports 20 kept; settings ownership, package shape, test seams, task references, fake coverage, content schemas OK; mypy 28 errors in 8 files (baseline, none in touched files; one new error in domain.py fixed before the rerun); full pytest 11170 passed, 8 skipped. Targeted: 1386 passed over the 97 files touching on-call, i18n resources or incident scopes.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Rotation files may state coverage hours (weekdays, local start and end) and a member's IANA zone (one per person). on_call_now answers who is covered now in each member's zone; coverage_resumes names when a gap ends (None while covered, without coverage, and from Opsgenie without a request). oncall_sync logs a gap at INFO and keeps its group. /sre rotations view gives each shift its own section, keeps the start and end as date tokens and writes the member's hours in their own zone, in the opener's language from the capability's EN/FR catalogue. The CanadaLogin website ATC covers weekdays 09:00-17:00 with one member in America/Yellowknife. decisions/i18n.md records the rule for times shown to a reader; oncall.md's Migration line is closed.
<!-- SECTION:FINAL_SUMMARY:END -->
