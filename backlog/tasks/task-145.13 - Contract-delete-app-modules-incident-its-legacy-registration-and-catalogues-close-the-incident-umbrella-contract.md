---
id: TASK-145.13
title: >-
  Contract: delete app/modules/incident, its legacy registration and catalogues;
  close the incident umbrella contract
status: To Do
assignee: []
created_date: 2026-10-09 16:43
updated_date: '2026-12-09T16:53:00Z'
labels:
  - incident
  - features
  - slack
dependencies:
  - TASK-145.11
  - TASK-145.12
  - TASK-145.5.7
  - TASK-118
  - TASK-186
references:
  - https://github.com/cds-snc/sre-bot/issues/1691
parent_task_id: TASK-145
priority: medium
type: task
ordinal: 363000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Layer E2 of TASK-145. After the earlier layers every incident surface is rebuilt and cut over.

THIS SLICE
- Delete app/modules/incident/ and its entry in the legacy handler registration; delete the incident python-i18n catalogues under app/locales/ once the per-package catalogues carry every key (TASK-118 translator contract, parity gate green for EN and FR).
- Remove every freeze-baseline entry naming app/modules/incident; no baseline grows.
- app/tests/integration/legacy_surface/INVENTORY.md: every incident row points at its response, comms or postmortem handler and its pinning test; surfaces found outside the original inventory are listed with their disposition.
- The /sre incident dispatcher in modules/sre is repointed or deleted (the dev incident commands are deleted by TASK-145.12).
- The legacy item bridge (TASK-145.5.8) and the upgrade job (TASK-145.5.7) are deleted once a production run reports nothing pending. Legacy attributes stay on stored items: no strip pass.
- decisions/incident-management.md Migration: remove the closed tolerances and add a dated Changes line; decisions/migration.md and feature-packages.md Context lines naming modules/incident are updated.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 app/modules/incident/ does not exist; no module imports it; the legacy registration list has no incident entry
- [ ] #2 No freeze baseline names app/modules/incident; the import-linter ignore list has not grown
- [ ] #3 The legacy_surface inventory maps every incident surface to its new handler and pinning test
- [ ] #4 decisions/incident-management.md Migration lists no closed tolerance and carries a dated Changes line
- [ ] #5 Once a production run of the TASK-145.5.7 upgrade job reports nothing pending, features/incident/core/adapters/legacy_items.py (the read bridge), the upgrade job and their tests are deleted, and decisions/incident-management.md Migration tolerances are updated to match
- [ ] #6 ruff, mypy (no new errors in touched files), lint-imports and pytest tests --ignore=tests/smoke pass
- [ ] #7 The TASK-173 host rule (a Slack transport switched on with GOOGLE_WORKSPACE__TENANT__CUSTOMER_ID unset fails boot, server/configuration/host_configuration.py) and its tests are deleted with the legacy handlers it exists for, and decisions/configuration.md Tolerated no longer lists it (dated Changes line)
- [ ] #8 features/incident/core/legacy_upgrade.py and features/incident/response/legacy_upgrade_job.py are deleted with the job's registration, and their app/bin/baselines/package_shape.txt entries go with them
- [ ] #9 legacy_sre_web_client_seam (tests/integration/legacy_surface/conftest.py) and app/bin/baselines/test_seams_legacy.txt line 20 are deleted once no pin reaches a legacy /sre incident subcommand (moved from TASK-145.8.5, OQ4 2026-11-16)
- [ ] #10 The value-scoped legacy attachment aliases (archive_channel: archive, ignore, schedule_retro) are removed, and the core roles read bridge and the job's Drive roles input (TASK-145.8.5.1, TASK-145.7.12) are deleted once a production run reports nothing pending
- [ ] #11 IncidentConversation.post takes MultilingualText only (the plain-text form TASK-193 kept during the migration is removed)
- [x] #12 The incident legacy upgrade job rerun (dry run, then apply when the dry run plans any write) after the last legacy writer is gone is recorded in the notes, with pending 0 and unbound empty (moved from TASK-145.12.2 on 2026-12-01; apply skippable 2026-12-09, human)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Outline plan grounded at main d2d973ae (2026-10-09); re-ground at pickup (after TASK-145.11, TASK-145.12 and TASK-118). Standalone PR.

## Discovered state
- app/modules/incident/ 17 files (incident_helper 720, core 617, incident_folder 522, incident 481, incident_conversation 460, schedule_retro 389, information_update 330, incident_document 304, db_operations 233, information_display 183, incident_roles 145, incident_alert 105, incident_status 81, notify_stale_incident_channels 50, on_call 41, utils 25). Outside importers: modules/sre/platforms/slack.py:16 (incident_helper), modules/dev/incident.py:5 (db_operations, incident_conversation, incident_folder), jobs/scheduled_tasks.py:15-16, tests/integration/legacy_surface/test_incident_updates_command_surface.py:25, tests/unit/modules/dev/test_dev_incident_handler.py, tests/unit/modules/incident/*. Catalogues app/locales/incident.{en-US,fr-FR}.yml. Legacy tests: 17 files under tests/modules/incident/ and 2 under tests/unit/modules/incident/.

## Steps
1. Delete app/modules/incident/ and its entry in the legacy handler registration; delete tests/modules/incident/ and tests/unit/modules/incident/ (their behaviour is covered by the response, comms and postmortem suites and the pinning tests); modules/dev/incident.py rewritten over core.api or deleted with its test; the /sre incident legacy route in modules/sre removed.
2. Delete app/locales/incident.*.yml once every key the three subdomains use lives in their catalogues and the parity gate is green (TASK-118).
3. Remove every freeze-baseline entry naming app/modules/incident; no baseline grows.
4. INVENTORY.md: every incident row points at its subdomain handler and pinning test; the extra surfaces (canvas, source-alert bookmark, floppy-disk handlers, recreate, the retired updates pointer) listed with their disposition.
5. decisions/incident-management.md: remove the closed tolerances, dated Changes line; decisions/migration.md and feature-packages.md Context lines naming modules/incident updated.

## AC traceability
AC1: step 1 -> `ls app/modules/incident` fails; `rg 'modules\.incident' app` empty. AC2: step 3 -> baseline diff shrink-only. AC3: step 4 -> review. AC4: step 5 -> review. AC5: legacy_items.py (TASK-145.5.8) and the TASK-145.5.7 job deleted after a production run reports nothing pending; `rg legacy_items app` empty. AC6: gates.

## Test matrix
Boot: lifespan test loads every plugin; the legacy registration list has no incident entry; the full suite passes without the legacy tests.

## Assumptions and doubts
- The modules/dev incident commands are deleted by TASK-145.12 (2026-11-09, OQ17).

## Size
Deletions mostly; about 100 lines of edits.

## Blast radius and rollback
Deleting the legacy module is final for the surfaces already cut over; a revert restores dead code only.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-10-15: also owns removing the legacy upgrade bridge and job (legacy_items.py, TASK-145.5.7) once a production run reports nothing pending.

2026-10-15 (human default): legacy attributes are left on stored items; there is no strip pass, since nothing reads them once the bridge (TASK-145.5.8) and the TASK-145.5.7 job are deleted.

- 2026-10-29 (TASK-173 assessment): the legacy Google requirement outlives declare's rebuild (eight modules under app/modules/incident import Google), so this task, not TASK-145.7, deletes TASK-173's rule; AC added.

2026-10-29 (TASK-175 planning): incident.scribe declares slack.tenant and google_workspace.tenant as plugin requirements; deleting TASK-173's legacy-handler boot rule here leaves scribe's declarations in place.

2026-11-04 (TASK-145.5.7 planning, human approved): (1) incident.response stays a plugin: this task deletes only the hookimpl lines that register the legacy upgrade job, its [incident_response] upgrade_mode, upgrade_interval_minutes and upgrade_lease_ttl_seconds keys, the job and legacy_items.py, and the Tolerated line in incident-management.md. (2) 'Nothing pending' includes the binding step TASK-145.7 adds to the job: channel_id and by_channel are retired only after a production run reports no missing bindings.

2026-11-06 (TASK-36.1.2 OQ1/OQ5, human-approved): also waits on TASK-165.1 (folder genie_schedule imported into the bot's product list) and TASK-146.3 (declare invites on-call through the capability), since this task deletes on_call.py and incident_folder.py. Removes the legacy id aliases kept for posted messages (archive_channel, the alert buttons) once a log check shows no traffic on them.

2026-11-06 (TASK-36.1.2 OQ1/OQ6, human-approved): legacy pin and cutover rules apply: decisions/migration.md recipe steps 2 and 4, decisions/transport-slack.md (legacy ids), decisions/testing.md (seams during the legacy migration); checklist in the implementation-planning skill (Legacy Surfaces). Contract task: removes the legacy id aliases, the remaining legacy_only_* tests and the seam-baseline entries for the module it deletes.

2026-11-09 (human, Stack L OQ12): no longer waits on TASK-165.1 or TASK-146.3: declare invites on-call through the capability inside TASK-145.7 (146.3 delivered there); the only remnant is the read-only schedule-source adapter owned by 165.1, outside modules/incident. The dev incident commands are deleted by TASK-145.12 (OQ17).

2026-11-17 (TASK-145.8.6): add to the deletion list: the retired-surface pin test_incident_create_retired_surface.py, its INVENTORY.md row, and the legacy create-folder deprecation text (incident_helper; tells users to run a create folder form that never existed).

Rerun (row 18.L12), 2026-12-09: production dry run (#1952, 4d64e9e7, deployed 16:26 UTC) reported at 16:36 and 16:41 UTC, both identical: outcome succeeded, failures none, scanned 351, already_upgraded 351, to_upgrade 0, upgraded 0, pending 0, bindings_put 0, marker_raised 0, unbound empty, unmatched_status empty, unreadable empty, roles_to_map 0, roles_none 315, roles_unread empty, dropped 8 (field roles only), tenant_check verified. Nothing to upgrade, so the apply step was skipped (human, 2026-12-09; incident-management.md Migration rule 3 amended) and the mode went back to off. No incident_legacy_field_dropped warning was logged since the deploy (the batch run reports its drops; the README's per-drop warning did not appear). This report is the 'production run reports nothing pending' that ACs #5 and #10 wait on; #8 follows with the job's deletion.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-03T19:00:00Z

---

Coordinated incidents target-shape note (doc-11 E1 contract): after every legacy incident has a verified working-surface binding, remove channel_id and the by_channel lookup/index. This is the contract step; preserve no permanent dual-read fallback.

---

created: 2026-11-09T18:10:00Z

---

Stack L re-plan 2026-11-09: the waits on TASK-165.1 and TASK-146.3 are reassessed in OQ12 (TASK-145.7 comment): recommended option B (interim on-call adapter in core under an import-linter ratchet) removes both waits; scope stays the by_channel fallback, the legacy aliases (listed by the registrar since L1) and modules/incident.

---

created: 2026-11-09T18:37:00Z

---

Stack L OQ assessment 2026-11-09 (OQ12, OQ17), proposed: the waits on TASK-165.1 and TASK-146.3 drop if 146.3 lands inside 145.7's L9a (declare invites through capabilities.oncall.api; the only remnant is a read-only schedule-source adapter owned by 165.1, outside modules/incident). The dev incident commands are deleted by TASK-145.12 (L11), so 'repointed or deleted' and 'decide delete or rewrite at pickup' no longer apply. Dependencies unchanged until the human rules.

---

created: 2026-11-16T15:51:00Z

---

2026-11-16 (human, TASK-145.8.4 OQ4): decisions/migration.md step 4 amended (rides with L6b): a cutover changes behaviour only as a named change of kind (a) legacy bug no pin asserts, (b) behaviour an accepted end-state ADR replaces, (c) expired deprecated form after a usage check, (d) retired surface; additions only by an explicit plan ruling. At planning, classify each behaviour change of this task by kind, pin it (test_legacy_only_* or edited pin citing the ruling) and list it in the PR body.

---

created: 2026-11-16T16:05:00Z

---

2026-11-16 (TASK-145.8.4 OQ4): delete the bare-status pointer in incident.response's status node (a bare valid status answers 'use /sre incident status update <status>').

---

created: 2026-12-01T20:31:00Z

---

2026-12-01 (TASK-145.12.2 program-scope assessment, proposed): the 18.L12 rerun reports are recorded here (doc-11 18.L12 already says so), replacing TASK-145.12.2 AC #2. TASK-145.12.2's retired-command pointer for /sre incident list and stale carries TODO(TASK-145.13) and leaves with the dispatcher.

---

created: 2026-12-07T16:36:00Z

---

2026-12-07 (human, TASK-145.10.4 approval): archive_channel_action and its archive_channel registration (incident_helper.py) are deleted by TASK-145.10.4.2 (M3b), not here: once M3b claims schedule_retro, no value reaches them (dead-code rule). This task still deletes the scoped aliases: incident.response.archive_attachment, incident.response.ignore_attachment and M3b's incident.postmortem schedule alias.

---
<!-- COMMENTS:END -->
