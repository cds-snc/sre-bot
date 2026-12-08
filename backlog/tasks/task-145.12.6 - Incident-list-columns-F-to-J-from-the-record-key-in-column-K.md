---
id: TASK-145.12.6
title: Incident list columns F to J from the record, key in column K
status: In Progress
assignee: []
created_date: '2026-12-07T21:00:00Z'
updated_date: '2026-12-08T14:19:00Z'
labels:
  - incident
  - features
dependencies: []
references:
  - decisions/workplace-systems.md
  - decisions/incident-management.md
parent_task_id: TASK-145.12
priority: high
ordinal: 571000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Row 18.L11.2 (Stack L2, between 18.L11.1 #1935 and 18.L11b #1940). TASK-145.12.1 (#1856, deployed 2026-11-16) put the incident id in column F, read as a free new column. The list sheet's headers are: A Date, B Name, C Team, D Status, E Channel, F start-of-impact time, G detection time, H end-of-impact time, I ttr (time to recovery), J ttd (time to detect). Nothing is filled by hand (human, 2026-12-07): F to J are a projection of the record's impact_started_at, detected_at and impact_ended_at, which the legacy writer never wrote. Since 2026-11-16 every declared row, and every legacy row whose status changed, carries the id in F. This task moves the key to a new column K (header 'Incident id', visible), writes F to J from the record, rewrites the row when a time field changes, and finds rows by K, then by an id in F (rows written since 2026-11-16), then by the channel in E. Production-changing: merges alone. Rulings D1-D6 approved by the human on 2026-12-07.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 list_row writes eleven cells: A-E unchanged; F impact_started_at, G detected_at, H impact_ended_at as YYYY-MM-DD HH:MM UTC (empty when unset); I = H - F and J = G - F as elapsed H:MM (empty when either end is unset or the result is negative); K the incident id
- [x] #2 Rows are found by K; a row with an empty K is found by an incident id in F, then by the channel in E; a row found by a fallback is rewritten in full (A:K), which moves the id from F to K; a row found by K gets only D on a status change
- [x] #3 update_fields rewrites the list row after the record write when a time field changes (a list follower, never rolling the record back); the modal's reply names a failed list write
- [x] #4 The in-memory fake and the Sheets adapter keep parity; the legacy surface pins name the new cells
- [x] #5 Docs: list_rows module docstring, features/incident/README.md list sheet row, workplace-systems.md rule 5 example names the eleven columns, Changes lines in workplace-systems.md and incident-management.md recording that F was misread as free
- [x] #6 ruff, mypy (no new errors in touched files), make check-import-contracts, check-package-shape, check-test-seams, check-settings-key-ownership, check-task-references and pytest tests --ignore=tests/smoke pass
- [ ] #7 Human: K1 reads 'Incident id' before the deploy; after the deploy the next declare's row has the id in K and an empty F
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Row 18.L11.2, Stack L2, a new layer between 18.L11.1 (#1935) and 18.L11b (#1940). Production-changing (the live list writer): merges alone, one git revert.

## Context

- The list sheet's headers (human, 2026-12-07): A Date, B Name, C Team, D Status, E Channel, F start-of-impact time, G detection time, H end-of-impact time, I ttr (time to recovery), J ttd (time to detect). Nothing is filled by hand.
- TASK-145.12.1 (#1856, deployed 2026-11-16) read F as a free column and keys rows by the id there. Since then every declared row, and every legacy row whose status changed, carries the id in F (seen in production: `2026-11-30 | testing cutover | | Open | #2026-11-30-testing-cutover | ac437a86-...`).
- No value was overwritten: the writer writes F only when it is empty or already holds the id (row_index_for).
- The record already holds the three times (core/domain.py: impact_started_at, detected_at, impact_ended_at); the update modal sets them through update_fields.

## Decisions (approved by the human, 2026-12-07, as recommended)

- **D1, columns:** F, G and H come from the record as `YYYY-MM-DD HH:MM` in UTC; I = H - F and J = G - F, computed by the bot; every cell is empty when its input is unset. The bot writes values, not sheet formulas, so each cell is a function of the record.
- **D2, key:** the key moves to a new column K, header "Incident id", left visible. Per-row developer metadata is rejected: the Sheets metadata guide caps it at "30,000 characters" per spreadsheet (about 640 rows at ~47 characters each), and the guide states nothing about how row metadata behaves on a sort. Once Sheet1 is protected (TASK-145.12.3), nobody sorts or types over K.
- **D3, lookup:** a row is found by K; a row with an empty K is found by an incident id in F (rows written since 2026-11-16), then by the channel in E (legacy rows). TASK-145.12.5 deletes both fallbacks.
- **D4, writer:** declares and status changes write A to K. A change to a time field also rewrites the row (a list follower in update_fields). This slice merges alone.
- **D5, rebuild:** belongs to TASK-145.12.3 (#1940, reworked above this layer).
- **D6, docs:** the docs listed under Documentation below.

## Elapsed format (I, J)

`H:MM` with whole hours that may exceed 24 (for example `27:30`), written with USER_ENTERED. Empty when either input is unset or the result is negative.

The human's dev-sheet check (AC #7) confirms Sheets reads it as a duration. If it does not, the fallback is to write it as text. That fallback is one line in `_elapsed`, decided at that check.

## Changes

1. **core/adapters/list_rows.py**
   - `list_row` returns 11 cells: A-E unchanged, then F/G/H through `_when(dt)` (`%Y-%m-%d %H:%M` UTC, or ""), I/J through `_elapsed(start, end)`, and K the id.
   - Rename `row_index_for(incident_id, channel_id, rows)` to read E:K rows. Its search order:
     1. the first row whose K equals the id;
     2. else the first row with an empty K whose F equals the id;
     3. else the first row with an empty K and an empty F whose E names the channel. A legacy row's F is empty: nobody fills it.

     It returns `(row, fallback)`. The module docstring names the eleven columns.
2. **core/adapters/google_sheets.py `_write_row`**
   - Reads `Sheet1!E:K` (FORMULA).
   - A miss appends the 11-cell row (A:A, INSERT_ROWS, num_retries=0, as today).
   - A full write or any fallback match updates `A{n}:K{n}`.
   - A status-only write on a K match updates only D.
   - The rebuild code in #1940 is not on this layer.
3. **core/adapters/in_memory.py `InMemoryIncidentListProjection`:** the same rules over 11-cell rows. `rows` stays the observable state.
4. **response/service/fields.py**
   - `update_fields(...)` gains `projection: IncidentListProjection`.
   - After the record write, when `changes` names `impact_started_at`, `detected_at` or `impact_ended_at`, it calls `projection.append_row(written.data)`, a full upsert by ruling R6 of TASK-145.12.1.
   - Otherwise the list stage is SKIPPED.
   - `FieldsChange` gains `projection: StageResult`. A failed list write logs `incident_fields_stage_failed stage=projection` and never rolls back.
5. **response/entrypoints/slack_show.py**
   - Passes `providers.incident_list_projection()`.
   - `_channel_lines` becomes `_fields_lines(projection, channel)`, adding `show.projection_failed` when the list write failed.
   - Locale key `show.projection_failed` in incident_response.en-US.yml and fr-FR.yml: "Couldn't update the incident list." / "Impossible de mettre à jour la liste des incidents."

## Tests (TDD, failing first)

- `test_incident_core_list_rows_format.py`:
  - eleven cells;
  - UTC formatting of F/G/H, and empty cells;
  - I/J values: `27:30`, under an hour `0:05`, a negative result gives empty, a missing input gives empty;
  - the lookup: K wins, the F-id fallback, the channel fallback only with empty K and F, the header never matches.
- `test_incident_core_list_projection_append_row.py` and `test_incident_core_list_projection_update_status.py`:
  - A:K writes;
  - a fallback row is rewritten in full, moving the id from F to K;
  - a K match on a status change writes D only.
- `test_incident_core_list_projection_protocol_parity.py`, `..._errors.py`, `test_incident_core_slack_conversation_link.py`: updated to 11 cells.
- `tests/factories/incident_list_sheet.py`: HEADER gains the F-K names; rows padded to 11.
- `test_incident_response_fields_update.py`:
  - a time change writes the row;
  - a severity change skips the list;
  - a failed list write keeps the record and reports it.
- The show entrypoint test: a failed list write gives the reply line.
- The legacy surface pins that observe sheet rows (declare, status, field update): new cell expectations.
- `test_incident_response_declare_run.py`: 11 cells.

## Documentation

- `features/incident/README.md`: the list sheet row.
- `decisions/workplace-systems.md`: the rule 5 example names the incident list's eleven columns and its key column.
- Changes lines in workplace-systems.md and incident-management.md: F was misread as free; the key moves to K; F to J are projected from the record.
- TASK-145.12.5's description: say K, not F.

## Size and risk

- About 150 production lines and 8 production files. Tests are heavier (about 12 files). This is under the gate.
- Blast radius: the live list writes only.
  - A wrong lookup appends a duplicate row. The rebuild clears duplicates, and the duplicate cases are pinned by tests.
  - A rollback is one git revert. Rows written under K are then found by the restored F-based lookup only through the channel fallback, since their F holds a time, not the id. They could gain a duplicate until the reworked rebuild runs.
- Stack mechanics are decided and rehearsed at implementation in a throwaway clone. If gh stack cannot insert a layer below an open one, #1940 is closed and reopened above this layer.

## Human steps

1. Before the deploy: type "Incident id" in K1.
2. After the deploy: the next declare's row has the id in K and an empty F (AC #7).
3. Locally on the dev sheet: set a start and an end time in the modal, and check that I renders as a duration.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-07: plan approved by the human as recommended; K1 'Incident id' typed in the production sheet by the human (AC #7 first half).

Implemented in a throwaway clone on stack-l2/task-145.12.6-list-columns at 28b14fb4 (#1935's head), delivered as a bundle:
- list_rows.list_row writes eleven cells (F-H UTC YYYY-MM-DD HH:MM, I/J elapsed H:MM, empty on a missing input or a negative result, K the id); row_index_for reads E:K: K, else (empty K) an id in F, else (empty K and F) the channel in E; the header row never matches.
- google_sheets._write_row reads E:K; a status change on a K match writes D only; any fallback match or full write updates A:K (rekeying the row); a miss appends A:K (num_retries=0 as before). The in-memory fake finds rows with the same row_index_for.
- response/service/fields.update_fields takes the IncidentListProjection; after the record write, a change naming impact_started_at, detected_at or impact_ended_at calls append_row (upsert), else the list stage is SKIPPED (not_listed); order record, list, channel; FieldsChange.projection. slack_show passes the provider and replies show.projection_failed (en-US and fr-FR: 'The change was saved, but it couldn't be written to the incident list.').
- Tests: list rows format (eleven cells, times, durations, lookup order), append_row and update_status (A:K, fallback rewrite, D only on K), parity (a time change rewrites the row), fields update (each time, skip, failure, order), show entrypoint (time writes the row, failure line), legacy surface pins (K index; impact times and durations pinned on the field update surface), declare tests (K).
- Docs: list_rows/google_sheets docstrings, features/incident/README.md list row, response/README.md Show and update, workplace-systems.md rule 5 (key column, the eleven columns) and Changes, incident-management.md (core/ list projection) and Changes.
- Gates (clone, venv /workspace/app/.venv): ruff clean; make check-import-contracts (16 kept), check-settings-key-ownership, check-package-shape, check-test-seams (41/4), check-task-references, check-fake-coverage OK; mypy: the identical 30 errors as at 28b14fb4.

pytest tests --ignore=tests/smoke on the layer (clone, under the shared lock): 9307 passed. AC #7 is the human's: K1 typed 2026-12-07; after the deploy the next declare's row has the id in K and an empty F. The task stays In Progress until then.

2026-12-08, Copilot review on #1942 (two threads):
- Overlapping writes: a time change rewrote A:K from its copy of the incident, so an older copy could put back a status a later change had written to D. IncidentListProjection gains update_times(incident): on a row keyed in K it writes F:J only (a fallback match still rewrites A:K and keys it; no row appends); update_fields calls it instead of append_row. A status change already writes D only, so writes of different changes never overwrite each other. Two time writes landing out of order still leave the older times until the next time write or the daily rebuild (18.L11b), recorded in workplace-systems.md rule 5; a per-incident lease around commit and write was not added (same-incident time edits within a second are rare, and the rebuild bounds the staleness).
- Duration display: every write that puts values in F:J now sets that row's number formats (F-H DATE_TIME yyyy-mm-dd hh:mm, I-J TIME [h]:mm) with one spreadsheets.batchUpdate of repeatCell requests on Sheet1's tab id (read with spreadsheets.get); a D-only write sets none. _time_formats moves down from 18.L11b.
- Tests: update_times adapter suite (F:J only, a newer status kept, fallback rewrite, append, formats on keyed/fallback/appended rows, tab id read), parity (interleaving both orders, unknown incident), append_row and update_status format pins, fields update (update_times called; a status in D kept), boundaries (three methods).
- Gates (clone): ruff clean; make checks OK; mypy the identical 30 in 9 files; incident and integration tests 4345 passed.
<!-- SECTION:NOTES:END -->
