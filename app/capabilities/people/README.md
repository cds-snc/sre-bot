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

Profile refresh, deactivation, homes, unlinked and alias account claims, flagged links, joins and
the retention scrub come with the tasks that first write them (TASK-83.5, 83.6, 83.7, 83.14,
83.17). No hookspecs yet: the first hook lands with its first consumer.

## Classification

supporting

## Feature consumers

- planned: TASK-165.2.7

Prose consumers: the on-call capability takes its `Account` type from `api.py`. Incident members
are people (TASK-165.2.7, the planned first feature consumer); the IdP and Slack imports
(TASK-83.5, 83.6) and the Backstage caller link (TASK-83.16) write through it first.
