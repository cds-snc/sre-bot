---
id: TASK-83.3
title: >-
  Provision the people table in Terraform and the devcontainer, with no
  application consumer
status: Done
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-17T16:14:00Z'
labels:
  - identity
  - storage
dependencies:
  - TASK-83.1
references:
  - terraform/dynamodb.tf
  - terraform/iam.tf
  - .devcontainer/dynamodb-create.sh
  - https://github.com/cds-snc/sre-bot/issues/1627
parent_task_id: TASK-83
priority: medium
ordinal: 170000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Option A in decisions/people-and-accounts.md stores people, accounts and links in a dedicated DynamoDB table owned by the people capability package. Shipping the table on its own first keeps the infrastructure change reviewable and reversible before any code reads or writes it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 terraform/dynamodb.tf defines the people table, following the file's existing conventions
- [x] #2 The key design supports these access patterns without scans: get a person by id; get an account by (system, tenant, account_id); list a person's accounts and links; claim an account for exactly one person
- [x] #3 The task role reaches the new table through local.dynamodb_table_arns only (table ARN, no index wildcard, no new action), as decisions/deployment.md Tables requires (reworded 2026-12-17, plan D5, human)
- [x] #4 The devcontainer creates the table locally
- [x] #5 No application code reads or writes the table yet
- [x] #6 The key design also supports getting an identity by (idp, tenant, subject) and claiming an identity for exactly one person in the same atomic write as its link, as people-and-accounts.md Records requires (AC #2 lists accounts only; added 2026-12-09, program-scope people review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
# TASK-83.3 plan v1: provision the people table (terraform, devcontainer), no consumer

Status: proposed 2026-12-17, awaiting human approval. Moves into the task with `backlog task edit 83.3 --plan` on branch task-83.3-people-table once approved.

## 0. Program-scope assessment (per decision)

Sources surveyed: every ADR in decisions/; doc-11, doc-15, the open stack handoffs (doc-17..20) and backlog/drafts (draft-15); TASK-83 and every child (83.4-83.18), 119, 116.1, 129 (archive), 165.2 plan, 165.2.5-.7, prior table tasks (27.4, 37.2.4, 145.5.1, 145.7.3, 178.1, 201, 205.1, 224, 83.2); terraform/dynamodb.tf, terraform/iam.tf, .devcontainer/dynamodb-create.sh, contracts/records, the existing drift tests; vendor docs (cited below, read 2026-12-17).

### D1. One table, not one per entity
- ADR: decisions/people-and-accounts.md:84 "People, identities, accounts and links live in **a dedicated table** owned by the people capability"; decisions/cloud-portability.md:21 (rule 4, 2026-12-17): write_atomically spans the tables of one store; "Cosmos DB transactional batches and Azure Table entity group transactions reach only one partition ... so a move there keeps the tables written together on PostgreSQL or re-keys them into one partition". No ADR picks single-table vs per-entity beyond :84 (gap in method, not in outcome).
- Prior: one table per capability or feature (incidents, timeline, bindings, inbox, managed content); TASK-83.2 D1 (cross-table atomic write allowed).
- Upcoming: 83.4 (store), 83.5/83.6/83.13 (imports), 83.7/83.14 (link removal, joins), 165.2.6 (incident members: its own table, incident side).
- Practice: TransactWriteItems "can target items in different tables" (100 actions, 4 MB) [1], so the layout does not change atomicity on DynamoDB. AWS: single-table suits access patterns that "query multiple entity types together" with data locality; multi-table is "good and sufficient" when nothing is queried together [2]. Cosmos transactional batch: same partition key in one container, 100 ops, 2 MB [3]; Cosmos unique keys are "scoped to a logical partition" [4]; Azure Table entity group transactions: one table, one PartitionKey, 100 entities [5]. Consequence: **no layout, single or multi-table, makes "claim an identity globally + link it to a person" one Cosmos or Azure Table transaction**: the claim is keyed by the identity, the link by the person. PostgreSQL does it with UNIQUE constraints in one transaction under either layout [6]. Not stated by [1]-[6]: any uniqueness pattern (an AWS blog on constraint items was located but its body did not load, so it is not cited).
- Recommendation: **one table, `sre_bot_people`**, as the ADR says. The person's links sit in the person's partition, so "list a person's accounts and links" is a strongly consistent table-key query (cloud-portability.md:29), which joins and unlinks need; one ARN, one backup entry, one local table, one drift test. Portability is unchanged from rule 4 (PostgreSQL or re-key), so no ADR fix; D7 adds one sentence recording the layout.
- Scope changes: none.

### D2. Key attributes `pk` and `sk` (strings), and the layout 83.4 writes
- ADR: gap. No ADR sets key attribute names or formats. Existing names differ (terraform/dynamodb.tf: `id`, `item_key`/`version_key`, `PK`/`SK`, `incident_id`/`entry_key`); reliability.md:18 uses `attribute_not_exists(pk)`. workplace-systems.md:46: every stored reference records system and tenant with the vendor id.
- Prior: generic names where a table holds several item kinds (status updates `PK`/`SK`, access `PK`/`SK`); TASK-145.5 ISO-8601 sort values.
- Upcoming: 83.4 owns the key encoding (code); 83.3 fixes only the attribute names and types.
- Practice: an overloaded table uses generic key names because each item kind puts a different value in them [2].
- Recommendation: `hash_key = "pk"`, `range_key = "sk"`, both `S`, lowercase as reliability.md:18. The layout this enables, for 83.4 to adopt (formats and escaping are 83.4's):

  | Item | pk | sk | Serves |
  | --- | --- | --- | --- |
  | Person (profile, status, `merged_into`) | `person#<id>` | `person` | person by id (get) |
  | Link to an identity | `person#<id>` | `identity#<idp>#<tenant>#<subject>` | list a person's identities and links (query, begins_with) |
  | Link to an account | `person#<id>` | `account#<platform>#<tenant>#<account_id>` | list a person's accounts and links |
  | Home per service kind | `person#<id>` | `home#<kind>` | chat/calendar/files home |
  | Join record (what moved) | `person#<survivor>` | `join#<ISO-8601>#<absorbed id>` | unjoin moves exactly that back (83.14, 83.7) |
  | Identity claim | `identity#<idp>#<tenant>` | `<subject>` | identity by (idp, tenant, subject) (get); every identity of a tenant (query) for 83.5/83.13 deactivation |
  | Account claim (incl. unlinked) | `account#<platform>#<tenant>` | `<account_id>` | account by key (get); a workspace's accounts (query) for 83.6 |
  | Account alias claim | `account#<platform>#<tenant>` | `<old id>` with `alias_of` | Slack id change on Enterprise migration (83.6) |

  Claim (AC #2, AC #6): one write_atomically of Put claim (`MustNotExist`) + Put link (`MustNotExist`); a second claimant fails with a conflict and writes nothing. 83.16's concurrent first requests resolve the same way. A join (83.14) updates each moved claim's `person_id` with `Expected` = the absorbed person, puts the survivor's links and the join record, and updates the absorbed person to a tombstone; a person has a handful of identities and accounts, far under 100 writes.
- Scope changes: 83.4 notes get this layout as its input (it may refine formats; a change to `pk`/`sk` names or types would be a 83.3 follow-up PR).

### D3. No global secondary index now; each one lands before its reader
- ADR: cloud-portability.md:27 (lookups go through a declared index, never read_all), :29 (index reads may lag); deployment.md:33 (the devcontainer script adds a missing index to an existing volume). people-and-accounts.md:42 "Emails ... used for display and lookup. They are never keys": an email index is permitted, not decided (open, not a conflict: lookup is not a key).
- Prior: GSIs project ALL (TASK-145.5.1:34); the IAM index statement names each table's `/index/*` by hand (iam.tf:58-62, TASK-152).
- Upcoming: every AC #2/#6 pattern and 83.5's "every identity of a tenant" are served by the table key (D2), so no index is needed through 83.5. Candidates: 83.6 `sso_email` ("matched exactly one active identity", :51): an email index on identity claims or a Directory lookup by email; 83.17 "inactive past retention": a query of each tenant's identity partition suffices at the organisation's size, or a sparse index.
- Practice: a GSI is eventually consistent and cannot enforce uniqueness ("key values ... do not need to be unique") [7], so no claim may rely on one.
- Recommendation: none in 83.3 (no reader; anti-dead-code, cloud-portability.md:31). An index ships in a terraform change merged and applied **before** the code that queries it (image deploy and terraform apply both run on merge), with its IAM `/index/*` line, local copy and drift test.
- Scope changes: 83.6 note: decide the email lookup (index vs Directory) at planning; if an index, a terraform-first PR. 83.17 note: same rule.

### D4. Protection, recovery, backup, encryption, expiry, streams
- ADR: deployment.md:31 (deletion protection and PITR on a new table; window at most the data's retention), :32 (ARN in `local.dynamodb_table_arns`; exclusion only when items expire before 30 days), :29 (on-demand under the ceilings); people-and-accounts.md:41 (retention scrub is a job, 83.17), :108 (personal data); reliability.md:12/:17 (no Streams for correctness). Encryption: gap (no table-level KMS rule; security.md:46 covers webhook secrets only).
- Prior: incident tables PITR 35 and backed up (test_incident_core_tables_capacity_declaration.py); managed_content_expiring excluded because its personal data must not outlive expiry (dynamodb.tf:566-568).
- Upcoming: 83.17 scrubs attributes after a retention period the privacy office has not set (people-and-accounts.md:136).
- Practice: "All user data stored in Amazon DynamoDB is fully encrypted at rest", AWS-owned key at no charge, and "you can switch between these key types at any time" [8]. Not stated: CloudTrail audit or revocation benefits of a customer key.
- Recommendation: `deletion_protection_enabled = true`; PITR **35 days** (people are kept indefinitely, so the cap is AWS's); **backed up** (30 days, not excluded); AWS-owned encryption as every other table (switchable later without data movement); **no TTL** (retention is a job, not expiry); no stream.
- Scope changes: 83.17 note: a scrub stays in point-in-time recovery up to 35 days and in backups up to 30 days after it runs; the privacy office's retention answer must cover that tail (or 83.17 shortens PITR).

### D5. IAM through the shared table list (AC #3)
- ADR: deployment.md:32 "Every table's ARN goes in `local.dynamodb_table_arns`, which feeds both the task role's table statement and the AWS Backup selection, so a new table cannot be missed in either."
- Prior: every table since 145.5.1 and 37.2.4 (AC #3 there).
- Upcoming: 83.4-83.16 use get, query, put and update through write_atomically (PutItem/UpdateItem per item; iam.tf:38-46 already grants both, no new action: TransactWriteItems is authorised per item). 83.7 unlink needs DeleteItem (granted).
- Practice: least privilege scopes the grant to the resource; the shared statement also grants Scan, which the people store never needs (read_all is never a lookup, cloud-portability.md:27).
- Recommendation: add the ARN to the list (convention, one line); no `/index/*` line (no index). AC #3 is reworded to say what is verifiable: "the task role reaches the new table through `local.dynamodb_table_arns` only (table ARN, no index wildcard, no new action)". Removing Scan per table is a repo-wide hardening question, not this task's.
- Scope changes: AC #3 text.

### D6. Drift tests: terraform declaration now, RecordTable drift with 83.4
- ADR: cloud-portability.md:33 "A RecordTable is declared once in its store's code ... A drift test per table proves the two agree on the key, every declared index and the expiry attribute"; :46; Changes 2026-11-27 (:66). deployment.md:33 (local copy compared by a test), :72 (test_bin_dynamodb_create_matches_terraform.py).
- Prior: incident tables (TASK-145.7.3) and audit/webhooks/managed content: each store's test reads dynamodb.tf as text; TASK-201 compares the local script with every terraform table automatically.
- Upcoming: 83.4 declares the RecordTable (capability not built yet; AC #5 forbids application code here).
- Recommendation: 83.3 adds `app/tests/unit/capabilities/people/test_people_table_declaration.py` pinning the terraform resource (name, `pk`/`sk` S, no index, no TTL, no stream, on-demand ceilings, no fixed capacity, deletion protection, PITR 35, in the table list, not excluded from backups). The local script is covered by the existing TASK-201 test once the block is added. 83.4 gains an AC: its `RecordTable` replaces the literal key in this test (key, indexes, expiry, configured default name), satisfying cloud-portability.md:33.
- Scope changes: 83.4 AC added.

### D7. ADR edits in this PR (#2034 has merged, so people-and-accounts.md is free)
- decisions/people-and-accounts.md:22 Current state: "No person record or `app/capabilities/people/` exists; the people table (`sre_bot_people`, terraform) exists with no reader." The clause on the atomic write stays for 83.4 (doc-11 decision (c)), since #2035 may land after this PR.
- :84 Records gains one sentence: one table keyed `pk`/`sk`; a person's links live in its partition, each identity and account claim in its tenant's partition, so the claim and link span two partitions (DynamoDB and PostgreSQL atomic; see cloud-portability.md rule 4).
- :132 Migration tolerated "no people table and no person record" becomes "no person record".
- Changes entry 2026-12-17 (TASK-83.3).
- deployment.md:72 test list gains the people table test line (it is not in the shared-ADR list; a one-line Checks addition).
- Found, not changed here: managed-content.md:44 ("a marker item in a transaction, which the records contract does not offer") and incident-management.md:36 ("no multi-item transaction until TASK-34") are stale once #2035 merges. managed-content.md:44 goes to 83.4 (records area, Lane B); incident-management.md:36 is a shared ADR: a doc-11 line for Lane A.
- Also for Lane A: TASK-165.2 plan line 148 ("slice 6's revert would delete its table") conflicts with deployment.md:34 (a revert never destroys a protected table); doc-11 line, not touched.

### D8. Scope cascade to upcoming tasks
- 83.7 (first link removal): write_atomically has Put and Update only; unlinking deletes a claim and a link together, so 83.7 adds a guarded delete to the atomic write (or keeps the claim with `person_id` cleared and the link marked removed; decided at 83.7). 83.14's unjoin reuses it.
- 83.4: layout (D2), RecordTable drift AC (D6), managed-content.md:44.
- 83.6 and 83.17: index notes (D3), backup tail (D4).

### D9. Deploy checks, blast radius, rollback
- bin/deploy-checks.zsh **applies**: terraform and the task-role policy change (TASK-83 notes 2026-12-09; doc-11 TASK-177 rule until TASK-164). `pre` before merge, `post` after the apply; no named task check (summary, edge, google do not cover it).
- Blast radius of the apply: (1) creates an empty table, no reader; (2) the task role's DynamoDB statement gains one ARN (a malformed policy would cut every table's access; mitigated by the plan diff showing a one-ARN change); (3) the backup selection gains one ARN; the AWS provider may replace `aws_backup_selection` to do so (assumption A2), a seconds-long gap outside the 06:00 UTC window. No task definition, SSM or env change; the image deploy triggered by the test file carries no code change.
- Rollback: a `git revert` does not apply cleanly: terraform refuses to destroy a protected table (deployment.md:34). The table is harmless while empty, so the rollback for a bad IAM or backup change is a forward PR restoring that line; full removal is a PR taking the ARN out with a `removed { lifecycle { destroy = false } }` block, then a human deletes the empty table.

### D10. Branch independence
TASK-83.3 needs none of #2035's code: branch from origin/main (5f182f4f) now; it can merge before or after #2035.

## 1. Ordered steps (TDD)
1. Failing test `app/tests/unit/capabilities/people/__init__.py` + `test_people_table_declaration.py` (test matrix below). Run it: fails (no resource).
2. `terraform/dynamodb.tf`: `resource "aws_dynamodb_table" "sre_bot_people"` after `sre_bot_managed_content_expiring`, with a header comment (what it holds, personal data, retention by job not TTL); the ARN in `local.dynamodb_table_arns`. `terraform fmt`.
3. `.devcontainer/dynamodb-create.sh`: a `table_exists sre_bot_people || create-table` block (pk S, sk S, no index), as the managed content block.
4. Run the new test and `tests/integration/bin/test_bin_dynamodb_create_matches_terraform.py`, plus the incident/webhooks capacity declaration tests (shared file).
5. ADR edits (D7); task edits via CLI (AC #3 text, plan, notes on 83.4, 83.6, 83.7, 83.17; 83.4 new AC).
6. Gates: ruff, targeted tests, the seven make checks, full mypy once under flock.

## 2. AC traceability
| AC | Step | Test |
| --- | --- | --- |
| #1 table follows conventions | 2 | test_the_table_is_on_demand_under_the_ceilings_with_no_fixed_capacity, test_the_table_is_protected_and_recoverable_for_35_days |
| #2 access patterns without scans | 2 (D2 layout) | test_the_table_is_keyed_by_string_pk_and_sk_under_its_name (pk/sk admit every D2 get and query); behaviour proven in 83.4's store conformance |
| #3 least privilege | 2 (list) | test_the_table_is_backed_up_and_reachable_through_the_table_list |
| #4 local table | 3 | test_bin_dynamodb_create_matches_terraform.py (existing, now covers it) |
| #5 no consumer | - | review + `rg sre_bot_people app/ --glob '!tests/**'` empty |
| #6 identity by key, claim with link | 2 (D2) | as #2 |

## 3. Test matrix (test_people_table_declaration.py, reads terraform as text)
- keyed by `pk` (hash) and `sk` (range), both declared `S`, name `sre_bot_people`;
- declares no global or local secondary index, no `ttl`, no `stream_enabled`;
- `PAY_PER_REQUEST` with `on_demand_throughput` from the two ceiling variables, no `read_capacity`/`write_capacity`;
- `deletion_protection_enabled = true`; PITR enabled, 35 days;
- ARN in `dynamodb_table_arns`, absent from `dynamodb_backup_excluded_arns`, absent from iam.tf's index statement.
Failure case: each assertion names the missing setting. Boundary: none (declarative). Authorization: IAM via the list.

## 4. Assumptions and doubts
- A1 `make check-package-shape` and `make check-test-seams` accept `tests/unit/capabilities/people/` before the package exists. Verify by running both after step 1; fallback `tests/unit/terraform/`.
- A2 adding an ARN may replace `aws_backup_selection` (the registry page did not render). Verify in the PR's terraform plan comment; prior table PRs did the same.
- A3 the IAM policy stays under its size limit with one more ARN (14 table ARNs today). Verify in the plan output.
- A4 `#` never occurs inside an idp, platform, tenant or id (Backstage issuer URLs and entity refs contain `:` and `/` only). 83.4 owns the escaping; it does not affect 83.3.
- A5 the organisation's population (thousands) keeps a tenant's claim partition far below DynamoDB's per-partition limits; DynamoDB splits hot partitions by sort key. Cosmos's 20 GB logical-partition cap applies only after a move (not re-read today).

## 5. Blast radius and rollback
D9. Ordering: none (no consumer). One PR; a revert does not restore by itself (protected table); forward fix as D9.

## 6. Domain-model evolution
| Scenario | Cardinality | Layout answer |
| --- | --- | --- |
| One IdP, one person, one identity | person 1 : identity 1 | person item + link + claim |
| Person with Slack, Backstage, Teams accounts | 1 : n accounts | n links in the person partition, n claims in tenant partitions |
| Same human in Google and Entra, before join | 2 people | two partitions; suggestion only |
| Join | 2 -> 1 + tombstone | claims' person_id updated with Expected, links moved, join record; < 100 writes |
| Unjoin | 1 -> 2 | join record lists what moved; needs guarded delete (83.7, D8) |
| Slack id change (Enterprise) | account 1 : n ids | alias claims in the same tenant partition |
| Unlinked account | account 0..1 person | claim item without person_id, no link |
| Inactive person, scrubbed | keys kept | person item keeps id and status; claims and links stay |
| Second IdP tenant | n tenants | claim partition per (idp, tenant) |
Compatibility: no item exists yet; 83.4 may change formats freely until 83.5 writes in production. The attribute names `pk`/`sk` are fixed by the table (changing them means a new table).

## Size
Production: terraform ~25 lines (1 file), script ~12 lines (1 file), ADRs ~8 lines (2 files). Tests ~90 lines. Under the gate; size exception for TASK-83 children exists anyway.

## Sources (read 2026-12-17)
[1] https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_TransactWriteItems.html
[2] https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/data-modeling-foundations.html
[3] https://learn.microsoft.com/en-us/azure/cosmos-db/transactional-batch
[4] https://learn.microsoft.com/en-us/azure/cosmos-db/unique-keys
[5] https://learn.microsoft.com/en-us/rest/api/storageservices/performing-entity-group-transactions
[6] https://www.postgresql.org/docs/current/ddl-constraints.html
[7] https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html
[8] https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/EncryptionAtRest.html
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17: plan v1 approved as recommended (D1-D10, human). Implemented on task-83.3-people-table from origin/main 5f182f4f (independent of #2035): sre_bot_people in terraform/dynamodb.tf (pk/sk S, no index, no TTL, no stream, on-demand under the ceilings, deletion protection, PITR 35, ARN in local.dynamodb_table_arns, backed up); .devcontainer/dynamodb-create.sh block; app/tests/unit/capabilities/people/test_people_table_declaration.py (5 tests, written first, failed on the missing table); people-and-accounts.md :22, :84, :132 and a Changes entry; deployment.md Checks line. AC #2/#6 rest on the layout in plan D2 (key reads and table-key queries only); 83.4's store conformance proves the behaviour. AC #5: rg finds sre_bot_people in app/ only in the new test. Deploy: bin/deploy-checks.zsh pre before merge, post after the apply. Checks: A1 confirmed (check_package_shape inspects packages only; test seams police patches only); A2 (backup selection replacement) and A3 (IAM policy size) are read from the PR's terraform plan.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Provisioned sre_bot_people (terraform/dynamodb.tf): one table keyed by string pk and sk, no index, TTL or stream, on-demand under the ceilings, deletion protection, 35 days of PITR, backed up and reached through local.dynamodb_table_arns. The devcontainer creates it locally; test_people_table_declaration.py pins the resource; people-and-accounts.md records the table and its layout. No application code reads or writes it; TASK-83.4 builds the store and its RecordTable drift test.
<!-- SECTION:FINAL_SUMMARY:END -->
