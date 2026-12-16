# Managed content

The one write path of organisation content that its owners change while the app runs
([decisions/managed-content.md](../../../decisions/managed-content.md)). A capability that owns a
managed kind declares a `ManagedKind` (its model, permission, retention and its own object and set
checks) and builds the kind's `ManagedWriter` with `build_managed_writer`. Nothing else writes the
kind's records.

- **Write.** Each change is authorized before anything is read (the kind's permission, or the
  kind's object check for a caller without it, which answers before the proposal's validity), validated against the model, checked against the scope's items with the
  change applied, appended as the item's next version by a conditional create, then audited.
  A write that names the version it was based on (`based_on`) gets one attempt and answers
  `PRECONDITION_FAILED` when the item moved; one that names none re-reads and re-checks up to
  `[managed_content] write_attempts`, then answers `WRITE_CONFLICT`.
- **Versions.** Never updated in place: a deletion is a tombstone version and a restore copies an
  old version through the same checks. An item stops at version 999999.
- **Retention picks the table.** `KeepVersions(count)` kinds live in `versioned_table_name`
  (35 days of recovery, backed up) and keep their last `count` versions; `ExpiresAt(fn)` kinds live
  in `expiring_table_name` (TTL on `expires_at`, 7 days of recovery, no backup).
- **Keys.** The partition is `<owner>/<kind>#<scope>` and the version key `<item id>#v#000001`, so a
  scope and an item's history are each one strongly consistent query. A kind with no natural scope
  uses one fixed scope.
- **Read.** `latest`, `history` and `list_scope` skip expired versions and versions the model cannot
  read (WARNING `managed_content_item_invalid`); a tombstone reads as absent.
- **Export.** `export(scopes)` returns each live item as a provisioned-content YAML file,
  `<owner>/<kind>/<scope>/<id>.yaml` with the `ContentDocument` header (`kind`, `version`, `id`)
  (decisions/provisioned-content.md), leaves out the kind's `non_public` fields
  (decisions/organisation-content.md) and writes no file. Kind names and item ids follow the
  provisioned-content patterns in `contracts/content`.

A model's fields hold no float (the DynamoDB serializer refuses one) and are never named `kind`,
`version` or `id`. Registration through `register_content_kinds` and the per-kind runtime switch come with
TASK-178.3.

## Classification

generic

## Feature consumers

- capabilities.oncall

Prose consumers: the on-call capability's rotation overrides and declared time off are the first
kinds (TASK-221.4.1). Later kinds: webhook instances (TASK-37.8), team playbooks (TASK-165.9) and
the entitlement catalogue (TASK-166).
