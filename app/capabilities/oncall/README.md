# On-call

Who is on call for a schedule right now, and the schedule's shifts, in feature-free vocabulary.
`api.py` exposes `OnCallLookup` (`on_call_now`, `get_schedule`, `schedule_purpose`, `coverage_resumes`, `list_schedules`,
each returning an `OperationResult`), the domain types (`ScheduleReference`, `Schedule`,
`SchedulePurpose`, `Rotation`, `Shift`, `OnCallPerson`, `Account`, `Override`), the provider `get_oncall_lookup()`, the
scoped builders `build_oncall_lookup(services)` and `build_rotation_admin(services)` (swaps and declared time off), and the
synchronous config-time accessor `configured_rotations()`.

The source is chosen by `ScheduleReference.system`, never by a setting: `rotations` (self-managed
weekly rotations) and `opsgenie` (over the async Opsgenie client). An unknown system returns
`ADAPTER_NOT_FOUND`. With no Opsgenie settings the capability registers and the self-managed
source answers.

Opsgenie support ends 2027-04-05 (decisions/oncall.md): `adapters/opsgenie.py` is the only module
that imports `integrations.opsgenie`, besides the host's settings reads in `server/`.

## Self-managed rotations

A lightweight alternative to Opsgenie for non-critical uses, like tracking who merges dependency
updates this week or who answers user inquiries. Create one JSON file per rotation in
`adapters/rotation_files/` (in-code rosters are tolerated until they become managed content,
decisions/organisation-content.md):

```json
{
  "slack-usergroup-handle": "cl-atc-website",
  "slack-usergroup-name": "CanadaLogin Website ATC",
  "members": ["U01234567", {"id": "U07654321", "time_zone": "America/Edmonton"}],
  "purpose": "point_of_contact",
  "rotation_type": "weekly",
  "weeks_per_shift": 1,
  "time_zone": "America/Toronto",
  "rotation_start": "2026-09-14T09:00:00",
  "coverage": {"weekdays": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "17:00"}
}
```

`members` is a list of Slack user IDs in shift order; a member whose zone is not the rotation's is written `{"id", "time_zone"}`, with the IANA name of their city, never an offset or an abbreviation, and one person has one zone. `purpose` is required: `on_call` for a rotation that responds
to a product's incidents, or `point_of_contact` for specialists who answer questions in their area
(decisions/oncall.md). Incident declare invites people only from a schedule whose source answers
`on_call`; a `point_of_contact` rotation is never invited as on-call. Opsgenie schedules are
`on_call`. `time_zone` (an IANA name) and `rotation_start` (local time in
that zone, without a UTC offset) are required and checked at boot. The first member starts at
`rotation_start`, and each member receives `weeks_per_shift` weeks before the next member is
selected; every handover happens at `rotation_start`'s local time, in summer and in winter. `rotation_type` supports only
`weekly`. Adding, removing, or reordering members changes subsequent assignments.

`coverage` is optional: the weekdays (`mon` to `sun`) and the local `start` and `end` (start before
end) a shift covers, read in each member's own zone. Without it a shift covers every hour. Outside
coverage hours `on_call_now` answers nobody and `coverage_resumes` says when coverage starts again;
every offset comes from the zone's rules (tzdata), so a province that changes its rules needs no
code change.

Every five minutes, `packages/oncall_sync` reads the current assignment through `api.py` and
updates the Slack UserGroup named by `slack-usergroup-handle`, creating it when missing. Outside
coverage hours it keeps the group's last person (Slack cannot empty a usergroup) and logs the gap at
INFO; the group changes when the next person is first covered, at their own 09:00.

### Swaps and declared time off

Swaps (rotation overrides) and declared time off are managed content (decisions/managed-content.md),
written only through `RotationAdmin` (`build_rotation_admin(services)` in an entry point's service
scope), which checks, versions and audits every change:

- A swap puts another roster member on one shift, named by the shift's local start date. A future
  shift is swapped whole; a swap of the shift in progress applies from the time it is made and is
  swapped back to the scheduled member rather than removed. The record keeps every handover of the
  shift, so who covered the part already worked never changes. A past shift never changes. The
  shift's member, the current substitute, or a holder of `oncall.rotation.manage` may swap. Kept
  `[oncall] override_retention_days` (default 90) after the shift ends.
- Time off is a member's inclusive date range with no reason, declared by the member or a holder of
  the permission, and kept until the shift holding its last day ends. It never changes who is on
  duty; the availability conflict check reads it.
- People are stored by their Slack key (team and user id), never in an item key; only people of the
  configured Slack workspace match a roster member or act as one.

The lookup built by `build_oncall_lookup(services)` applies stored swaps only when
`[oncall] managed_overrides` is on (default off); `get_oncall_lookup()` never reads them. A store
read failure answers the computed rotation with a WARNING, and a swap naming someone no longer on
the roster is not applied: the shift is flagged `needs_attention`.

### Slack commands

- `/sre rotations` or `/sre rotations help`: List user-rotation commands.
- `/sre rotations view <usergroup-handle>`: Open the current and next 12 weeks of shifts. Each
  shift's start and end show in the reader's own time; a covered rotation adds the member's weekdays
  and hours in their own zone (for example `Mon–Fri 09:00–17:00 CST`). The commands answer in the
  opener's language (English or French).

## Classification

generic

## Feature consumers

- features.incident.response

Prose consumers: `packages.oncall_sync` reads the self-managed rotations through `api.py` (its
Opsgenie schedules move onto the capability in TASK-146.2), and the coordination feature (planned,
doc-15 E5).
