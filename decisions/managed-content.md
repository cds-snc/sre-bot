---
status: Accepted
date: 2026-10-28
applies: target
scope: Organisation content stored as records and changed while the app runs: the write path (validation, limits, permission, approval), versions and restore, audit, the read path and its blast-radius controls, schema evolution, export.
---

# Managed Content

## Context

[organisation-content.md](organisation-content.md) sends a content kind to records when its owners change it while processes run. The app already does this once, without rules: legacy webhooks are created from a Slack command and stored in the `webhooks` table, unversioned and unaudited. TASK-165 (team playbooks, incident types), TASK-166 (entitlement catalogue) and the TASK-146 re-cut (self-managed rosters) need it. Records go through the records contract ([cloud-portability.md](cloud-portability.md)), over DynamoDB today. Runtime changes are how large configuration outages start: Cloudflare's of 2025-11-18 came from a generated file that broke a size limit and spread fleet-wide, and its fix treats internally generated configuration as untrusted input ([Cloudflare](https://blog.cloudflare.com/18-november-2025-outage/)); Google Cloud's of 2025-06-12 from a policy with blank fields replicated globally in seconds, with no flag in front of it ([Google Cloud](https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW)).

## Decision

**One admin surface per kind, one write path.** A managed kind is changed through its admin surface (Slack, the API, or both), and every change, whatever the surface, goes through the kind's one write service. Nothing writes the kind's records directly.

**A write is validated before it is stored.**
- The item against the kind's model, the same model the provisioned files use, as Kubernetes validates every custom-resource write against its schema whatever the client ([CRD validation](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/));
- the kind's effective set with the change applied: unique ids, references that resolve, and the kind's limits on item size, item count and rule and template size. A change that would break the set is refused, so no reader ever sees it.

**A write cannot widen a limit that configuration sets.** Where configuration holds an organisation-wide security list, an item may narrow it and never extend it: a webhook instance's `topic_arns` names only topics in accounts on the SNS sender floor's effective list ([security.md](security.md)). The way to admit another account is a pull request to the configuration, whose review is the approval; no second approval path is added.

**A write is authorised.** Each kind declares a permission to change it, deny by default ([authorization.md](authorization.md)); a per-team kind scopes it to the team. A kind may require a second person's approval before a change applies ([approvals.md](approvals.md)), as LaunchDarkly gates flag changes per environment ([approvals](https://launchdarkly.com/docs/home/releases/approvals)); the kind's record says which changes need one.

**A write appends a version.** Records are never updated in place: each change stores the item's next version, and restoring is a new version copying an old one, as Grafana restores a dashboard ([version history](https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/manage-version-history/)). Each kind sets how many versions it keeps. A kind may instead set a time-based expiry for personal data that must not outlive its purpose: every version of an expired item goes and it cannot be restored, as the storage-limitation principle asks ([GDPR art. 5(1)(e)](https://eur-lex.europa.eu/eli/reg/2016/679/oj)). Declared time off ends with its week ([organisation-content.md](organisation-content.md)). The versions of a kind with an expiry live in a table of their own, `sre_bot_managed_content_expiring`: its point-in-time recovery keeps 7 days and no backup holds it, so the last recovery copy of an expired item goes 7 days after its purge, as for the webhook inbox ([deployment.md](deployment.md) Tables). Kinds kept by version count live in `sre_bot_managed_content`, with 35 days of recovery and the 30-day backups. Readers also skip an expired item, since the store's purge runs later. A deletion is a version too (a tombstone), so it can be restored unless the kind's expiry has passed. A version's key is `v#` and its number in six digits (`v#000001`), so keys sort in version order, as the incident status-update keys do (`UPDATE#000001`); an item stops at version 999999, and a write past it is refused and stores nothing. A version is written only if it does not exist yet, so of two concurrent writers of an item one stores the next version and the other is told of the conflict. The latest version is the newest one read, with no copy kept in place ([optimistic locking](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/BestPractices_OptimisticLocking.html)).

**A write is audited.** Each change is an audit event naming who, what (kind, id, version), when, where (the surface), the outcome (applied, refused and why, awaiting approval) and the reason given ([NIST SP 800-53 AU-3](https://csrc.nist.gov/projects/cprt/catalog#/cprt/framework/version/SP_800_53_5_1_1/home?element=AU-03)), in [observability.md](observability.md)'s audit record shape through the audit capability. A refusal for a missing permission is the authorizer's decision event, not a second record. The record follows the write's commit: a failed audit store write is logged at ERROR with the whole record and never undoes the write, until the outbox makes them one write (observability.md). A non-public value is never logged in full.

**Readers treat stored content as untrusted input.** Consumers read through the kind's port on every use or behind a short cache, so replicas agree without coordinating. A stored item that does not validate under the running model is skipped and reported (a log event and a metric), never served. Each kind's managed source has a runtime flag (OpenFeature, [configuration.md](configuration.md)) that switches it off; readers then get only the kind's provisioned items. That is the kill switch Cloudflare and Google added after their outages.

**Schemas evolve expand, then contract, in both directions.** An image rollback does not roll records back, so each record carries its schema version, and a kind's model is compatible both ways across every stored version: the current image reads old records, and the previous image reads what the current one writes (Confluent's `FULL_TRANSITIVE`: [compatibility](https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html)). A field is added optional or defaulted; a field is removed only after a migration has rewritten the stored records and the previous image no longer needs it ([Parallel change](https://martinfowler.com/bliki/ParallelChange.html), [storage version migration](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/storage-version-migration/)).

**Export.** A kind exports its items in its provisioned file format: to seed another deployment, to move an item to files ([organisation-content.md](organisation-content.md)), to review the set, and as a backup readable without the app.

**Not adopted for now: writing changes back to git as pull requests** (Grafana Git Sync). Versions, audit and export cover history and review; revisited when a kind's changes need code-style review.

## Consequences

- People change what they own in flight, and every change is checked, attributable and reversible.
- A bad change is refused at write; a bad stored item is skipped at read; a kind gone wrong is switched off by a flag.
- Cost: each managed kind needs an admin surface, a permission, a version store, an export and a compatibility test.
- Cost: managed content is outside the image's rollback, so schema changes take two deploys to contract.

## Checks

- Test: a write the model or the set check rejects stores nothing and audits the refusal; a write without the permission is refused; a write needing approval does not apply before it.
- Test: every applied write appends a version and an audit event with the AU-3 fields; a restore appends a version; a deletion is restorable.
- Test: a stored item that fails validation is skipped and reported; with the kind's flag off, readers get only provisioned items.
- Test: the model reads every schema version in its fixtures, and the previous release's model reads the current one's output.
- Review: no code writes a managed kind's records outside its write service.

## Migration

Tickets: the first managed kinds are TASK-221.4's rotation overrides and declared time off. TASK-178.2 builds the version store and write path that they and the later kinds reuse, over the `sre_bot_managed_content` and `sre_bot_managed_content_expiring` tables (TASK-178.1). TASK-178.3 adds the provisioned loader and the OpenFeature kill switch. The webhook-instance kind's one write path is the webhooks capability's control plane ([webhooks.md](webhooks.md)): `WebhookAdmin` behind `/api/v1/webhooks` and the `webhooks.admin` permission, with AU-3 audit events (TASK-37.6.1), and `/sre webhooks` as a Slack binding over it (TASK-37.6.2); TASK-37.8 moves the instances onto the version store, with export excluding secrets and the kill switch, and adopts the instance's `revision` as its version: until then `revision` counts the changes to what an admin reads (absent reads as 0, every writer of such an attribute adds 1) and guards every control-plane write. Tolerated until closed: the rotation kinds' switch is the typed `[oncall] managed_overrides` setting, which takes a deploy to change, until TASK-178.3 puts it behind OpenFeature. Their reach is one point-of-contact usergroup, never a page or an incident invite (TASK-221.4, human). Also tolerated until closed: the `webhooks` table's unpermissioned, unaudited create, toggle and reveal from Slack (TASK-37.6.2), and its unversioned writes, conditional updates plus audit events once the control plane lands (TASK-37.8); and three guarded, transitional writers of that table outside `WebhookAdmin`, named in [webhooks.md](webhooks.md) Migration: the instance upgrade job (TASK-37.6.2), the incident feature's interim `AlertAcknowledgements` counter (TASK-37.6.2) and the legacy route's delivery observation (TASK-37.5).

**Changes:**
- 2026-10-28: Draft (TASK-167). One write path per kind with model and whole-set validation and limits, a declared permission and optional approval; append-only versions with restore and retention; AU-3 audit; readers skip invalid items and a per-kind flag switches the managed source off (Cloudflare 2025-11-18, Google Cloud 2025-06-12); schema version per record, compatible both ways; export; Git Sync not adopted for now (human).
- 2026-10-28: Accepted (human review, TASK-167).
- 2026-11-25: the webhook-instance kind's write path is the webhooks control plane (`WebhookAdmin`, `/api/v1/webhooks`, `webhooks:admin`, TASK-37.6.1); versions and export follow in TASK-37.8; the Slack tolerance ends at TASK-37.6.2 (TASK-168, lands with TASK-37.1).
- 2026-12-07: the tolerated list names the three transitional writers of the `webhooks` table outside `WebhookAdmin`, which only webhooks.md recorded (TASK-37.4.2.1, human, after a program-scope assessment).
- 2026-12-08: the control plane's permission is spelled `webhooks.admin` (authorization.md id format, TASK-131.1).
- 2026-12-08: a write's audit record uses observability.md's shape, follows the commit, and a 403 is the authorizer's decision event (TASK-191.1, human).
- 2026-12-09: the webhook instance's `revision` is the version TASK-37.8 adopts; every control-plane write is guarded on it (TASK-37.6.1.1, human).
- 2026-12-14: a managed item narrows a configured security list and never extends it; a webhook instance's `topic_arns` stays within the sender floor's effective accounts (TASK-210.2 D6, human).
- 2026-12-16: the first managed kinds are TASK-221.4's rotation overrides and declared time off, and TASK-178 splits so that its write path is built for them now (TASK-178.1 table, TASK-178.2 write path, TASK-178.3 loader and OpenFeature). A version is a conditional create of the next one, keyed `v#` and six digits. A kind with an expiry is stored in its own table with 7 days of recovery and no backups, so recovery copies do not outlive the expiry (TASK-178.1 review). A kind may expire its items by date (declared time off). Until OpenFeature, the rotation kinds' switch is a typed setting changed by deploy (TASK-221.4 plan v1 D1-D4, human).
