---
id: TASK-145.12.3
title: 'Incident list rebuild job: rewrite the list sheet from the stored records'
status: In Progress
assignee: []
created_date: '2026-11-16T13:16:00Z'
updated_date: '2026-12-08T15:40:00Z'
labels:
  - incident
  - features
dependencies:
  - TASK-145.12.2
  - TASK-145.12.6
references:
  - decisions/workplace-systems.md
  - decisions/incident-management.md
parent_task_id: TASK-145.12
priority: medium
type: feature
ordinal: 522000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Stack L (doc-11 row 18.L11b, after 145.12.2). Created 2026-11-16 from the TASK-145.12.1 rulings (R1, R6): decisions/workplace-systems.md rule 5 makes the list sheet a rebuildable projection keyed by incident id, and TASK-145.12 AC #3 names a rebuild job, but no subtask built it. The response subdomain registers a job with a lease; it reads every incident through RecordStore.read_all bounded by [incident_core] full_read_max_items (the only whole-table read, cloud-portability.md contract 4), writes the full sheet (rows from core/adapters/list_rows.py) to a new tab, validates it, then swaps it in (Azure Materialized View pattern). It fills column F on every row; after its first production run the channel-id fallback in core/adapters/google_sheets.py is deleted. It is the repair path for projection-write failures and racing appends, and the hook for doc-15 needs (embargo codenames 165.3, drill exclusion 165.7). Assumption to verify at planning with the sheet's users: nobody edits rows by hand (a rebuild overwrites them).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A registered, leased job rewrites the list sheet from RecordStore.read_all (bounded by full_read_max_items) into a new tab, validates it and swaps it into Sheet1 in one atomic batch that keeps every row where it is; a failed run leaves the current sheet untouched; it is registered daily while [incident_response] list_rebuild_mode is not off; an apply refuses, writing nothing, when it would append rows while rows stay unmatched
- [ ] #2 The run reports (per environment, dry run then apply) are recorded in the notes; production is left at apply (daily); after the first production apply the sheet's Sheet1 is protected by hand (Restrict who can edit: the sheet owners and the bot's service account), confirmed by the next declare's row
- [x] #3 ruff, mypy (no new errors in touched files), lint-imports, make check-package-shape, make check-test-seams and pytest tests --ignore=tests/smoke pass
- [x] #4 decisions/workplace-systems.md rule 5 states that a projection's rebuild is a standing scheduled reconcile with a stated staleness bound (the incident list: one day), dry run first per environment, that people treat a projection as read-only and hand edits are overwritten, and that the projected range is protected in the vendor's UI; dated Changes line
- [x] #5 The rebuild plans the eleven columns of TASK-145.12.6 (A:K): every rebuilt row carries its id in K and F to J from the record; a row is found by K, else (empty K) by an incident id in F, which moves to K, else by the channel in E; a row whose K or F names a kept incident is left; duplicates by K, by an id in F or by channel are cleared; the dry-run report counts changed cells per column A-K (the fallbacks' deletion is TASK-145.12.5)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2, APPROVED 2026-12-07 as recommended (human; Lane A, row 18.L11b; v2 folds in the OQ1 answer and the program-scope assessment of OQ2-OQ4). Grounded against stack-l2/task-145.12.4-delete-dev-incident (28b14fb4, #1935) and main 92b9c8c8. Awaiting approval.

## Where it goes
Stack L2, layer 18.L11b above 18.L11.1 (#1935 still open; gh stack add stack-l2/task-145.12.3-list-rebuild). If #1935 merges before this layer is submitted, the layer opens a new stack from main instead (dark-layer ruling). doc-19 carries its missing #1935 record in this layer's commit.

## Found (code, ADRs)
- Projection: core/adapters/google_sheets.py `_write_row` (:41-62) reads Sheet1!E:F (FORMULA) and locates the row with `row_index_for` (list_rows.py:53-67): the id in F wins, else the first row with an empty F whose channel link names the channel (the fallback AC #2 deletes). Append uses num_retries=0 (outbound-clients.md :74, :102). The tab name `Sheet1` is fixed in four ranges.
- Rows: `list_row` (list_rows.py:31-43) builds A-F from an `Incident`; the E label is `slack_conversation_label` (core/adapters/slack.py:424), the first candidate channel name derived from the title and declared day, not a lookup.
- Items to Incident: `RecordIncidentStore._end_state`/`_parse` (core/store.py:769-783): end-state items parse directly; items without record_version go through `upgrade_legacy_item` (the same bridge the upgrade job uses), unreadable ones log `incident_record_unreadable`.
- Whole-table read: `RecordStore.read_all(table, max_items=[incident_core] full_read_max_items)` (10000), strongly consistent, all items or an error (cloud-portability.md :27). The upgrade runner (core/legacy_upgrade.py :182-) is the precedent: one read, one report event per run, built by a plain factory in core/api.py (:551-578) and run by response/legacy_upgrade_job.py in one service scope.
- Jobs: `BackgroundJobRegistry.register_daily(job_name, schedule "HH:MM" UTC, job, lease_ttl)` (contracts/scheduler/registry.py:24); the stale nudge is the leased daily precedent (response/plugin.py:100-118, `stale_nudge_schedule`).
- Fakes: `InMemoryIncidentListProjection` (in_memory.py:1061) with a parity suite (test_incident_core_list_projection_protocol_parity.py); the Sheets stand-in is tests/factories/incident_list_sheet.py `FakeSheetsService`.
- ADRs: workplace-systems.md rule 5 (:49-50: row keyed by id, upsert, "rebuildable by a job that rewrites it from the stored records"; locating a row by its key is not reading the projection back), :55 (a failed projection write becomes a retry or a rebuild), :66 (no projection read as input to a business decision); incident-management.md :58 (follower writes are repaired by the next write or, for the list, by this rebuild; a sheet value the record does not hold is reverted by it).
- doc-15 hooks (165.3 embargo codenames, 165.7 drill exclusion): neither task names the sheet today; the hook is the runner's row building (one place that decides which incidents get a row and what it shows). Nothing is built for them here.
- Cited practice: Google Sheets spreadsheets.batchUpdate "it is guaranteed that the updates in the request will be applied together atomically" and "If any request is not valid, no requests will be applied" (https://developers.google.com/sheets/api/reference/rest/v4/spreadsheets/batchUpdate); PasteType PASTE_FORMULA "Paste the formulas only", PASTE_NORMAL "Paste values, formulas, formats, and merges"; UpdateCellsRequest with no rows clears the fields named in `fields` (https://developers.google.com/sheets/api/reference/rest/v4/spreadsheets/request); quotas 60 read and 60 write requests per minute per user per project (https://developers.google.com/sheets/api/limits). Azure Materialized View: the view is "completely disposable because they can be entirely rebuilt from the source data stores", is updated on a schedule or on change, its copy "isn't fully consistent with the original data", and "the safest approach is typically atomic publication or versioned replacement" (https://learn.microsoft.com/en-us/azure/architecture/patterns/materialized-view). Not stated by those pages: whether PASTE_FORMULA pastes plain constants as well as formulas, and whether a sheet's `hidden` property is set through UpdateSheetPropertiesRequest (SheetProperties is on another page): both verified at implementation against the stand-in's documented behaviour and on the dev sheet (A5).

## Design
D1 Mechanism (OQ3): staged, then one atomic swap that keeps every row where it is. 1. Delete a staging tab left by a crashed run, then add a hidden staging tab (one batchUpdate, num_retries=0). 2. Read Sheet1!A:F (FORMULA) once; locate each record's row by key (F, else the channel fallback, as the upsert does); plan the target: a keyed row gets its rebuilt cells at its own row number (F filled); a second row for an id already placed is a duplicate and is cleared (A:F); a record with no row is appended after the last row, in declared order; a row that matches no record is left as it is (OQ1). 3. Write the planned rows to the same row numbers of the staging tab (values.update, USER_ENTERED, the live writes' parsing) and read them back; validation: every planned row reads back with its id in F and its B/E link cells as HYPERLINK formulas, and nothing else on the tab. 4. Swap: one spreadsheets.batchUpdate (num_retries=0): append rows to the grid when needed, one copyPaste (PASTE_FORMULA, so Sheet1's own formats stay) per contiguous block of planned rows, one updateCells clear per duplicate row, column A date format on appended rows, deleteSheet staging. All or nothing (cited). A failure before the swap deletes the staging tab (best effort) and fails the run; Sheet1 is untouched (AC #1). Columns after F, other tabs and the header row are never written. Cost per run: about 6 Sheets requests, whatever the row count.
D2 Port: a new `IncidentListRebuild` Protocol in core/api.py (`async rebuild(incidents: Sequence[Incident], *, apply: bool) -> OperationResult[ListRebuildOutcome]`), separate from `IncidentListProjection` so declare, status and archive do not see it. `GoogleSheetsIncidentListProjection` implements both; `InMemoryIncidentListProjection` too (same planning function, so the parity suite covers it). The pure planning (keyed rows, duplicates, appends, unmatched, per-column changed-cell counts) goes in core/adapters/list_rows.py beside `row_index_for`, shared by adapter and fake. A dry run runs steps 2 and the planning only: no tab, no write.
D3 Runner: core/list_rebuild.py `ListRebuild.run(*, apply)` (sync body like LegacyUpgrade; the async port is driven by the job edge's runner): read_all (cap, read failure: the run fails before any Sheets call); each item to an `Incident` through the store's mapping (end-state parse, legacy bridge for unversioned items; that mapping is moved from store.py's private `_end_state` into one core function both use, no behaviour change); an unreadable item or a conversation on another chat system is skipped and counted, its row left as it is (nothing guessed; the next run retries); sorted by declared_at then id; one report event `incident_list_rebuild_report` per run: mode, outcome, failures, scanned, skipped ids, rows_keyed, rows_found_by_channel (F filled), rows_appended, duplicates_cleared, unmatched_row_numbers, changed_cells per column A-F. No title, product or link in the log (ids and row numbers only). Factory `build_list_rebuild(records, systems, settings, projection)` in core/api.py.
D4 Job: response/list_rebuild_job.py (one service scope, one asyncio.Runner, the upgrade job's shape) registered by response/plugin.py as a leased daily job `incident_list_rebuild` unless `list_rebuild_mode` is off. [incident_response] keys in response/settings.py and base.toml: `list_rebuild_mode` off | dry_run | apply (base off; new enum, not UpgradeMode, which TASK-145.13 deletes), `list_rebuild_schedule` "07:00" (UTC, 02:00/03:00 Ottawa), `list_rebuild_lease_ttl_seconds` 600. The job is not a migration and TASK-145.13 does not delete it.
D5 Records about writes racing the run: rows keep their positions, so a live upsert during a run still lands on its own row. A live write between the read and the swap to a row the run rewrites is reverted to the record as read (seconds old) until the next write or run; a live append in that window can be overwritten only when the same run appends rows. Both are repaired by the next run; the quiet-hour schedule makes them unlikely. Recorded in the adapter docstring and incident-management.md, not guarded.
D6 Docs (in this layer): workplace-systems.md rule 5 (the rebuild keeps row positions and leaves rows it cannot key as they are; Changes line), incident-management.md (rebuild job line in core/ and response/, D5 limit, Changes), outbound-clients.md (the staging-tab add and the swap join the num_retries=0 list: neither is safe to resend), features/incident/README.md and response/README.md (the job and its keys), doc-19 (#1935 record and this layer).

## Steps (TDD: tests first in each step)
1. list_rows.py: `plan_rebuild(rows_read, rebuilt) -> RebuildPlan` (pure). Tests: test_incident_core_list_rows_rebuild_plan.py.
2. core/api.py: `IncidentListRebuild`, `ListRebuildOutcome`, factory; in_memory.py fake `rebuild`. Tests: parity suite extended (test_incident_core_list_projection_protocol_parity.py).
3. google_sheets.py: `rebuild` per D1, with FakeSheetsService gaining addSheet/deleteSheet/copyPaste/updateCells/appendDimension and values.get on the staging tab. Tests: test_incident_core_list_projection_rebuild.py, test_incident_core_list_projection_rebuild_errors.py.
4. store.py: the item-to-Incident mapping becomes a core function (no behaviour change; existing store tests stay green unchanged); core/list_rebuild.py runner. Tests: test_incident_core_list_rebuild_run.py.
5. response: settings keys, base.toml, list_rebuild_job.py, plugin registration. Tests: test_incident_response_list_rebuild_job_register.py, test_incident_response_list_rebuild_job_run.py, test_incident_response_settings_load.py (new keys).
6. Docs (D6); gates.

## AC traceability
- AC #1: steps 1-5; tests: rebuild writes keyed rows in place, duplicates cleared, appends, unmatched untouched; staging validated then one swap call; validation mismatch, staging add failure, swap failure and read cap each leave Sheet1's cells unchanged and fail the run; lease and schedule registered; off registers nothing.
- AC #2 (first half): every rebuilt row has its id in F, rows found by channel get F (plan and adapter tests). Second half moves (OQ4).
- AC #3: human runs (below); the hand-edit question is OQ1.
- AC #4: gates.

## Test matrix (beyond the above)
Boundaries: empty table (no rows written, sheet unchanged); one row per incident already correct (zero changed cells, swap still idempotent); an incident without report, conversation or product (blank cells, never refused); a legacy item through the bridge; formula-leading title guarded; header row never written; a row whose F names an id twice. Failures: no sheet id or Google tenant (CONFIG_NOT_CONFIGURED, nothing read); Sheet1 missing (RANGE_NOT_FOUND); HttpError classified with no sheet id in the message; credentials refused. Idempotency: a second apply over the result changes zero cells. Log: one report event per run, no title in it.

## Size
~480 production lines in 9 files (list_rows +70, api +60, google_sheets +170, in_memory +30, store ±15, list_rebuild +110, list_rebuild_job +30, plugin +20, settings +25, base.toml +4) plus ADR/README lines. Over ~400: proposed under the rule-1 dark exception (the 2026-11-16 ruling and its precedents M2a, M2b, M3a: nothing runs at merge, mode off), reviewable as two commits (core: steps 1-4; response: step 5 and docs). The channel-id fallback deletion cannot ride in this PR (it waits for a production apply): OQ4.

## Assumptions and doubts
A1 OQ1 answered (human, 2026-12-07): people have edited the sheet by hand, but must not: the list belongs to the bot. An apply overwrites hand edits in A-F of keyed rows by design; the dry run's changed-cells counts per column show how many.
A2 The production table fits under full_read_max_items (10000); the upgrade dry runs read it whole without hitting the cap.
A3 Unversioned items read through the bridge give the same rows they will give after 18.L12's upgrade, so the rebuild does not wait on 18.L12 or TASK-205.
A4 The live projection's row lookup is unchanged by this layer; it keeps the channel fallback until OQ4's PR.
A5 PASTE_FORMULA pastes constants and formulas and keeps the target's formats, and the staging tab can be hidden: verified on the dev sheet during the local dry run and apply (AC #3); if PASTE_FORMULA drops constants, PASTE_NO_BORDERS is the fallback (it also copies the staging formats onto A-F of rewritten rows).
A6 The service account's write scope on the sheet allows adding and deleting a tab (the spreadsheets scope already used).

## Blast radius and rollback
Merge: nothing runs (mode off in base and production; no production.toml line). A dry run reads the table and the sheet and writes nothing. An apply rewrites A-F of keyed rows, clears duplicate rows and appends missing ones, in one atomic batch; git revert does not undo sheet edits: the sheet's version history (File > Version history) restores it. Revert order: if production.toml sets a list_rebuild_* key, revert that line first (an unknown key fails boot), then the code. Shared Sheets quota: about 6 requests a run, outside working hours.

## Domain-model evolution
Not applicable: no entity or stored shape changes; the row format (six columns, id in F) is TASK-145.12.1's. Scenario check of the row set: incident with/without report, conversation, product; legacy unversioned; another chat system (skipped); duplicate rows; rows without a record; a security incident (its row exists today and is unchanged in shape; embargo or drill exclusion would change which rows exist: 165.3/165.7's to decide, through D3's row building).

## Rulings checked (no earlier guard relaxed)
Upgrade-job blockers (Migration rule 7) are about writing records; the rebuild writes only the projection, so skipping an unreadable item and leaving its row untouched guesses nothing. Rule 5's "never read back": the run locates rows by key (allowed) and counts changes for the report; no decision about an incident is taken from the sheet. Migration rule 3 (a run ends with the mode off) governs migrations; this job is the projection's standing repair path (OQ2). Dark-layer and size rulings: D-size above. Secret-parameter rule: no new SSM name.

## Program-scope assessment (v2)
OQ1 answered: the sheet is the bot's; hand edits are not supposed to happen. Keyed rows are overwritten; rows matching no record are left as they are and listed by row number in every report (they may be real incidents that never got a record; the human decides each from the dry run).

OQ2 lifecycle. ADRs: workplace-systems.md rule 5 says a projection "is rebuildable by a job" and :55 "a failed projection write becomes a retry or a rebuild"; incident-management.md :58 makes the rebuild the list's repair "until the outbox (TASK-34) carries follower writes durably"; none says when the rebuild runs or what humans may do to a projection: a gap. Migration rule 3 (a run ends with the mode off) is in the rule set for "every migration of stored legacy data"; the rebuild migrates nothing, so it does not govern it (and rule 3 itself allows a standing apply that says until when). Prior: standing daily jobs exist (the stale nudge); off-after-use is only for migrations (upgrade job, Lane B instance upgrade). Upcoming: TASK-34 (outbox) makes the rebuild a safety net, not the only repair; TASK-165.7 AC #6 (drill and verification incidents left out of every metric view, incident-management.md :40; the list is "the view people use for metrics", workplace-systems.md :19) and TASK-165.3 (embargo) change which rows exist: a standing rebuild applies them the next morning with no task of their own; TASK-73 (a status that never reached the sheet) is the failure it repairs. Practice: the materialized-view pattern refreshes on change, or by "a scheduled task, an external trigger, or a manual action", and says to "define the acceptable staleness before choosing"; its "query consumers treat the projection as read-only" and "don't update the view directly"; a Kubernetes controller is "a non-terminating loop" moving current state toward desired state (quoted from a summary of the page, not verbatim). Google Sheets protection: "Show a warning when editing this range" does not block an edit; "Restrict who can edit this range" does; it "shouldn't be used as a security measure"; through the API, warningOnly ignores editors. Decision proposed (ADR fix in this layer, workplace-systems.md rule 5): a projection's rebuild is a standing scheduled reconcile with its staleness bound stated per projection (the incident list: one day), mode off/dry_run/apply, dry run first per environment, then left at apply; people treat a projection as read-only and hand edits are overwritten; the projected range is protected in the vendor's UI (a human step, no code). Recommended: (a) stays apply daily at 07:00 UTC; protection: "Restrict who can edit" on Sheet1 for the sheet owners and the bot's service account, set by hand after the first apply and confirmed by the next declare's row. Alternative (b): off after each use: a failed sheet write stays wrong until two config PRs, and drill/embargo changes need a run each.

OQ3 mechanism: settled, withdrawn as a question. TASK-145.12.1 ruling R6 and AC #1 (approved 2026-11-16) fix it: a new tab, validated, swapped in, a failed run leaves the sheet untouched; the materialized-view page states the same ("Build and validate a new version before publishing it"). Per-row upserts would contradict AC #1 and spend two requests an incident against the 60-writes-a-minute quota live writes share. D1 refines "swap" as a content swap into Sheet1 in one atomic batch, keeping row positions and the tab's id (the live projection writes Sheet1 by name; links, charts and other tabs follow the tab id).

New finding and guard (v2): the bot's legacy writer put the channel as =HYPERLINK(channel_url, "#slug") (incident_folder.add_new_incident_to_list, since at least 2024-08), which the fallback matches; older or hand-added rows may hold plain text (TASK-73 shows the rendered "#slug"), which it cannot. A legacy incident whose row is not matched would get a second, appended row: a duplicate in the metrics. Guard: an apply refuses (no write, failure "unmatched_rows_with_appends") when the plan appends rows for records while rows stay unmatched; the dry run lists both (row numbers; ids and declared dates, no titles). The repair is by hand: write the incident id into column F of the right row (the job keys it from then on), or confirm the row is not an incident and delete it. This adds a guard; it relaxes none.

OQ4 split. Rulings: TASK-145.12.1 R1 says the fallback is "deleted by TASK-145.12.3"; the size gate's expand/contract rule puts a contract step that waits on a production run in its own PR; the dead-code rule deletes code in the task that touches it. Precedent: deletions gated on a production report went to TASK-145.13 (Migration rule 7, the item bridge and job; AC #10, the roles bridge). Upcoming: TASK-145.13 waits on 18.L12 and Stack M, so it is weeks away and already large. Recommended: (a) subtask TASK-145.12.5 (row 18.L11b.1), a small PR from main once the production apply report is recorded: keeps R1, removes the code as soon as no row needs it; AC #2 here becomes "every rebuilt row carries the incident id in column F; rows found by the channel fallback gain it". Alternative (b): an AC on TASK-145.13: one PR fewer, the fallback stays (unused) until the contract task.

Scope changes proposed (applied on approval): TASK-145.12.3 AC #1 adds "registered daily while its mode is not off; the apply refuses when it would append rows while rows stay unmatched"; AC #2 reworded (OQ4); AC #3 adds "the projected range is protected after the first production apply" (human); TASK-145.12.5 created (dep 145.12.3, parent 145.12); TASK-165.7 note: drill/verification rows leave the list through the rebuild's row selection (D3), planned with AC #6; TASK-165.3 note: an embargoed incident's row follows the same path; TASK-34 note: the outbox leaves the daily rebuild in place as the reconcile. ADR lines: workplace-systems.md rule 5 (standing reconcile, read-only, protection) and its Changes; incident-management.md :58 unchanged except the D5 limit. Size: +~20 lines for the guard.

## Human runs (AC #3), after merge and deploy
Local first: the Codespace dev sheet (INCIDENT_CORE__LIST_SHEET_ID), list_rebuild_mode dry_run then apply in a local.toml edit that is not committed, schedule set a few minutes ahead; read the report; check A5 on the sheet. Production: config PR (production.toml [incident_response] list_rebuild_mode = "dry_run", list_rebuild_schedule set an hour after the expected deploy); read the incident_list_rebuild_report event (Logs Insights: filter @message like /incident_list_rebuild_report/); then a PR for "apply" (and the schedule back to the default, or the OQ2 (b) off PR after it). Notes record each report. A user announcement goes to the sheet's users before the production apply (what changes in the sheet).

## Plan v3 delta (2026-12-07, human: D1-D6 approved as recommended)

The list sheet's F to J are start-of-impact, detection, end-of-impact, TTR and TTD, a projection of the record; TASK-145.12.1 had read F as free and keyed rows there. TASK-145.12.6 (row 18.L11.2, a new Stack L2 layer below this one) moves the key to K and writes F to J. This task is reworked above it:
- plan_rebuild: rows are eleven cells; matching by K, else (empty K) by an incident id in F, else (empty K and F) by channel in E; kept_ids match K or an id in F; duplicates: K = a placed id, or empty K with F = a placed id, or empty K and F on a placed channel; changed_cells counts eleven columns.
- Adapter: reads Sheet1!A:K; the staging tab has eleven columns; validation, the copyPaste blocks and the clears span A:K; appended rows' column A date format as today (F to H are parsed by USER_ENTERED).
- In-memory fake and tests: eleven cells; new cases: an id in F moves to K, a stray id in F on a row that is also found by K is cleared as a duplicate, F to J rewritten from the record.
- The previous AC #5 (id in F) is replaced by the new AC #5. ACs #1 and #3 are unchecked until the rework passes them again; AC #4 stands (rule 5 is unchanged; TASK-145.12.6 adds the column names).
- Delivery: #1940 is rebased onto the 18.L11.2 layer (bundle) or, if gh stack cannot insert below it, closed and reopened above it.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implemented on stack-l2/task-145.12.3-list-rebuild (row 18.L11b, above #1935).
- core: list_rows.plan_rebuild and ListRebuildPlan (rows keyed by F, else by channel among rows with an empty F; rewritten only when a cell differs; duplicates cleared; unkeyed rows left and listed; blocked = appends while rows stay unmatched). google_sheets: GoogleSheetsIncidentListProjection.rebuild reads Sheet1!A:F once, stages the rows in the hidden tab incident-list-rebuild, reads them back, then one spreadsheets.batchUpdate (num_retries=0) appends rows if needed, pastes each contiguous block (PASTE_FORMULA), clears duplicates, formats appended dates and deletes the staging tab. api: IncidentListRebuild, get_incident_list_rebuild, IncidentScan, ListRebuildPlan. store: IncidentStore.read_all(max_items) over RecordStore.read_all, naming unreadable items.
- response: service/list_rebuild.rebuild_incident_list (skips unreadable and non-Slack incidents into kept_ids, sorts by declared_at then id, logs incident_list_rebuild_report); entrypoints/list_rebuild.run_list_rebuild; plugin registers the leased daily job incident_list_rebuild unless [incident_response] list_rebuild_mode is off (default off; schedule 07:00 UTC; lease 600 s).
- ADRs: workplace-systems.md rule 5 (standing scheduled reconcile, one-day bound, dry run first, read-only with the range protected, rows kept in place); incident-management.md (ports, job, the race between read and swap); outbound-clients.md (num_retries=0 exception now ten Google writes). READMEs updated.
- mypy: 30 errors remain in this environment in files the branch does not touch (infrastructure/i18n, modules/webhooks, modules/role, core/adapters/google_calendar.py); the identical 30 errors appear at the base commit 28b14fb4 in a throwaway clone, so none are new.
- AC #2 is open: the human runs (local dry run and apply on the dev sheet, production dry_run then apply, protecting Sheet1). The task stays In Progress after the PR until the user confirms them.

Gates: ruff clean; make check-import-contracts (16 kept), check-settings-key-ownership, check-package-shape, check-test-seams (41/4), check-task-references, check-fake-coverage OK; mypy 30 errors in 9 files, identical to 28b14fb4; pytest tests --ignore=tests/smoke: 9339 passed (under the shared lock).

2026-12-07 rework (plan v3 delta, human-approved), rebased onto TASK-145.12.6 (18.L11.2) in a throwaway clone, delivered as a bundle:
- plan_rebuild over eleven cells: K, else (empty K) an id in F (counted found_by_f; the id moves to K), else (empty K and F) the channel; kept_ids match K or, with K empty, F; duplicates by K, by an id in F, or by channel; a row whose F holds a non-id value is unmatched (blocks appends). ListRebuildPlan gains found_by_f; changed_cells has eleven columns; the report logs found_by_f and changed cells A-K.
- Adapter: reads Sheet1!A:K; staging tab eleven columns; validation reads K; the swap adds, per pasted block, repeatCell number formats F-H yyyy-mm-dd hh:mm (DATE_TIME) and I-J [h]:mm (TIME), so the FORMATTED_STRING read of the next run compares equal to what list_row writes (otherwise every live-written row would count as changed daily).
- Tests: plan (15), adapter rebuild (14, incl. the F-to-K move and the formats), parity (incl. the F-to-K move), run and job tests on eleven cells.
- Docs: response/README.md List rebuild (lookup order, formats, report field); the ADR lines merged with TASK-145.12.6's.

Gates after the rework (clone at the reworked head, venv /workspace/app/.venv): ruff clean; make check-import-contracts (16 kept), check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references, check-fake-coverage OK; mypy: the identical 30 errors as at 28b14fb4 (one new typeddict error from the format helper fixed with a Literal); pytest tests --ignore=tests/smoke: 9369 passed (under the shared lock). AC #2 stays open (human runs and Sheet1 protection).

2026-12-08 (Copilot review on #1940): the staging tab's add batch now sets the planned rows' formats as Sheet1 has them (A yyyy-mm-dd, F-H DATE_TIME yyyy-mm-dd hh:mm, I-J TIME [h]:mm) under an id the run picks (one above the highest tab id), and the read-back (FORMULA, dateTimeRenderOption FORMATTED_STRING, as Sheet1 is read) must equal every planned cell, so a blanked or altered cell stops the run before the swap. Any apply that is not blocked deletes a staging tab an earlier run left, in its swap (or alone when nothing else changes); a dry run and a blocked apply leave it. TASK-145.12.5's description and AC #1 now name column K.

2026-12-08 gates for the review commit (on 1851f2ab + the fix): ruff clean; mypy 30 errors in 9 files (baseline, none in touched files); pytest tests --ignore=tests/smoke 9498 passed.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-07T18:37:00Z

---

2026-12-07 (human): plan v2 APPROVED as recommended. OQ1: people have edited the sheet by hand but must not; the list is the bot's (keyed rows overwritten; unmatched rows left and listed). OQ2 (a): standing daily apply at 07:00 UTC, workplace-systems.md rule 5 line, Sheet1 protected by hand after the first production apply. OQ3: settled by TASK-145.12.1 R6 and AC #1 (content swap into Sheet1, positions kept). New guard: an apply refuses when it would append rows while rows stay unmatched. OQ4 (a): the channel-id fallback deletion is TASK-145.12.3.1 (row 18.L11b.1), a PR from main once the production apply report is recorded. ACs rewritten accordingly (AC #5 added: the ADR line).

---

created: 2026-12-07T18:38:00Z

---

Correction: the CLI numbered the fallback-deletion subtask TASK-145.12.5 (sibling under TASK-145.12), not 145.12.3.1; row 18.L11b.1.

---
<!-- COMMENTS:END -->
