---
id: TASK-145.10.4
title: >-
  M3 Cut over the schedule flow to incident.postmortem and delete the legacy
  retro scheduling
status: Done
assignee: []
created_date: '2026-11-20T22:04:00Z'
updated_date: '2026-12-09T14:50:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.10.3
parent_task_id: TASK-145.10
priority: medium
ordinal: 535000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack M layer M3, the production-changing cutover. plugin.py, entrypoints/slack.py, entry point incident.postmortem (features.incident.postmortem.plugin) and contract (m), requirements (slack.tenant, google_workspace.tenant, incident_postmortem.calendar_id), enablement keys (ci off), ids under incident.postmortem.*, the nudge button claimed through the value-scoped alias (archive_channel scoped to schedule_retro). Deletes modules/incident/schedule_retro.py, its three registrations, the incident_helper schedule branch and the archive_channel_action schedule_retro branch. Named changes NC1-NC10 listed in the PR body with kinds (NC9 = availability model, kind (b); pins test_incident_retro_schedule_surface.py:159 and :175 edited citing the ruling). Waits on PR #1867 merged (i18n rule). Human before merge: INCIDENT_POSTMORTEM__CALENDAR_ID non-empty in production; no Sentinel query reads the schedule-button event. ADR: incident-management.md Postmortem availability paragraph. Branch stack-m/145.10.4-cutover.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 TASK-145.10.4.1 (M3a, dark) is merged
- [x] #2 TASK-145.10.4.2 (M3b, the cutover) is merged
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Full plan, 2026-12-07, against main 9e3d6968 (M1 #1884, M2a #1885, M2b #1888 and the task-id guard #1926 merged). Branch stack-m/task-145.10.4-cutover, a new Stack M from main (dark-layer ruling 3, human 2026-12-01). Supersedes the outline. Revised the same day after a program-scope reassessment (section 10). Awaiting approval: OQ1 and the M3a/M3b split (section 2).

## 0. What this layer does
incident.postmortem becomes a registered plugin and takes over `/sre incident schedule [retro]`, the schedule view and the stale notice's schedule button from modules/incident/schedule_retro.py; the legacy retro flow, its listeners and the legacy calendar, holiday and slot-search code are deleted with their last caller (AC #6). `incident show` shows the meeting link (TASK-145.10 AC #7). The stale notice shows the schedule button only while incident.postmortem is enabled (AC #8). Delivered as two layers (section 2): M3a dark, M3b the production cutover, the only production change in Stack M so far; one git revert of M3b restores the legacy flow.

## 1. Grounding (path:line on main 9e3d6968)
Legacy, deleted:
- modules/incident/schedule_retro.py (385 lines): schedule_event :22, open_incident_retro_modal :63, generate_retro_options_view :97, generate_retro_saving_view :176, handle_schedule_retro_submit :237, save_retro_event :309 (insert_event :334), confirm_click :346, get_users_emails_from_selected_options :355, incident_selected_users_updated :364.
- modules/incident/incident_helper.py: import :21; registrations :133 view_save_event, :134 confirm_click, :135 user_select_action, :136 archive_channel (OQ3), :137-138 the bridge `bot.action(SCHEDULE_POSTMORTEM_ACTION_ID)` with TODO(TASK-145.10.4) (AC #7); the "schedule" subcommand :147 and handle_schedule :234-250. The static help lines :54/:66/:97/:109 stay, as `close`'s did after its cutover (TASK-145.8.5.3); TASK-145.13 deletes the static help.
- modules/incident/incident_conversation.py: import of schedule_retro :7, get_incident_document_id :46 (only caller schedule_retro.py:75), archive_channel_action :77-96 (its only remaining branch is schedule_retro :92-96, Sentinel at :96; OQ3). is_incident_channel :12 still has a caller on main, modules/dev/incident.py:15, which #1935 (18.L11.1) deletes: whichever of #1935 and this PR merges second deletes is_incident_channel and then the whole file (no other symbol left).
- features/incident/core/adapters/google_calendar.py: generate_unique_id :51, get_freebusy :66, insert_event :91 and the docstring lines :13-15 that describe them. schedule_retro is their last production caller. The M2a adapters (:164 onward) stay.
- features/incident/postmortem/domain.py :282 to the end of the file: the legacy block marked TODO(TASK-145.10.4) (find_first_available_slot :287, get_utc_hour :332, identify_unavailable_users :360, the get_federal_holidays import :25).
- features/incident/postmortem/adapters/public_holidays.py (39 lines, get_federal_holidays :17).
- Tests deleted: tests/modules/incident/test_schedule_retro.py (whole file); tests/modules/incident/test_incident_conversation.py: test_archive_channel_action_schedule_incident :254 and the get_incident_document_id tests :183-243; tests/unit/features/incident/core/test_incident_core_calendar_adapter.py (all 12 tests are legacy: whole file); tests/unit/features/incident/postmortem/test_incident_postmortem_slot_search.py (all 23 tests legacy: whole file); tests/integration/features/incident/postmortem/test_incident_postmortem_public_holidays_fetch.py (whole file).
- Strict seam baseline entries removed: bin/baselines/test_seams_strict.txt :37, :38 (calendar adapter test), :42 (slot search test). test_seams_legacy.txt has none.

New, wired:
- postmortem/ (M2b, dark): service/schedule.py prepare_schedule :150, preview :171, schedule :195 (outcomes BOOKED, RECREATED, ALREADY_SCHEDULED, NO_SLOT; HOLIDAYS_UNAVAILABLE as NO_SLOT); entrypoints/slack_views.py ids :29-35 (callback incident.postmortem.schedule; actions incident.postmortem.schedule.required/.optional/.start_after), builders :49/:95/:100/:142, view_metadata/read_metadata :38/:43; entrypoints/texts.py register_catalogue :26 (TODO :29); providers.py :25-59; settings.py calendar_id :29 (env-only, default "").
- Precedent: response/plugin.py register_requirements :37-48, register_slack_commands :62, register_i18n_resources :78-95; response/entrypoints/slack_archive.py register_command :59, register_block_action :69, register_attachment_action with legacy_callback_values :70 (LEGACY_ARCHIVE_VALUES :42); contracts/slack/registrar.py :32/:68/:91/:126.
- Nudge: response/entrypoints/slack_nudge.py stale_notice :68, the schedule button :81 (SCHEDULE_POSTMORTEM_ACTION_ID, value schedule_retro), run_stale_nudge :54 (resolves services from a scope :56-59).
- Show: response/entrypoints/slack_show_views.py build_show_view :90 (links :100-103), slack_show.py :330-340 (report_link, call_link). The record has postmortem_meeting: PostmortemMeetingReference | None (core/domain.py :348) with url (ResourceReference :202), written by schedule.py _write_reference :339.
- Plugins: pyproject.toml entry points :44-52 (no incident.postmortem), contract (m) protected_modules :91-119 (response :104); config/base.toml [plugins.incident_response] :346-349; ci.toml :11-14; server/plugins/requirements.py: WORKPLACE_SETTINGS :37-38, other keys resolved through a built slice (:70-79); host_configuration.py builds get_canada_holidays_settings :245 and get_incident_postmortem_settings :253 at boot, so `incident_postmortem.calendar_id` and `canada_holidays.tenant` resolve without a new mapping (assumption A1). Boot test tests/integration/server/test_server_plugins_enablement_boot.py :103-106 (entry points == contract (m)).
- Host values reach features through the service registry: server/services.py CORE_SERVICES :74-80 (ConfiguredSystems), server/lifespan.py :264 register_value(HostInfo). No feature can read plugin enablement today (only server/plugins/settings.py and host_configuration.py :256-271).
- Legacy surface harness: tests/integration/legacy_surface/conftest.py SLACK_COMMAND_HOOKIMPLS :97-105 (no postmortem), FakeCalendar :716, FakeGoogleWorkspace :762-782.

## 2. Steps: two layers (program-scope reassessment 2026-12-07, section 10)
The size gate trips and the 2026-11-16 ruling (TASK-146.1, human) splits by production impact: slices nothing calls yet go together, the slice that changes production runs is its own PR. Proposed: TASK-145.10.4 becomes the coordinator (no code, Done when both are merged) of two subtasks, created only after approval:

M3a, TASK-145.10.4.1 (dark, bottom layer, branch stack-m/task-145.10.4.1-schedule-handlers):
1. contracts/plugins/enablement.py: `@dataclass(frozen=True) class EnabledPlugins` (names: frozenset[str]; is_enabled(name) -> bool), exported from contracts/plugins/__init__.py; the host registers it once plugins are loaded (server/lifespan.py beside HostInfo :264), from the loaded entry-point names, so a disabled and a not-installed plugin read the same. Nothing reads it yet.
2. postmortem/entrypoints/slack.py: register(registrar, scopes) with the command `schedule` under sre.incident (`retro` accepted), the three dispatch_action block actions (preview, views.update), the view submission (working view, schedule, outcome or error view, NC1), the nudge button as block action and attachment alias {archive_channel: (schedule_retro,)} opening the view in the instance languages. No plugin.py and no entry point, so nothing registers it (package shape allows a module without a hookimpl; M2b precedent, D14).
3. slack_views.py: dispatch_action on the two pickers and the start-offset input.
4. response: stale_notice takes `schedule: bool = True` (callers unchanged); build_show_view and slack_show.py show the meeting link from incident.postmortem_meeting.url (new AC #9). Unreachable in production until M3b: nothing writes a meeting reference yet.
5. decisions/plugins.md: the EnabledPlugins paragraph and a Changes line (OQ1).
Size: about 325 added production lines in about 9 files; under the gate.

M3b, TASK-145.10.4.2 (production cutover, above M3a, branch stack-m/task-145.10.4.2-cutover):
1. Commit 1, pins only (migration.md step 4): rename the retro pins :247 (refused calendar insert, NC1) and :215 (confirm_click, NC14) to test_legacy_only_*, assertions unchanged.
2. postmortem/plugin.py: register_requirements (slack.tenant, google_workspace.tenant, incident_postmortem.calendar_id, canada_holidays.tenant), register_slack_commands -> entrypoints/slack.register, register_i18n_resources -> texts.register_catalogue (drops the TODO at texts.py:29).
3. pyproject.toml entry point and contract (m); base.toml "incident.postmortem" = true, ci.toml false.
4. response's run_stale_nudge reads EnabledPlugins and passes schedule=is_enabled("incident.postmortem") (AC #8).
5. Deletions (section 1): the bridge and the three legacy registrations in incident_helper.py, archive_channel and archive_channel_action (finding F1, section 10), get_incident_document_id, schedule_retro.py, the legacy calendar, holiday and slot-search code and their tests, three strict seam entries, the lazy-import probe's schedule_retro; postmortem added to SLACK_COMMAND_HOOKIMPLS; the holiday stub rewired to InMemoryHolidayCalendar.
6. Pins edited with their NCs (retro surface :136-137, :146, :159, :175, :187, :235; archive surface :381, :399); the two test_legacy_only_* pins deleted.
7. Docs: incident-management.md Postmortem availability paragraph (AC #4), the common/ sentence (AC #8), :54 corrected, Changes line; outbound-clients.md:74 (six left); INVENTORY rows 56-59 and Totals; features/incident/README.md :21, response/README.md :151/:154, postmortem/entrypoints/__init__.py docstring.
Size: about 100 added and about 750 deleted production lines in about 16 files, of which about 7 are whole-file deletions; the file count is deletion-driven (a deletion-only PR is not bound by the gate); no exception asked for the added lines.
Task bookkeeping (with approval): create 145.10.4.1 and 145.10.4.2 (--parent TASK-145.10.4, 145.10.4.2 --dep 145.10.4.1), move ACs #1-#9 to them (M3a: #9 and the dark parts of #1; M3b: #1-#8), 145.10.4's ACs become "both merged"; doc-11 rows 18b.2 (M3a) and 18b.3 (M3b); doc-17 layers M3a and M3b.

## 3. Named changes for the PR body (migration.md step 4)
NC1 (a) a refused booking shows a failure view (was: loading view forever). NC2 (b) not-an-incident decided by the record, private and localized. NC3 (b) the meeting reference is stored on the record. NC4 (b) EN/FR text; event summary 'Retro / Rétro — <record title>' (was 'Retro <channel name>'). NC5 (b) Sentinel minimal payload, sent once per booked or recreated meeting, not per press. NC6 (a) a member without an email is skipped. NC7 (a) per-date DST windows and holidays of every year crossed. NC8 (a) description and one requestId source sent (no reminder override, ruling 2026-11-25). NC9 (b) availability model (free/busy/unknown, required/optional, quorum, preview). NC10 (b) guests cannot modify or invite. NC11 (b) a second schedule shows the existing meeting. NC12 (b) pickers list human, active members; any workspace user may be added. NC13 (b) a meeting deleted outside the bot is recreated by the next schedule. NC14 (b) modal-internal ids view_save_event, user_select_action and confirm_click retire; modals open across the deploy break (transport-slack.md, accepted). Additions by ruling: the meeting link on show (TASK-145.8.3 OQ11, human 2026-11-17); the button hidden while postmortem is disabled (TASK-145.9.2 OQ6, human 2026-11-30): no production change, postmortem is enabled there.

## 4. AC traceability and tests (layer in brackets)
- AC #1 [M3a handlers, M3b registration]: M3a step 2, M3b steps 2 and 5. Tests: tests/unit/features/incident/postmortem/test_incident_postmortem_plugin_registration.py (M3b: command, three block actions, submission, nudge block action and scoped alias registered through plugin.py; catalogue registered), test_incident_postmortem_schedule_entrypoints.py (M3a, through register() with a fake registrar: command opens the prefilled view; not an incident replies privately; `schedule retro` and `schedule` both open; preview updates the view; preview failure keeps the view and says so; submission booked, recreated, already scheduled, no slot, holidays unavailable, booking failed; the nudge press and the legacy attachment value open the view in the instance languages).
- AC #2 [M3b]: the pins of M3b step 6 with their NCs; INVENTORY.
- AC #3 [M3b]: test_incident_postmortem_plugin_requirements.py (all four requirements; an empty calendar_id and a missing [canada_holidays.tenant] each fail boot naming the key); the existing enablement boot test and contract (m) equality; the ci guard.
- AC #4 [M3b]: ADR paragraph and INVENTORY rows (review).
- AC #5 [both]: gates (section 7).
- AC #6 [M3b]: deletions; rg shows no caller of insert_event, get_freebusy, generate_unique_id, get_federal_holidays, find_first_available_slot, identify_unavailable_users; the requirements test above.
- AC #7 [M3b]: rg shows no incident.postmortem.schedule registration outside postmortem/; the registration test.
- AC #8 [M3a value and parameter, M3b wiring]: M3a: tests/unit/contracts/plugins/test_contracts_plugins_enabled_plugins.py, a lifespan test that the value lists the loaded plugins and not a disabled one, test_incident_response_stale_notice_blocks.py "without schedule" (archive and ignore only); M3b: the nudge run test reads EnabledPlugins from a fake scope, with and without incident.postmortem.
- New AC #9 [M3a] (TASK-145.10 AC #7): test_incident_response_show_view gains the meeting link present, absent, and FR label.

## 5. Size gate
Whole M3: about 430 added and 750 deleted production lines, about 22 files: rule 1 trips; rules 2, 3 and 5 do not. Decomposed as section 2 (M3a about 325 added / 9 files; M3b about 100 added, 750 deleted, 16 files of which 7 deleted whole), per the 2026-11-16 ruling; precedents in this program: TASK-145.9.2 (dark registrar and ports layers, then two cutovers) and Stack M itself (M2a, M2b dark, then M3).

## 6. Assumptions and how they are checked
- A1 requirements: canada_holidays.tenant and incident_postmortem.calendar_id resolve through built slices (requirements.py :70-79, host_configuration.py :245/:253). Checked by the requirements test; if not, add the table to SETTINGS_SLICES (requirements.py :41).
- A2 a command node `schedule` can carry a handler and accept `retro`: checked against the registrar's command tree at implementation; fallback: an optional argument (choice: retro).
- A3 the harness reaches the new adapters through the faked Google service (FakeGoogleWorkspace): freebusy batching and events.get may need small additions to FakeCalendar; the holiday stub moves to InMemoryHolidayCalendar through the provider the harness overrides. Checked by make check-test-seams: if the override counts as a seam, it is named in test_seams_legacy.txt under this task's expand-step exception (migration.md rule 3) and removed by TASK-145.13.
- A4 every value of the legacy archive_channel callback (archive, ignore, schedule_retro) has a scoped alias after this layer (slack_archive.py :42, slack_nudge.py :41, this layer), so archive_channel_action is unreachable (OQ3).
- A5 the Codespace has INCIDENT_POSTMORTEM__CALENDAR_ID (checked by name, 2026-12-07) and local.toml :43 has [canada_holidays.tenant], so local boot keeps working with the plugin required.
- A6 after merge developers run `uv sync` so the new entry point is installed; otherwise boot fails on the enablement check (a key names no installed entry point). Change notice.

## 7. Verification
TDD: the strict tests and edited pins first (red), then code. ruff and targeted tests during the work; then make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references; then, under the shared lock, once each and in order, full mypy and full pytest (tests --ignore=tests/smoke).

## 8. Blast radius and rollback
M3a: none at runtime (the host registers one value nobody reads; the handlers are not registered; no record holds a meeting reference yet); revert trivial; it may merge once M3b is submitted above it.
M3b, production: `/sre incident schedule [retro]`, the schedule view, and the stale notice's schedule button (Block Kit notices and legacy attachment notices) move to the new flow; the next booking writes the meeting reference on the record; boot now requires INCIDENT_POSTMORTEM__CALENDAR_ID and [canada_holidays.tenant] (production.toml :71 has it). If calendar_id is empty in production the new task fails boot and the ECS circuit breaker keeps the old one (TASK-111.16): the deploy fails visibly, nothing breaks for users. A schedule view open across the deploy breaks (NC14). Merge alone, in a quiet window, well before or after 16:00 UTC (the nudge run).
Rollback: one git revert restores the legacy flow; meeting references already written stay on records, unread by legacy; events already booked stay on the calendar; revert before M4a/M4b merge above it; M3a can stay (dark).
Human before merge: INCIDENT_POSTMORTEM__CALENDAR_ID non-empty in production (make env-checks lists it by name); no Sentinel query relies on incident_retro_scheduled at the button press (NC5). Before approval (recommended, ruling 4): the #1885 dev-calendar checks A1, A2, A4 and TASK-86's past-event check, recorded on TASK-145.10.2. No post-deploy check: the calendar calls are those the dev-calendar checks exercise, with the credentials the legacy flow already uses; a verified deploy closes the task.

## 9. Program scope and conflicts
- #1935 (18.L11.1) and this PR both edit test_server_app_import_google_settings_lazy.py:26, INVENTORY.md's Totals line and incident-management.md's Changes list: the second to merge keeps both sides; is_incident_channel and then incident_conversation.py are deleted by whichever merges second. #1929 edits incident_helper.py in other hunks.
- TASK-145.10.5 (M4a) and 145.10.6 (M4b) build on the plugin and the reference written here; TASK-189 may later replace the nudge's buttons (the alias keeps serving posted notices); TASK-145.13 deletes the scoped alias, the static help lines and, unless OQ3 moves it here, archive_channel_action; TASK-145.11 adds draft to this plugin.
- declare's next-steps text (response locales :153) keeps naming `/sre incident schedule retro`, which keeps working.
- Domain-model gate: no entity changes (PostmortemMeetingReference and the record field landed in M2b). EnabledPlugins is a host fact, not a domain entity: one instance, one set of names; scenarios: enabled, disabled by key, not installed (both read as not enabled); per-tenant enablement is not a model in any ADR (plugins.md: one table per product area), so none is designed.

## 10. Program-scope assessment (2026-12-07, revised)
Sources read: decisions/plugins.md :41-49, :125; feature-packages.md :32-33, :46; incident-management.md :54, :56, :216; transport-slack.md :39; migration.md rule 1 and step 4; doc-11 rows 18b, 18.L10b; doc-15 (no mention of the nudge or its buttons); doc-17; TASK-145.9.2 OQ6 (human 2026-11-30), TASK-145.10 notes 2026-11-06 and 2026-11-16, TASK-145.11 :40/:61, TASK-147.7 :44, TASK-189, TASK-145.13.

OQ1 How response knows incident.postmortem is enabled (AC #8).
ADR status: a gap. TASK-145.9.2 OQ6 (human 2026-11-30) decided the rule (a subdomain renders another plugin's control only while its owner is enabled) and left the mechanism to this plan. incident-management.md:56 decides who renders: the id lives in common/, the button is "registered by postmortem/ and rendered by response/". plugins.md:43 and :125 answer a capability's availability through is_available() on its Protocol; subdomains have no Protocol between them (rule 3), so that does not apply. No ADR says how a feature reads enablement.
Latent conflict found: plugins.md:47 says "Only a capability declares one" (an extension point) and feature-packages.md:33 puts hookspecs.py in capabilities only, while incident-management.md:56 routes a subdomain-to-subdomain reaction "through an extension point declared in common/", and TASK-147.7 (human 2026-11-20) and TASK-145.11's follow-up (:40, :61) plan exactly that. No task resolves it today.
Prior decisions: the value-scoped alias (TASK-145.8.5.2) and one action id per button owner (transport-slack.md:39) are this button's ownership rules; nothing earlier read enablement from a feature.
Upcoming: TASK-189 may replace the nudge's buttons (cadence, snooze, archive); TASK-192 adds overdue reminders, which may carry postmortem buttons too; TASK-147.7 needs the common/ point.
Practice (pages read 2026-12-07): Django's registry, apps.is_installed(app_name): "Checks whether an application with the given name exists in the registry" (docs.djangoproject.com/en/stable/ref/applications/); pluggy's has_plugin(name): "Return whether a plugin with the given name is registered" (pluggy.readthedocs.io/en/stable/api_reference.html). Both are host-owned lookups by name; neither page says whether one plugin should change its output on another's presence. Backstage's frontend system takes the contribution route: an extension attaches to another extension's input, and a disabled one "will not be instantiated and its parent will effectively not see it in its inputs"; inputs are open to any plugin unless marked internal (backstage.io/docs/frontend-system/architecture/extensions). Backstage's backend: "Just like plugins, modules can also provide their own extension points" (backstage.io/docs/backend-system/architecture/extension-points), so extension points are not limited to a special kind. Neither Backstage page speaks of hiding another plugin's control. Backstage feature flags are per-user toggles, not relevant.
Options and their real-life effect:
(a) Recommended for M3: the host value EnabledPlugins (Django and pluggy pattern), read by the nudge job. Switching incident.postmortem off in one config key removes the button from the next notice; nothing else to change; about 45 lines; keeps incident-management.md:56 as written.
(e) Contribution (Backstage pattern): response declares a "stale notice actions" point in common/, postmortem contributes its button, a disabled plugin contributes nothing. The cleanest end state, and the same mechanism TASK-147.7 needs, but it needs the plugins.md conflict settled first and a new hookspec (a reviewed public-API change, hookspec-deprecation.md), and TASK-189 may redesign these buttons: building it inside a production cutover widens M3 for a surface that may change.
(b) HostInfo field: same as (a) but every layer reading who and where the process is sees plugin names. (c) A response setting: two keys to keep in step, a dead button when one is missed. (d) Ask Slack whether a listener exists: a daily job depends on the transport's wiring.
Proposed decision fixes (applied with approval): plugins.md gains "A feature may read the host's EnabledPlugins only to show or hide a control another plugin answers; it never calls that plugin; a capability's availability stays is_available()". The latent conflict goes to TASK-147.7 (the first task that needs a subdomain point): an AC to amend plugins.md :47 and feature-packages.md :33 so a feature umbrella's common/ may declare an extension point for its own subdomains, citing the Backstage pages above. TASK-189 gets a note: if it redesigns the nudge's buttons once that point exists, the buttons may become contributions and the nudge stops reading EnabledPlugins.

OQ2 Size: no longer a question. The 2026-11-16 ruling decides it (dark slices together, the production slice alone); section 2 proposes M3a and M3b. Task breakdown is a human checkpoint: approve the split, or ask for one PR under a rule-1 exception (that would go against the ruling).

F1 (finding, was OQ3) archive_channel_action and its archive_channel registration (incident_helper.py :136, incident_conversation.py :77-96) become unreachable in M3b: archive and ignore are claimed by scoped aliases (slack_archive.py :42, slack_nudge.py :41) and schedule_retro by M3b. The dead-code rule (human 2026-10-26: deleted in the task that touches the files, never asked) applies. The 2026-11-16 note giving the listener to TASK-145.13 was written while archive and ignore still went through it (ignore moved with 18.L10b.4 on 2026-12-01). Deleted in M3b; TASK-145.13 keeps the scoped aliases (incident.response.archive_attachment, ignore_attachment, and M3b's schedule alias) and its note is updated. Real-life effect: none; only three values were ever posted, each with a listener.

F2 (finding) declare's next-steps text (response locales :153) names `/sre incident schedule retro` and `draft` whether or not their plugins are enabled. It is text, not a control, so AC #8's rule does not reach it; it stays as is and is left to the task that next rewrites that text.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Closed 2026-12-09 at the session start rule: M3a TASK-145.10.4.1 merged in #1936 (a1052946, 2026-12-07) and M3b TASK-145.10.4.2 merged in #1938 (0522bbf4, 2026-12-09 14:28 UTC; production /version 0522bbf4). Both carried their Done.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-25T15:18:00Z

---

2026-11-25 (TASK-145.10.2 rulings, human): legacy deletions moved here (AC #6, OQ1); NC8 amended: no reminder override (events.reminders is the bot user's only), NC8 = description and one requestId source.

---

created: 2026-11-25T20:12:00Z

---

2026-11-25 (TASK-145.10.3 M2b plan, approved): named changes for this PR's body beside NC1-NC10. NC11 (b): a second schedule shows the existing meeting (time, link, attendees) instead of booking another; legacy booked any number. NC12 (b): pickers list human, active members (bots, app users and deactivated accounts excluded by their flags), replacing the legacy 'SRE'/'SRE Dev' real-name filter; the pickers are two multi_users_select (Must attend = role holders, Invite = other members) and any workspace user may be added. NC13 (b): a meeting deleted outside the bot is recreated by the next schedule (new search, key <incident_id>:postmortem:after:<deleted id>, notice says it was recreated). Also: NC4 the event summary is 'Retro / Rétro — <record title>' in the instance languages (was 'Retro <channel name>'); NC5 extended: incident_retro_scheduled is sent once per booked or recreated meeting, not per button press. Pins: edit :136 (picker is two user selects with defaults, not a static member list) and :187 (summary from the record title with the multilingual label) under NC9/NC4, beside :159/:175.

---

created: 2026-11-25T20:33:00Z

---

2026-11-25 (TASK-145.10.3 M2b implemented): this layer creates features/incident/postmortem/plugin.py with the entry point incident.postmortem (check-package-shape refuses a hookimpl without one, so M2b has none); its register_i18n_resources calls entrypoints/texts.register_catalogue, and the entry point joins contract (m)'s protected modules. Wire the schedule view's preview: dispatch_action on the two pickers and the start-offset input, the handler calling service.schedule.preview and views.update with the overview. holiday_lookup_failure=refuse comes back as NO_SLOT with reason HOLIDAYS_UNAVAILABLE (a success outcome with catalogue wording), not an error.

---

created: 2026-11-30T15:03:00Z

---

2026-11-30 (human, TASK-145.9.2 OQ6): two ACs added; the mechanism is decided in this task's plan.

---

created: 2026-12-07T16:36:00Z

---

2026-12-07 (human): plan approved as recommended: the split by production impact into M3a TASK-145.10.4.1 (dark) and M3b TASK-145.10.4.2 (cutover), and OQ1 (a), the host value EnabledPlugins. This task is the coordinator (no code): the former ACs #1-#8 are M3b's, the show link (TASK-145.10 AC #7) is M3a's #5. Applied with the approval: TASK-147.7 AC (plugins.md :47 and feature-packages.md :33), TASK-189 and TASK-145.13 notes; the plugins.md EnabledPlugins paragraph rides with M3a.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
M3 coordinator: both layers merged and deployed (#1936, #1938).
<!-- SECTION:FINAL_SUMMARY:END -->
