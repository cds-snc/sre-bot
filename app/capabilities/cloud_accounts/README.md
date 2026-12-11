# Cloud accounts

Which active accounts of the organisation sit under a set of account groups, outside a set of
excluded groups, in vendor-neutral vocabulary. `api.py` exposes `CloudAccounts` (`is_available`,
`active_accounts(included, excluded)` returning an `OperationResult` of account ids), the domain
type `MemberAccount` and the provider `get_cloud_accounts()`.

An account group is an AWS organisational unit today; an Azure management group or a GCP folder
would be another adapter behind the same Protocol. Callers name groups by id in their own
configuration slice, never by name: a group can be renamed. An excluded group removes its whole
subtree, so a deployment keeps its personal sandbox accounts out by listing the sandbox group.

The AWS Organizations adapter reads through the tenant's organisations role
(`AWS__TENANT__ORG_ROLE_ARN`); without one the capability reports unavailable
(`CLOUD_ACCOUNTS_UNAVAILABLE`), never an error. A read is synchronous and bounded by
`[cloud_accounts] max_groups` and `max_accounts`; past either it fails whole. Read it from a
background job, never on a request. `adapters/` is imported only inside the capability
(import contract t).

## Classification

generic

## Feature consumers

None yet. The webhooks capability reads it for the SNS sender-account floor (TASK-210.2.2); the
AWS account health and spending features read it when they leave the legacy modules (TASK-88).
