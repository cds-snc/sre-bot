# Legacy surface inventory

This inventory is the external compatibility contract of the legacy bot: every
user-facing surface of `app/modules/`, plus the Slack commands registered on
the Slack provider, by `register_slack_commands` hookimpls under `app/packages/`
and by the hand-written `_register_legacy_slack_commands` step in
`server/lifespan.py` for `modules/sre` and `modules/dev`.
It is step 1 (Inventory) of the per-surface recipe in `decisions/migration.md`,
and it is recorded before any module is rebuilt. Other teams depend on these
command names, ids on posted messages and URLs. Command names and ids on posted
messages stay working; modal-internal ids may take the plugin prefix at rebuild
(`decisions/transport-slack.md`).

Each surface is assigned to a target by what it does, not by the module that
holds it today. `modules/sre` and `modules/aws` are grab-bags, so their
surfaces go to different targets. Incident surfaces go to `app/features/incident/`
through TASK-145, which rebuilds the legacy incident module surface by surface
(TASK-145 replaced TASK-38).

Conventions:

- Paths are relative to `app/`.
- Slash commands register as `/{COMMAND_PREFIX}<name>`. `COMMAND_PREFIX` comes
  from the Slack transport settings and is empty in production.
- "Pinned by" names the test that pins the surface through its transport
  boundary. "not yet" names the follow-up task that adds the pin.

## Hard-coded slash commands

Each of these is registered by a module's `register(bot)`. `server/lifespan.py`
calls every such function from `_register_legacy_handlers()`. The
`legacy_handler_harness` fixture applies that same function to a real Bolt app,
and `test_legacy_handler_registration_surface.py` pins the exact set of commands,
actions, views and events it registers.

| Surface | Defined at | Registration | Target | Rebuild ticket | Pinned by |
| --- | --- | --- | --- | --- | --- |
| `/aws` (subcommands `health`, `users`, `groups`, `lambdas`, `help`) | `modules/aws/aws.py:55` | hard-coded `register(bot)` | `app/features/`: one feature per business concern (account health, Identity Center users/groups, Lambda inventory); TASK-88 sets the boundaries | TASK-88 | not yet — TASK-36.1.3 |
| `/talent-role` | `modules/role/role.py:37` | hard-coded `register(bot)` | `app/features/talent/` | TASK-39 | not yet — TASK-36.1.3 |
| `/secret` | `modules/secret/secret.py:24` | hard-coded `register(bot)` | `app/features/secret/` | TASK-39 | not yet — TASK-36.1.3 |
| `/atip` | `modules/atip/atip.py:39` | hard-coded `register(bot)` | `app/features/atip/` | TASK-39 | not yet — TASK-36.1.3 |
| `/aiprp` (French alias of `/atip`, same handler) | `modules/atip/atip.py:40` | hard-coded `register(bot)` | `app/features/atip/` | TASK-39 | not yet — TASK-36.1.3 |

## Interactions (actions, views, events)

All of these are registered inside a module's `register(bot)`, which
`_register_legacy_handlers()` calls.

| Surface | Defined at | Registration | Target | Rebuild ticket | Pinned by |
| --- | --- | --- | --- | --- | --- |
| action `add_folder_metadata` | `modules/incident/incident_helper.py:150` | hard-coded `register(bot)` | retired: the product's on-call schedule reference moves to the bot's own product list (the Slack editor is deleted with `modules/incident`) | TASK-165.1 and TASK-146.3; deleted by TASK-145.13 | `test_incident_folder_metadata_surface.py` `-k legacy_only_add_metadata` |
| action `view_folder_metadata` | `modules/incident/incident_helper.py:151` | hard-coded `register(bot)` | retired: as `add_folder_metadata` | TASK-165.1 and TASK-146.3; deleted by TASK-145.13 | `test_incident_folder_metadata_surface.py` `-k legacy_only_manage_metadata` |
| view `view_folder_metadata_modal` | `modules/incident/incident_helper.py:152` | hard-coded `register(bot)` | retired: as `add_folder_metadata` | TASK-165.1 and TASK-146.3; deleted by TASK-145.13 | `test_incident_folder_metadata_surface.py` `-k legacy_only_returning` |
| view `add_metadata_view` | `modules/incident/incident_helper.py:153` | hard-coded `register(bot)` | retired: as `add_folder_metadata` | TASK-165.1 and TASK-146.3; deleted by TASK-145.13 | `test_incident_folder_metadata_surface.py` `-k legacy_only_add_metadata` |
| action `delete_folder_metadata` | `modules/incident/incident_helper.py:154` | hard-coded `register(bot)` | retired: as `add_folder_metadata` | TASK-165.1 and TASK-146.3; deleted by TASK-145.13 | `test_incident_folder_metadata_surface.py` `-k legacy_only_delete_metadata` |
| view `view_save_event` | `modules/incident/incident_helper.py:156` | hard-coded `register(bot)` | `app/features/incident/postmortem/` | TASK-145.10 | `test_incident_retro_schedule_surface.py` `-k submitting` (modal opened by `/sre incident schedule`; ids read from the view) |
| action `confirm_click` | `modules/incident/incident_helper.py:157` | hard-coded `register(bot)` | `app/features/incident/postmortem/` | TASK-145.10 | `test_incident_retro_schedule_surface.py` `-k confirm_click` |
| action `user_select_action` | `modules/incident/incident_helper.py:158` | hard-coded `register(bot)` | `app/features/incident/postmortem/` | TASK-145.10 | `test_incident_retro_schedule_surface.py` `-k "selecting or clearing"` |
| action `archive_channel`: the `ignore` and `schedule_retro` buttons (the `archive` value is `incident.response.archive`'s, below) | `modules/incident/incident_helper.py:145` | hard-coded `register(bot)` | `app/features/incident/response/` (`ignore`, TASK-145.9.2); `incident/postmortem/` (`schedule_retro`, TASK-145.10) | TASK-145.9.2, TASK-145.10 | `test_incident_channel_archive_surface.py` |
| event `reaction_added` (floppy-disk matcher) | `modules/incident/incident_helper.py:160` | hard-coded `register(bot)` | `app/features/incident/response/` (timeline capture) | TASK-145.9 | `test_incident_conversation_reaction_surface.py` `-k "floppy_disk_reaction or floppy_disk_reactions"` |
| event `reaction_removed` (floppy-disk matcher) | `modules/incident/incident_helper.py:161` | hard-coded `register(bot)` | `app/features/incident/response/` (timeline capture) | TASK-145.9 | `test_incident_conversation_reaction_surface.py` `-k "floppy_disk_removal or outside_an_incident"` |
| event `reaction_added` (ack-only fallback) | `modules/incident/incident_helper.py:162` | hard-coded `register(bot)` | `app/features/incident/response/` (timeline capture) | TASK-145.9 | `test_incident_conversation_reaction_surface.py` `-k other_reaction` |
| event `reaction_removed` (ack-only fallback) | `modules/incident/incident_helper.py:163` | hard-coded `register(bot)` | `app/features/incident/response/` (timeline capture) | TASK-145.9 | `test_incident_conversation_reaction_surface.py` `-k other_reaction` |
| view `create_webhooks_view` | `modules/sre/webhook_helper.py:26` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37.6.2 | `test_webhook_admin_surface.py` `-k webhook_admin_create`; behaviour the rebuild ends: `-k legacy_only_webhook_admin` |
| action `toggle_webhook` | `modules/sre/webhook_helper.py:27` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37.6.2 | `test_webhook_admin_surface.py` `-k webhook_admin_toggle` |
| action `reveal_webhook` | `modules/sre/webhook_helper.py:28` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37.6.2 | `test_webhook_admin_surface.py` `-k webhook_admin_reveal` |
| action `next_page` | `modules/sre/webhook_helper.py:29` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37.6.2 | `test_webhook_admin_surface.py` `-k webhook_admin_paging` |
| action `channel` (ack only) | `modules/sre/webhook_helper.py:30` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37.6.2 | `test_webhook_admin_surface.py` `-k webhook_admin_form_channel` |
| action `hook_type` (ack only) | `modules/sre/webhook_helper.py:31` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37.6.2 | `test_webhook_admin_surface.py` `-k legacy_only_webhook_admin_form_type` |
| view `create_webhooks_view` | `modules/sre/webhook_helper.py:26` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37 (cutover TASK-37.4) | not yet — TASK-36.1.4 |
| action `toggle_webhook` | `modules/sre/webhook_helper.py:27` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37 (cutover TASK-37.4) | not yet — TASK-36.1.4 |
| action `reveal_webhook` | `modules/sre/webhook_helper.py:28` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37 (cutover TASK-37.4) | not yet — TASK-36.1.4 |
| action `next_page` | `modules/sre/webhook_helper.py:29` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37 (cutover TASK-37.4) | not yet — TASK-36.1.4 |
| action `channel` (ack only) | `modules/sre/webhook_helper.py:30` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37 (cutover TASK-37.4) | not yet — TASK-36.1.4 |
| action `hook_type` (ack only) | `modules/sre/webhook_helper.py:31` | hard-coded `register(bot)` | `app/capabilities/webhooks/` (admin surface) | TASK-37 (cutover TASK-37.4) | not yet — TASK-36.1.4 |
| view `aws_health_view` | `modules/aws/aws.py:56` | hard-coded `register(bot)` | `app/features/` account-health feature (boundary set by TASK-88) | TASK-88 | not yet — TASK-36.1.3 |
| view `role_view` | `modules/role/role.py:38` | hard-coded `register(bot)` | `app/features/talent/` | TASK-39 | not yet — TASK-36.1.3 |
| action `role_change_locale` | `modules/role/role.py:39` | hard-coded `register(bot)` | `app/features/talent/` | TASK-39 | not yet — TASK-36.1.3 |
| action `secret_change_locale` | `modules/secret/secret.py:25` | hard-coded `register(bot)` | `app/features/secret/` | TASK-39 | not yet — TASK-36.1.3 |
| view `secret_view` | `modules/secret/secret.py:26` | hard-coded `register(bot)` | `app/features/secret/` | TASK-39 | not yet — TASK-36.1.3 |
| action `ati_search_width` | `modules/atip/atip.py:41` | hard-coded `register(bot)` | `app/features/atip/` | TASK-39 | not yet — TASK-36.1.3 |
| view `atip_view` | `modules/atip/atip.py:42` | hard-coded `register(bot)` | `app/features/atip/` | TASK-39 | not yet — TASK-36.1.3 |
| action `atip_change_locale` | `modules/atip/atip.py:43` | hard-coded `register(bot)` | `app/features/atip/` | TASK-39 | not yet — TASK-36.1.3 |

Totals: 18 actions, 11 views and no event, 29 interactions in all.

## Webhook route

| Surface | Defined at | Registration | Target | Rebuild ticket | Pinned by |
| --- | --- | --- | --- | --- | --- |
| `POST /hook/{webhook_id}`, served at both `/hook/...` and `/api/v1/hook/...` | `api/v1/routes/webhooks.py:41` (mounted in `api/v1/router.py`) | FastAPI route | `app/capabilities/webhooks/` | TASK-37 (cutover TASK-37.4); app/api/ removal TASK-53 | `test_webhook_route_lookup_surface.py`, `test_webhook_route_payload_surface.py` and `test_webhook_route_aws_sns_surface.py`; behaviour the rebuild ends: `-k legacy_only_webhook` |

## Scheduled job entry points

| Surface | Defined at | Registration | Target | Rebuild ticket | Pinned by |
| --- | --- | --- | --- | --- | --- |
| `provision_aws_identity_center` (every 2h, Tier-2 lease; calls `modules.aws.identity_center.synchronize`) | `jobs/scheduled_tasks.py:148-153` (entry point `:248`) | scheduler registry (`init`) | `app/features/` Identity Center provisioning feature (boundary set by TASK-88) | TASK-88; job strangle TASK-65; runtime TASK-52 | `test_aws_identity_center_provision_job_run.py` |
| `notify_stale_incident_channels` (daily 16:00, Tier-2 lease; `modules.incident`) | `jobs/scheduled_tasks.py:155-163` (entry point `:174`) | scheduler registry (`init`) | `app/features/incident/` | TASK-145.9; job strangle TASK-65; runtime TASK-52 | `test_incident_stale_channel_job_run.py` |
| `spending.execute_spending_data_update_job` (daily 00:00, Tier-2 lease; `modules.aws.spending`) | `jobs/scheduled_tasks.py:164-169` (entry point `modules/aws/spending.py:256`) | scheduler registry (`init`) | `app/features/` spending-report feature (boundary set by TASK-88) | TASK-88; job strangle TASK-65; runtime TASK-52 | `test_aws_spending_data_update_job_run.py` |
| `access_sync_reconciliation` (daily, settings-driven) | `packages/access/sync/__init__.py:85` (entry point `:48`) | plugin job (`register_background_jobs` hookimpl) | `app/features/access/` (sync) | TASK-124.1; runtime TASK-52 | `test_access_sync_reconciliation_job_run.py` |
| `oncall_sync` (interval) | `packages/oncall_sync/__init__.py:42` (entry point `:27`) | plugin job (`register_background_jobs` hookimpl) | per TASK-146 re-cut | TASK-146.2; runtime TASK-52 | `test_oncall_sync_job_run.py` |

The runtime in `jobs/scheduled_tasks.py` also registers the host-owned Tier-1
jobs `scheduler_heartbeat` and `integration_healthchecks` through the same registry. Neither is a module
surface, and TASK-52 moves both to `app/server/scheduler/`. The plugin job
`incident_legacy_upgrade` (`features/incident/response/plugin.py`, deleted by
TASK-145.13) has its own tests and is out of scope here.

## Provider-registered Slack commands

Each `register_slack_commands` hookimpl, and each module that
`_register_legacy_slack_commands` calls, delegates to a package-local
`register_commands(provider)`. When
the `/sre` root is called with no subcommand, or with `help`, the provider
generates the help text.

| Surface | Defined at | Registration | Target | Rebuild ticket | Pinned by |
| --- | --- | --- | --- | --- | --- |
| `/sre` root; `/sre version`, `/sre incident` (legacy mode), `/sre webhooks` (legacy mode) | `modules/sre/__init__.py:7` → `modules/sre/platforms/slack.py:183` | hard-coded `_register_legacy_slack_commands` | split: `version` → `app/server/` (system info, like `GET /version`); `incident` → `app/features/incident/`; `webhooks` → `app/capabilities/webhooks/` (admin surface) | `version` TASK-40; `incident` TASK-145; `webhooks` TASK-37.6.2 | `test_slack_command_registration_surface.py` `-k "sre_ or registered_once or prefix or tree"`; `/sre webhooks`: `test_webhook_admin_surface.py` |
| `/sre dev` with `google`, `slack`, `stale`, `incident` (dev environment only; `load-incidents` and `add-incident` retired with the legacy declare, TASK-145.7.10.1 kind (d)) | `modules/dev/__init__.py:11` → `modules/dev/platforms/slack.py:291` | hard-coded `_register_legacy_slack_commands` | delete: dev-environment test commands with no production users (TASK-40 records the drop) | TASK-40 | `test_slack_command_registration_surface.py` `-k dev_` |
| `/rant` (root command, no parent) | `packages/rant/__init__.py:9` → `packages/rant/platforms/slack.py:19` | hookimpl | `app/features/rant/` | TASK-124.3 | `test_slack_command_registration_surface.py` `-k rant` |
| `/sre rotations`; `/sre rotations view <usergroup_handle>` | `capabilities/oncall/plugin.py:25` → `capabilities/oncall/entrypoints/slack.py:25` | hookimpl | `app/capabilities/oncall/` (rebuilt; `packages/user_rotations` deleted) | TASK-146.1.2 | `test_slack_command_registration_surface.py` `-k rotations` |
| `/sre access` (parent, shared by the access subpackages); `/sre access sync`; `sync user <user_email> <platform> [--dry-run]`; `sync platform <platform> [--dry-run]`; `sync status <job_id>` | `packages/access/sync/__init__.py:26` → `packages/access/sync/interactions/slack.py:38` | hookimpl | `app/features/access/` (sync) | TASK-124.1 | `test_slack_command_registration_surface.py` `-k access_sync` |
| `/sre incident draft [--limit]` | `features/incident/scribe/__init__.py:19` → `features/incident/scribe/entrypoints/slack.py:79` | hookimpl | `app/features/incident/` (scribe) | TASK-124.5 | `test_slack_command_registration_surface.py` `-k incident_draft` |
| `/sre incident summarize [--since] [--limit]` | `features/incident/scribe/__init__.py:19` → `features/incident/scribe/entrypoints/slack.py:98` | hookimpl | `app/features/incident/` (scribe) | TASK-124.5 | `test_slack_command_registration_surface.py` `-k incident_summarize` |
| `/sre incident status update <status>`; `/sre incident status` and `status show` (help); a bare `status <status>` (pointer to `status update`, the form retired after 2025-11-01, TASK-145.8.4 named change (c)); the channel notice in the instance languages (TASK-145.8.9 named change (b)) | `features/incident/response/plugin.py` → `features/incident/response/entrypoints/slack.py` | hookimpl | `app/features/incident/` (response) | TASK-145.8.4 (pointer deleted by TASK-145.13) | `test_incident_status_command_surface.py`; `test_slack_command_registration_surface.py` `-k registered_command_tree_is_unchanged` |
| `/sre incident roles manage` and its modal (callback `incident.response.roles`); `/sre incident roles` and `roles show` (help; the `roles show` stub is retired, TASK-145.8.5.1 named change (d)); each role announcement in the instance languages (TASK-145.8.9 named change (b)) | `features/incident/response/plugin.py` → `features/incident/response/entrypoints/slack_roles.py` | hookimpl | `app/features/incident/` (response) | TASK-145.8.5.1 (the legacy roles read bridge deleted by TASK-145.13) | `test_incident_roles_surface.py`; `test_slack_command_registration_surface.py` `-k registered_command_tree_is_unchanged` |
| `/sre incident show` and its update modal (Update buttons `incident.response.update_field.open`, field modal callback `incident.response.update_field`; the legacy action `update_incident_field` and view `update_field_modal` are deleted): the five roles, links, severity, status, security flag and times; a field change writes the record first (status through `change_status`), then a notice in English and French (TASK-145.8.3 named changes N1-N14: the Retro Link dropped, one date-and-time picker, record first) | `features/incident/response/plugin.py` → `features/incident/response/entrypoints/slack_show.py` | hookimpl | `app/features/incident/` (response) | TASK-145.8.3 | `test_incident_field_update_surface.py`; `test_slack_command_registration_surface.py` `-k registered_command_tree_is_unchanged` |
| `/incident`, the declare form (callback `incident.response.declare`), its locale button (`incident.response.locale`, legacy alias `incident_change_locale`) and the alert buttons (`incident.response.alert_buttons`, legacy alias `handle_incident_action_buttons`: `call-incident`, `ignore-incident`; the legacy `/incident`, `incident_view` and button registrations are deleted, and the legacy declare modules with them, TASK-145.7.10.1): the record first with the declarer as commander, SEV0 offered, shared posts in the instance languages, the list row keyed on the incident id with the configured initial status, ignore claimed once per message (TASK-145.7.10 named changes N1-N16); new alerts posted under the new id (TASK-145.7.11 named change N1, kind (b)) | `features/incident/response/plugin.py` → `features/incident/response/entrypoints/slack_declare.py` | hookimpl (host root command `/incident`) | `app/features/incident/` (response) | TASK-145.7.10 (the legacy aliases removed by TASK-145.13) | `test_incident_declare_surface.py`; `test_slack_command_registration_surface.py` `-k registered_command_tree_is_unchanged` |
| `/sre incident status-update` | `features/incident/comms/__init__.py:19` → `features/incident/comms/entrypoints/slack.py:124` | hookimpl | `app/features/incident/` (comms) | TASK-145.4 | `test_slack_command_registration_surface.py` `-k registered_command_tree_is_unchanged` |
| `/sre incident close`; the stale notice's `archive` button (attachment `archive_channel`, value `archive`, registered as `incident.response.archive` with the value-scoped alias, decisions/transport-slack.md): close the incident, archive its channel, one `incident_channel_archived` event (TASK-145.8.5.3 named changes: (a) one event per archive and none on a refusal; (b) refusal by record, a failed join never blocks the record, minimal event payload, bilingual button texts; TASK-145.8.9 named change (b): the command's status and archived notices in the instance languages) | `features/incident/response/plugin.py` → `features/incident/response/entrypoints/slack_archive.py` | hookimpl | `app/features/incident/` (response) | TASK-145.8.5.3 (the alias removed by TASK-145.13) | `test_incident_close_command_surface.py`; `test_incident_channel_archive_surface.py` `-k archive` |
| events `reaction_added` and `reaction_removed` (floppy disk; any other emoji is only acknowledged): the incident and its report found by record, the timeline record written or removed first, then the report's timeline, once per delivery (a claim on the event id); one private notice in the instance languages when it did not complete (TASK-145.9.2 named changes N1-N3, N10, N11) | `features/incident/response/plugin.py` → `features/incident/response/entrypoints/slack_capture.py` | hookimpl | `app/features/incident/` (response) | TASK-145.9.2.3 | `test_incident_conversation_reaction_surface.py` |
| `/sre incident updates` (any action): bilingual pointer to `/sre incident status-update`, no modal and no store access | `modules/incident/incident_helper.py:406` (resource key at `:193`), reached through the legacy `/sre incident` dispatcher | hard-coded `_register_legacy_slack_commands` | delete with the legacy `/sre incident` dispatcher (TASK-145.13 removes it; the pointer goes with it) | TASK-145.13 | `test_incident_updates_command_surface.py` `-k incident_updates` |
| `/sre incident create`, `create new`, `create resources` (retired, TASK-145.8.6 named changes (d): 90-day usage resources 0, new 1, bare 3): the dispatcher's unknown-command reply, nothing written; `help` and `aide` no longer list `create` | `modules/incident/incident_helper.py` (`get_incident_actions`, no `create` key), reached through the legacy `/sre incident` dispatcher | hard-coded `_register_legacy_slack_commands` | retired, no target | TASK-145.8.6 (pin deleted by TASK-145.13) | `test_incident_create_retired_surface.py` |
| `/sre geolocate <ip_address>` | `packages/geolocate/__init__.py:14` → `packages/geolocate/platforms/slack.py:20` | hookimpl | `app/features/geolocate/` | TASK-124.6 | `test_slack_command_registration_surface.py` `-k geolocate` |

## Other `app/api/` routes

These routes are not owned by a module. They are listed because TASK-53
expects this inventory to cover every route under `app/api/`.

| Surface | Defined at | Registration | Target | Rebuild ticket | Pinned by |
| --- | --- | --- | --- | --- | --- |
| `GET /geolocate/{ip}` (legacy router, no prefix) | `api/v1/routes/geolocate.py:13` | FastAPI route | `app/features/geolocate/` | TASK-53 (feature move TASK-124.6) | existing route tests: `tests/api/v1/test_geolocate.py`, `tests/integration/api/v1/test_geolocate_routes.py` |
| `GET /version` | `api/routes/system.py:12` | FastAPI route | `app/server/` | TASK-53 | existing route test: `tests/api/routes/test_system.py` |
| `GET /health` | `api/routes/system.py:20` | FastAPI route | `app/server/` | TASK-53 | existing route test: `tests/api/routes/test_system.py` |
| `GET /` (landing page) | `api/routes/landing.py:441` | FastAPI route | `app/server/` | TASK-53 | existing route test: `tests/api/routes/test_landing.py` |

## Running this suite

Run the full suite:

```bash
cd app && uv run pytest tests/integration/legacy_surface -v
```

To check one surface before or after its cutover, select its tests with the
`-k` keyword from its "Pinned by" column:

```bash
cd app && uv run pytest tests/integration/legacy_surface -v -k <keyword>
```

For a surface's cutover PR, run the full suite immediately before the PR and
again immediately after it. This is the "smoke tests stay green" check in step
4 (Cut over) of the per-surface recipe in `decisions/migration.md`. If the
suite fails after the cutover, the surface's external behaviour has changed.
