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
  "coverage": {"weekdays": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "17:00"},
  "announcement": {"channel": "C0123456789", "enabled": true}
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

### Handover post

`announcement` is optional: at each handover the bot posts who holds the new shift, its dates, the
member's hours when the rotation has `coverage`, and who is next, in the channel named by its Slack
id (`C…` or `G…`, never a name). A swapped shift is marked as swapped. `enabled` (default `true`)
pauses the post without removing the block. Adding or changing a post is a change to the rotation
file only; the time is the rotation's handover. The text comes from the `post.*` catalogue keys, one
line per language of the deployment's language policy.

The `oncall_handover_post` job runs every five minutes, only when some rotation has an enabled post.
It posts a shift at most once: an idempotency claim per rotation and shift lets one instance post it
and the others skip it, and a shift that started more than `[oncall] handover_post_grace_minutes` (default 30) ago
is never posted late. The bot joins a public channel it is not in; it cannot join a private one. When
Slack refuses the post (a private channel the bot was not invited to, an archived or unknown channel),
the bot posts `post.failed` once in `[oncall] failure_notice_channel`, mentioning
`failure_notice_group`, instead of leaving the fault in the logs; both are empty by default, and the
refusal is then logged at WARNING only.

### Swaps and declared time off

Swaps (rotation overrides) and declared time off are managed content (decisions/managed-content.md),
written only through `RotationAdmin` (`build_rotation_admin(services)` in an entry point's service
scope), which checks, versions and audits every change:

- A swap puts another roster member on one shift, named by the shift's local start date. A future
  shift is swapped whole; a swap of the shift in progress applies from the time it is made and is
  swapped back to the scheduled member rather than removed. The record keeps every handover of the
  shift, so who covered the part already worked never changes. A past shift never changes. The
  shift's scheduled member or a holder of `oncall.rotation.manage` may swap; the current
  substitute may cancel a future swap or hand the shift back to its scheduled member, never on to
  someone else. Kept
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
  and hours in their own zone (for example `Mon–Fri 09:00–17:00 CST`). A swapped shift is marked
  swapped, and one whose swap names someone no longer on the roster needs attention.
- `/sre rotations swap <usergroup-handle> <YYYY-MM-DD> <@person>`: Give the shift holding that day
  to another roster member; on the shift in progress, from now. Naming the scheduled member undoes the
  swap. The other party gets a direct message in their own Slack language.
- `/sre rotations timeoff add <YYYY-MM-DD> <YYYY-MM-DD>`, `timeoff list`,
  `timeoff remove <YYYY-MM-DD> <YYYY-MM-DD>`: Declare, list or remove your own time off, both days
  included.

Replies are ephemeral and in the opener's language (English or French). A refusal says why (no such
shift, the shift is over, not on the rotation); a change made meanwhile asks to try again.

### HTTP API

Under `/api/v1/oncall`, every route requires `oncall.rotation.manage`:

- `GET /rotations/{handle}/overrides`: the rotation's stored swaps.
- `PUT /rotations/{handle}/overrides/{shift}`: swap the shift starting on that local date
  (`{"substitute", "reason"}`); the response carries a strong `ETag`, and an optional `If-Match`
  answers 412 when the swap changed meanwhile.
- `DELETE /rotations/{handle}/overrides/{shift}`: cancel a future shift's swap (204).
- `GET /time-off?member=`, `POST /time-off` (201), `DELETE /time-off/{time_off_id}` (204).

A refused change is 409 with the reason, a write lost to a concurrent change 409, a stale `If-Match`
412, a missing token 401, a missing permission 403, an unknown rotation or item 404 and an invalid
body 422.

## Classification

generic

## Feature consumers

- features.incident.response

Prose consumers: `packages.oncall_sync` reads the self-managed rotations through `api.py` (its
Opsgenie schedules move onto the capability in TASK-146.2), and the coordination feature (planned,
TASK-165.3).
