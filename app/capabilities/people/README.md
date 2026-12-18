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
  user id, never the email. Guests (`isGuestUser`), users of another customer id and the user
  members, direct or nested, of the groups listed in `PEOPLE__GOOGLE_NON_HUMAN_GROUPS` (Directory
  group ids; an environment value only, SSM in production) never become people, matched on the
  member id, which is the user's Directory id. A group the run cannot read or find fails the run
  before any write.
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
  counts only. A run is cut off a little before its lease ends and logs
  `people_google_import_timed_out` at ERROR. Identity claims also carry `email_key` (the trimmed,
  ASCII-lowercased primary email, HMAC-keyed and versioned; no key for a non-ASCII email), written on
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

## Backstage callers (TASK-83.16)

- The registered Authenticator resolves each accepted caller through `api.py` `CallerResolver`
  (`build_caller_resolver`) and sets the actor reference's person link: linked (active person),
  inactive, unlinked, or unresolved (off, no secret, or records unreadable). It never refuses. A
  flagged link keeps its person but `active_person_id` is `None` until SRE resolves the flag.
- The account is (backstage, the issuer, the entity ref in `sub`); its claim holds no email, name
  or membership, only `seen_at` (moved once a day) and, once linked, the evidence keys.
- A linked account resolves through its link only. One not yet linked links by `sso_email` when the
  issuer has a confirmed `[[people.sso_email_sources]]` entry with platform `backstage` and tenant
  the issuer, the token's email is allowed and keyed to exactly one active identity, found through
  the keys-only `by_email_key` index and re-read by key; `email_verified` false never links.
  Audited `people.link.create` as (machine, sre-bot, `entrypoint:backstage`) with the requester's
  address.
- Per request, a token email that no longer gives the link's evidence flags it (`people.link.flag`)
  and logs `people_flagged_link_used`; it agrees again, the flag clears. The link is never moved.
- An unmatched account is decided again after `[people] caller_link_retry_seconds` (60), at most
  `caller_link_retry_max_entries` (10000) remembered per process.
- `[people] backstage_link_mode` is `off` (default), `dry_run` (reads links, logs
  `people_caller_link_decided` with the verdict, writes nothing) or `apply`. Production `apply`
  needs `link_notice_mode = "apply"` and waits the owners' dated confirmation (TASK-83.16 AC #7).

## Link notices

NIST SP 800-63C-4 3.8: a person is told when an account is linked to them or unlinked
(decisions/people-and-accounts.md, Link notice).

- A link or unlink given a notice draft (the Slack import's and the Backstage resolver's `sso_email`
  links while the notice is on; SRE's in TASK-83.7.3) writes one `notice#link` item in the same
  atomic write: kind, time, who (`import`, `backstage`, `sre` with the admin's Slack id and
  reason), the account and the person id, never an email. No notice for a person created from its
  directory identity, a flag, an unflag, or anything turning inactive.
- A Tier-2 leased job (`people.link_notice`) reads the oldest due notices, at most
  `[people] link_notice_max_per_run` (50), and tells the account named and the person's other
  linked, unflagged Slack accounts in the tenant by direct message (`chat.postMessage` to the user
  id), in the reader's Slack locale (`users.info` `include_locale`), else the instance's first
  language: what changed, when (a Slack date token), by whom, the reason, and
  `link_notice_contact_channel` for a mistake. How each reader ended is recorded on the notice under a
  version guard, so nobody is told twice; the notice closes once every reader is told or gone,
  by a closing mark under the same guard and then a delete. Names, reasons and ids are escaped
  before they enter Slack markup.
- A reader Slack says is gone (`users.info` deleted or a bot, `channel_not_found`, `is_archived`,
  `user_not_found` and the like) closes the notice for them and logs
  `people_link_notice_undeliverable` at WARNING. A transient refusal keeps it due. A rate limit or a
  fault of the bot's token (`invalid_auth`, `missing_scope`, `account_inactive`, ...) stops the run
  with every notice due. A person with no Slack account keeps it due until one is linked.
- `[people] link_notice_mode` is `off` (default: nothing due, no job) or `apply`, every
  `link_notice_interval_seconds` (300) under a `link_notice_lease_ttl_seconds` (240) lease; apply
  needs `link_notice_contact_channel` (a Slack channel id). The settings refuse `slack_import_mode`
  or `backstage_link_mode` = `apply` while it is off, and Backstage `apply` is held to `dry_run`
  (`people_backstage_link_held`, WARNING) while no Slack tenant is configured. Each run logs `people_link_notice_run` with
  counts only: INFO, WARNING when a notice closed undeliverable, ERROR on a token fault.

Email keys are an HMAC under `PEOPLE__EMAIL_KEY_SECRET` (environment only, at least 32
characters; the terraform placeholder counts as unset). Without it the imports fail their runs
with `PEOPLE_EMAIL_KEY_UNCONFIGURED` and callers are unresolved.

Homes (only as an explicit override), alias account claims, SRE review of flags, joins and the
retention scrub come with the tasks that first write them (TASK-83.7.3, 83.19, 83.14, 83.17). No
hookspecs yet: the first hook lands with its first consumer.

## Classification

supporting

## Feature consumers

- planned: TASK-165.2.7

Prose consumers: the on-call capability takes its `Account` type from `api.py`. Incident members
are people (TASK-165.2.7, the planned first feature consumer); the IdP and Slack imports
(TASK-83.5, 83.6) and the Backstage caller link (TASK-83.16) write through it first.
