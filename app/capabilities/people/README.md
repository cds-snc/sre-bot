# People

Who a human is to the app, across identity providers and chat platforms
([decisions/people-and-accounts.md](../../../decisions/people-and-accounts.md)). A person has an
opaque id the app generates; records that refer to a human store that id, never an email, a name, an
IdP subject or a platform user id. Callers import `api.py` only and build the store with
`build_people(services)`.

- **Identities and accounts.** An identity is `(idp, tenant, subject)` (google: the Directory user
  id; entra: `oid` with `tid`); an account is `(platform, tenant, account_id)` (slack, teams,
  backstage). Each is held by at most one person: claiming one another person holds answers
  `ALREADY_CLAIMED` and writes nothing. An account without a tenant, or on an unknown platform,
  raises `ValueError`.
- **Links.** `create_person` makes an active person from an identity read from its IdP, with an
  `idp` link. `link` and `unlink` take a provenance (`idp`, `idp_subject`, `sso_email`, `admin`,
  `verified`). Linking again to the same person succeeds and records nothing; unlinking clears the
  claim and keeps the link, marked removed, as history. A link to a missing or merged person, or an
  unlink of a link the person does not hold, answers `NOT_FOUND`.
- **Audit.** Every write takes the `AuditCaller` first and records `people.person.create`,
  `people.link.create` or `people.link.remove` after it commits, or as `refused` or `failed`; a
  link's target is `person_link`, `<person id>/<link key>`.
- **Reads.** `get_person`, `person_for` (an identity or account) and `links` read strongly
  consistent keys. A merged person (`merged_into`) resolves to its survivor, following at most
  `[people] max_merge_hops` tombstones; a longer chain, a cycle or a stored value outside its enum
  answers `PERSON_RECORD_UNREADABLE`.
- **Keys.** One table, `[people] table_name` (`sre_bot_people`), keyed `pk` and `sk`: a person's
  item and links under `person#<id>`, each claim under `identity#<idp>#<tenant>` or
  `account#<platform>#<tenant>`. Key parts are percent-encoded for `%` and `#`.
- **Fake.** The store over `InMemoryRecordStore` is the in-memory fake; its contract tests run over
  it and over DynamoDB (moto).

### The Google Directory import

A scheduled, read-only job (`people.google_import`, Tier-2 leased) lists every user of the
configured Google tenant through the directory capability's `api.py` and brings people in line:

- An active member not yet known becomes a person with a google identity keyed by the Directory
  user id, never the email. Guests (`isGuestUser`), users of another customer id and users in a
  unit listed in `PEOPLE__GOOGLE_NON_HUMAN_ORG_UNITS` (that unit and those beneath it; an
  environment value only, SSM in production) never become people.
- The profile comes from the person's primary identity: display name, email, and the manager held
  as a person id, resolved through the same listing's active members (else empty). A fingerprint
  on the identity's claim lets an unchanged user cost no read and no write; a change is audited as
  `people.person.update` with the changed attribute names only.
- A suspended, archived, out-of-scope or absent user turns their identity inactive; the person goes
  inactive (`inactive_since`) only when none of their identities stays active, and keeps id, keys
  and links. A returning user reactivates the same person; a new Directory id with a reused email
  is a new person. Both are audited (`people.person.deactivate`, `people.person.reactivate`) with
  the reason, as the bot's job actor (`sre-bot`, `job:people.google_import`).
- Guard: more deactivations than `[people] google_import_max_deactivations` (25), or a listing that
  keeps nobody, deactivates nobody that run and logs `people_import_deactivation_guard` at WARNING.
  A failed listing, or more stored identities than `google_import_max_identities` or a listing that
  would make more, writes nothing. A refresh is guarded on the fingerprint and email key as read.
- `[people] google_import_mode` is `off` (default: not registered), `dry_run` (one report of counts,
  no write) or `apply`; it runs every `google_import_interval_minutes` (60) under a
  `google_import_lease_ttl_seconds` (900) lease. Each run logs `people_google_import_run` with
  counts only. In production the non-human units are the SSM parameter
  `/sre-bot/PEOPLE__GOOGLE_NON_HUMAN_ORG_UNITS`, a JSON list of unit paths (`[]` for none).
  terraform's placeholder is not a JSON list and fails boot, so set it right after the apply that
  creates it, before any deploy reads it:

  ```zsh
  aws ssm put-parameter --region ca-central-1 --overwrite --type SecureString \
    --name /sre-bot/PEOPLE__GOOGLE_NON_HUMAN_ORG_UNITS --value '["<unit path>", "<unit path>"]'
  ```

  A run is cut off a little before its lease ends and logs
  `people_google_import_timed_out` at ERROR. Identity claims also carry `email_key` (the trimmed,
  ASCII-lowercased primary email, hashed and versioned; no key for a non-ASCII email), written on
  create and refresh and backfilled once; it is never logged.

### The Slack account import

A scheduled, read-only job (`people.slack_import`, Tier-2 leased) lists every user of the configured
Slack workspace (`users.list`, through `adapters/slack.py`) and keeps account claims in line:

- An account is `Account.slack(tenant, user_id)`: the configured Slack tenant and the user's
  `enterprise_user.id` when present, else `id`. Full members, guests and invited users are stored
  with display name, email and membership, unlinked. Bots (`is_bot`, `is_workflow_bot`, a profile
  `bot_id`, Slackbot), Slack Connect and other-workspace users, and deleted users never seen are
  counted, never stored. A listing carrying Enterprise ids while no Enterprise org is configured
  stops the run with nothing written (aliases: TASK-83.19).
- A deleted or absent user turns the account inactive (`platform_inactive_since`); a returning one
  active again. The link stays and is not flagged (offboarding). Guard:
  `[people] slack_import_max_deactivations` (25), as above; a listing that would make more than
  `slack_import_max_accounts` accounts writes nothing; an update is guarded on the claim's `seen_at`.
- `sso_email`: a full, non-bot member with a confirmed email links to the one active identity
  whose `email_key` matches, when its tenant has a `[[people.sso_email_sources]]` entry (platform,
  tenant, idp, allowed_domains, confirmed_on) confirmed within `sso_email_reconfirm_days` (365) and
  the domain is allowed. None, several or a non-ASCII email: no link. Audited
  `people.link.create` with reason `sso_email`.
- Each `sso_email` link records its evidence and is re-checked every run: diverged, ambiguous,
  ineligible or source removed flags it (`flag_reason` on the link, a `flag#link` item, audited
  `people.link.flag`); it is never moved, and the flag clears when the evidence agrees
  (`people.link.unflag`).
- `[people] slack_import_mode` is `off` (default), `dry_run` or `apply`, every
  `slack_import_interval_minutes` (60) under a `slack_import_lease_ttl_seconds` (900) lease. Each
  run logs `people_slack_import_run` with counts only; `people_sso_email_source_unconfirmed` warns
  when the source's confirmation has lapsed.

Homes (only as an explicit override), alias account claims, SRE review of flags, joins and the
retention scrub come with the tasks that first write them (TASK-83.7, 83.19, 83.14, 83.17). No
hookspecs yet: the first hook lands with its first consumer.

## Classification

supporting

## Feature consumers

- planned: TASK-165.2.7

Prose consumers: the on-call capability takes its `Account` type from `api.py`. Incident members
are people (TASK-165.2.7, the planned first feature consumer); the IdP and Slack imports
(TASK-83.5, 83.6) and the Backstage caller link (TASK-83.16) write through it first.
