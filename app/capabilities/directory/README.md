# Directory

Who is a person or a group at an identity provider, in IdP-neutral vocabulary. `api.py` exposes
the `DirectoryProvider` Protocol (users, groups, members, membership checks, and group membership
writes for the access features), its domain types (`DirectoryUser`, `DirectoryGroup`,
`DirectoryMember`, `MembershipCheckResult` and the groups-with-members composition) and the provider
`get_directory_provider()`.

Google Workspace is the only adapter today (`adapters/google.py`, the only module importing
`integrations.google_workspace`). It reads the Google tenant entry: the customer id and the
delegated user each call's scoped credentials act as. Which directory answers a lookup is data,
never a setting (decisions/workplace-systems.md); an Entra ID adapter lands in `adapters/` when
Entra is trusted (TASK-174). Every result is an `OperationResult` and emails come back lowercased.

A `DirectoryUser` also carries what an IdP import needs, in neutral names: `tenant_id` (Google's
customer id), `org_unit_path` (Google's organisational unit; empty where a directory has none),
`archived`, `is_guest` (Google's `isGuestUser`) and `manager_email` (Google relates a manager by
email). `list_users` asks Google for those fields and the ones it maps, and no other
(a partial-response `fields` mask).

`adapters/in_memory.py` is the fake: seeded users, groups and members with the real source's rules
(direct groups for `get_user_groups`, nested groups for `check_membership`), scripted results per
method and a call record. `[directory] require_startup_warmup` makes boot fail when the warmup
fails. `adapters/` is imported only inside the capability (import contract u).

## Classification

generic

## Feature consumers

- planned: TASK-83.5

The people capability reads each identity provider through it (TASK-83.5). Today its callers are
the access packages (`packages.access` catalog, request and sync), the host's group membership check
(`server.security`) and legacy modules, which move onto feature packages with their rebuilds.
