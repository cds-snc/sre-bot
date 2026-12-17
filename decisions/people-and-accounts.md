---
status: Accepted
date: 2026-09-25
applies: target
scope: How the app identifies people across identity providers and chat platforms: person records, linked identities and accounts, how callers are resolved, where records are kept, and where a conversation is handled.
---

# People and Accounts

## Context

Every way into the bot is federated to the organization's identity provider (IdP): Slack enforces SSO against it, and Backstage signs users in through it, with the bot validating Backstage's tokens against JWKS ([security.md](security.md)). The IdP is Google today; it may become Microsoft Entra ID, or both may run in parallel. Teams will join Slack ([workplace-systems.md](workplace-systems.md)). Google and Microsoft addresses for the same person differ, and naming patterns aren't enforced. Who counts as a contractor is an open organization-level question. Partners are out of scope.

Addresses are not identities. OIDC keys only on issuer plus subject ([OIDC Core §5.7](https://openid.net/specs/openid-connect-core-1_0.html)). Google advises against keying persistent data on email ([Directory API](https://developers.google.com/workspace/admin/directory/v1/guides/manage-users)). In Entra, `oid` plus `tid` is the stable key; `sub` is pairwise per app, and email and UPN can be reassigned ([ID token claims](https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference)). Multi-IdP identity systems keep an internal stable id and link external identities to it: SCIM `id` versus `externalId` ([RFC 7643 §3.1](https://datatracker.ietf.org/doc/html/rfc7643#section-3.1)), Keycloak federated identity links ([admin guide](https://www.keycloak.org/docs/latest/server_admin/index.html)), Okta's single user object ([Universal Directory](https://developer.okta.com/docs/concepts/universal-directory/)). Auth0 instead keys users on the primary IdP's id ([account linking](https://auth0.com/docs/manage-users/user-accounts/user-account-linking)), which ties the key to one IdP. Linking identities automatically by email is a known account-takeover path ([Auth0](https://auth0.com/docs/manage-users/user-accounts/user-account-linking/link-user-accounts), [CVE-2025-7365](https://advisories.gitlab.com/pkg/maven/org.keycloak/keycloak-services/CVE-2025-7365/)). A person the app knows only by an address (an invitee added in a calendar) is never resolved to an account by that address; they are shown by the address only in a view private to the person looking, never in a channel post, which every member reads and which keeps the address after the person leaves.

What each entry point receives:
- **Slack:** a workspace-scoped user id. The IdP subject isn't exposed to bots; the email that SSO set is, with `users:read.email` ([users.lookupByEmail](https://docs.slack.dev/reference/methods/users.lookupByEmail)). Guests may sign in without SSO, so a guest's email isn't IdP-asserted. SSO can be required for everyone, required except guests, or optional, and admins can let members change their email under SSO ([SSO settings](https://slack.com/help/articles/220403548-Manage-single-sign-on-settings)). Slack Connect users from other organisations carry their own `team_id` and `is_stranger` or `is_external`, not the guest flags ([user object](https://docs.slack.dev/reference/objects/user-object)).
- **Teams:** `aadObjectId`, which is the Entra `oid`, plus `tenantId` ([proactive messages](https://learn.microsoft.com/en-us/microsoftteams/platform/bots/how-to/conversations/send-proactive-messages)). Shared channels carry members of other tenants. Entra's own `email` claim is mutable and never to be used for authorization or stored data ([optional claims](https://learn.microsoft.com/en-us/entra/identity-platform/optional-claims-reference)).
- **Backstage:** `sub` is a catalog entity ref (`user:default/jane`), not the IdP subject. Email and IdP subject appear only if the sign-in resolver adds them as claims ([identity resolver](https://backstage.io/docs/auth/identity-resolver)). An email resolver is sound only when the auth provider admits intended users with a provider-verified email; the guest provider and `dangerouslyAllowSignInWithoutUserInCatalog` bypass that.

Current state:
- **No person record exists yet;** `app/capabilities/people/` creates and links people in the people table (`sre_bot_people`, `terraform/dynamodb.tf`) through `RecordStore`'s atomic write (`write_atomically`, TASK-83.2), but nothing calls it until the IdP import (TASK-83.5).
- **Every human is keyed by email.** Directory lookups use `users().get(userKey=email)`. The Directory user `id` is read into `provider_user_id`, but only `modules/dev/google.py` uses it. `infrastructure/security/current_user.py` identifies Backstage callers by the `email` claim. Access stores `actor_email` and `approver_email` (`packages/access/request/`), the audit table indexes `user_email`, and retro attendees come from the incident conversation's account emails (`features/incident/postmortem/adapters/attendees.py`).
- **The bot never receives a Google OIDC `sub`.** No Google page says it equals the Directory `id`, so the two are treated as different values.
- **The Slack runtime lives in `integrations/slack/`,** so callers can't yet be resolved at an entry point ([platform-entrypoints.md](platform-entrypoints.md)). Directory access is Google-only; there is no Microsoft Graph client.

Deferred: whether the Backstage resolver adds the IdP subject as a claim or the bot looks up the entity ref in the catalog. The Backstage configuration repository is private and wasn't reachable when this was decided. Observed 2026-12-07: the organisation's sign-in resolver adds an `email` claim to Backstage user identity tokens, and a sampled token carried no IdP subject, so Backstage accounts link by `sso_email` unless a subject claim is added.

## Decision

**The app owns the person record.** A `Person` has a stable, opaque, app-generated id. New records that refer to a human (incident roles, meeting attendees, approvers, audit actors) store that id, never an email, a name, an IdP subject or a platform user id. Features never see which IdP or how many IdPs are behind a person.

**IdPs are the authority for who exists.**

- Configuration names each IdP the instance trusts, as an `(idp, tenant)` pair: a Google Workspace customer or domain, an Entra tenant. There is one today, Google, and the model supports several without change.
- An **identity** is a person's account in an IdP, identified by `(idp, tenant, subject)`:
  - `google`: the Directory user `id`, never the OIDC `sub` or an email;
  - `entra`: the object id `oid` with the tenant id `tid`, never the pairwise `sub`, the UPN or an email.
- A scheduled, read-only import creates a person for each identity it reads from a trusted IdP. People are only ever created from an IdP. The bot never writes to the IdP. The import skips users who aren't members of the IdP's organisation (Entra B2B guests, `userType` Guest) and users that configuration marks as non-human by organisational unit (shared mailboxes, the bot's delegated user).
- An identity disabled or deleted at the IdP marks its person inactive. The person and links stay for history, and an email later reused for someone else never resolves to the old person.
- **Retention.** An inactive person keeps its id, its identity and account keys, its links and any tombstone, so stored references still resolve. Its profile attributes are scrubbed once the retention period has passed since the later of the day it became inactive and its last administrative use (the last time a feature used its attributes in a decision about the person, recorded on the person), after which it displays as a former member; a later use restarts the count even while the person stays inactive. The period is a setting agreed with the privacy office, which also confirms which uses count, never below the two years after last administrative use that the [Privacy Regulations](https://laws-lois.justice.gc.ca/eng/regulations/SOR-83-508/page-1.html) s. 4 require. NIST likewise keeps a disabled account's data only for records retention ([SP 800-63C-4](https://pages.nist.gov/800-63-4/sp800-63c.html) §3.8).
- Profile attributes (display name, email, manager) come from the person's primary identity, which is the first one imported unless SRE changes it. Emails, UPNs and names are refreshed attributes used for display and lookup. They are never keys.
- A person may carry a working time zone, an IANA name, as OpenID Connect's `zoneinfo` claim and SCIM's `timezone` attribute do ([OpenID Connect Core §5.1](https://openid.net/specs/openid-connect-core-1_0.html#StandardClaims), [RFC 7643 §4.1.1](https://www.rfc-editor.org/rfc/rfc7643#section-4.1.1)). It is a fact about the person's working hours, never derived from a device or a fixed offset. Its source is open: Google's Directory `users` resource has no time-zone field; Google Calendar's per-user `timezone` setting is read only as that user ([Calendar settings](https://developers.google.com/workspace/calendar/api/v3/reference/settings/get)), which would mean acting as each person, and [service-accounts.md](service-accounts.md) delegates only as the bot's own Workspace user; Microsoft Graph holds one in `mailboxSettings`, which needs a scope that record does not grant (TASK-83).

**Platform accounts resolve to identities through what the IdP asserted, never through matching.**

- A **platform account** is identified by `(platform, tenant, account_id)`: `slack` user id scoped by `team_id` or enterprise id; `teams` `aadObjectId` with `tenantId`; `backstage` user entity ref. It keeps known id aliases, because a Slack user id changes when a workspace joins an Enterprise org; Slack aliases come from `migration.exchange`, and `enterprise_user.id` is preferred when present.
- Each link from an account or identity to a person records its provenance:
  - `idp`: the person was created from this identity by the IdP import;
  - `idp_subject`: the platform delivered the IdP subject itself (Teams `aadObjectId`, a Backstage claim or catalog annotation holding the subject), with a tenant that is a trusted tenant, matching exactly one imported identity `(idp, tenant, subject)`. This is an exact link; a subject from another tenant, such as a shared-channel member, or one no import has read stays unlinked;
  - `sso_email`: the account signs in through SSO against a trusted IdP, so its email was set by the IdP, and it matched exactly one active identity in an allowed domain of that IdP. The email comes from the platform's directory, never from an Entra token's `email` claim. The link is keyed by the platform account id from then on, and the email is only the evidence recorded for it.
    - For Slack: a full member whose `team_id` or enterprise id is a workspace that configuration marks SSO-enforced. Never a guest (`is_restricted`, `is_ultra_restricted`), a Slack Connect user (`is_stranger`, `is_external`), a bot or an app user. Configuration marks a workspace SSO-enforced only when SSO is required for every full member (guests may be exempt) and members can't change their email, which SRE confirms in the admin console, dated, and re-confirms when those settings change.
    - For Backstage: every caller of a trusted issuer whose deployment signs in only through the trusted IdP with a provider-verified email in allowed domains, with the guest provider and sign-in without a catalog user disabled. The Backstage owners confirm this, dated, before the first link;
  - `admin`: SRE made the link, with an audit record;
  - `verified`: the person proved control of the identity by signing in to its IdP in the linking flow (joins only, below).
- An `sso_email` link is re-checked on each import. If the platform email and the identity's email diverge, the link is flagged for SRE and the link's use is logged. It is never silently moved to another person.
- A platform without SSO enforcement, or an account outside it such as a Slack guest, never gets an `sso_email` link. It stays unlinked unless SRE links it.
- Accounts may exist unlinked. The entry point passes handlers an unlinked marker for them. An unlinked caller isn't refused: each feature's access policy says whether it serves everyone, only callers resolved to an active person, or only people in named IdP groups (TASK-129). Access to one object, such as membership of an incident, is granted to a person, never to an unlinked account.
- Creating or removing a link is audit-logged. Removing a link or undoing a join discards the person's cached authorization verdict, and the removed identity or account no longer resolves to the person (SP 800-63C-4 §3.8.1).

**Joining identities across IdPs.** A human with identities in two IdPs starts as two people, one per identity. They become one person only through a join, and the person is offered one.
- **Offered, never automatic.** The bot offers a join to someone it has resolved:
  - when a shared attribute such as an email suggests another person is the same human;
  - when the person asks to link another identity;
  - when they act from a platform tied to an IdP their person has no identity in, such as a Teams caller whose Entra identity is a separate person.
  A suggestion never makes a join.
- **Proof of control, self-service.** The person proves they control both identities by signing in to each IdP in one linking flow. The bot runs OpenID Connect as a relying party for that flow only, per [RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html), and takes the subject from each validated ID token. This is the practice Auth0 documents: authenticate both accounts before linking. An SSO session on a chat platform is not proof for another IdP.
  - The flow starts from a single-use, short-lived link issued to the resolved person. The link is not proof: it is a bearer value until it is used, so whoever opens it must first sign in to an identity the resolved person already holds, matched by subject, and the flow ends with nothing written when they don't. That fresh sign-in is the person's proof, so a forwarded link is useless to anyone else. The first step also sets a browser-bound session that `state`, `nonce` and the PKCE (S256) verifier are tied to, so a later step forwarded to another browser fails (forced linking).
  - Each step stores the issuer it expects and rejects a response from another (mix-up: the RFC 9207 `iss` parameter or a redirect URI per IdP); redirect URIs match exactly.
  - Each sign-in is fresh (`prompt=login` or `max_age=0`, `auth_time` checked), so an existing IdP browser session is not proof.
  - The person confirms both identities on one screen before the join commits.
- **SRE join.** SRE can join two people without the sign-in proof, with a recorded reason. This covers a person who can't complete the flow.
- **Merge semantics.**
  - The older person survives. The other becomes a tombstone that points to the survivor (`merged_into`), so every stored reference to it still resolves, and no feature record is rewritten.
  - Identities, accounts and homes move to the survivor in one atomic write, and the join records which ones moved.
  - The join is recorded with `verified` (self-service) or `admin` provenance, audit-logged, and announced on every chat home of both people and to the absorbed identity's email.
- **Unjoin.** SRE can split a join with an audit record: the tombstone is reversed and the identities, accounts and homes the join recorded move back to the restored person in one atomic write, so they no longer resolve to the survivor. Ones linked after the join stay on the survivor unless SRE moves them in the same action. Records written after the join stay on the survivor. Both people's cached verdicts are discarded.
- **Authorization.** A join can add roles, because roles are the union across linked identities ([authorization.md](authorization.md)). The person's cached verdict is discarded when a join commits. A self-service join that would add a privileged role commits only after SRE approves it. Checks that two actors differ, such as an approver never being the requester, compare person ids after following `merged_into`, never emails or account ids (separation of duties, NIST SP 800-53 AC-5).

**No person kind, no permissions on the person.** The person record holds its identity, its links and the profile attributes refreshed from its primary identity, and no kind and no permissions. Whether someone is an employee or a contractor is an organization-level concern the app doesn't model. Access to a feature or role comes from membership in IdP groups, evaluated per linked identity, decided in TASK-129.

**Home.** People and accounts is a capability at `app/capabilities/people/` ([plugin-architecture.md](plugin-architecture.md)). Its public surface is `api.py` (the Protocol, `Person`, `Identity` and `Account` types, and a provider function) plus its hookspecs once a hook has a consumer; everything else in it is private. Each IdP is read through the directory capability's `api.py` (`app/capabilities/directory/`), whose adapters are one per system, per [workplace-systems.md](workplace-systems.md) rule 2.

**Records.** People, identities, accounts and links live in a dedicated table owned by the people capability, written through the records contract in `contracts/`. Each identity and each account is claimed by exactly one person: the claim and the link go in one atomic conditional write, so two people can never hold the same identity or account. The table is keyed by two strings, `pk` and `sk`: a person's record, links and homes share the person's partition, and each identity or account is claimed by an item in its `(idp, tenant)` or `(platform, tenant)` partition, so every lookup is a key read and the claim and its link span two partitions (atomic on DynamoDB and PostgreSQL, rule 4 of [cloud-portability.md](cloud-portability.md) for other stores). IdPs and platforms are only read; the people table is the only place the app writes identity data.

**Homes.** A person has a home account per service kind: chat, calendar and mail, files.
- A home defaults to the account the person actually uses; for chat, that is the platform their requests come from.
- SRE can override a home.
- Features ask for "this person's calendar" or "reach this person" and never choose a system themselves.

**Conversation origin.**
- The platform entry point resolves the caller's account to a person through the people capability, and hands handlers the result: a person, or unlinked ([platform-entrypoints.md](platform-entrypoints.md)). A first-seen account on an SSO-enforced platform is resolved and linked on that request, per the rules above.
- A conversation-scoped record, such as an incident, stores its origin as `(platform, tenant, channel_id)` and is handled on that platform.
- Until cross-platform conversations exist, each platform is handled independently. Once they exist, participants on another platform are reached through their chat home.

**Adoption order.** Adoption follows expand, shadow, cut over, contract. People are populated from the IdP before any consumer reads them. A consumer compares person-based results with its current behavior before switching, and it keeps an explicit, logged fallback for unlinked people until SRE removes it.

## Consequences

- Email joins stop, so renamed users, typos and differing Google and Microsoft addresses no longer break resolution.
- Moving from Google to Entra, or adding Entra beside Google, touches the people capability, its directory adapters and entry-point resolution. No feature and no stored reference changes.
- Linking needs almost no manual work in the single-IdP case: people come from the IdP, and accounts link through what the IdP asserted. Manual work is limited to joins a person can't complete themselves, flagged `sso_email` links and accounts outside SSO.
- Until they join, a human with identities in two IdPs appears as two people in audit, approvals and on-call.
- Cost: the self-service join adds the bot's first browser sign-in flow, an OIDC relying-party registration per IdP and its callback endpoint. It is built only when a second IdP is trusted.
- Slack resolution rests on SSO enforcement. If a workspace stops enforcing SSO, or starts letting members change their email, its `sso_email` links lose their basis and must be re-reviewed. Cost: SRE and the Backstage owners confirm those settings before the first link and when they change.
- Cost: the people store needed an atomic multi-item write in the records contract (`write_atomically`, TASK-83.2), which ties its stores to ones that commit across partitions ([cloud-portability.md](cloud-portability.md) rule 4).
- A wrong link routes messages or access to the wrong human. Provenance, audit logging, atomic claims, deprovisioning on IdP deletion and the no-join-on-email rule are the mitigation.
- Person records are personal data: [observability.md](observability.md) redaction rules and [security.md](security.md) least privilege apply. A departed person's attributes are scrubbed after the retention period, so old records show a former member rather than a name.

## Checks

- Review: new stored models refer to humans by person id, not by email, IdP subject or platform user id.
- Review: no code joins identities or accounts by comparing emails, UPNs or names outside the people capability's `sso_email` rule.
- Tests: claiming an identity or account already claimed by another person fails with a conflict and writes nothing.
- Tests: every stored link carries provenance, and link creation and removal emit audit events; removing a link or undoing a join discards the cached verdict, and the removed identity or account no longer resolves to the person.
- Tests: an `sso_email` link is refused when the email matches no active identity, matches more than one, or falls outside the trusted IdP's allowed domains.
- Tests: a Slack guest (`is_restricted` or `is_ultra_restricted`), Slack Connect user (`is_stranger`, `is_external` or another `team_id`), bot or app user, or an account in a workspace not marked SSO-enforced, is never given an `sso_email` link.
- Tests: a Teams account or IdP subject whose tenant isn't trusted gets no `idp_subject` link; the import skips Entra guests and users in the configured non-human organisational units.
- Review: configuration marks a Slack workspace SSO-enforced, or a Backstage issuer eligible for `sso_email`, only with the dated confirmation named beside it.
- Tests: two identities from different IdPs with the same email produce two people and one suggested join, never one person.
- Tests: a self-service join commits only after both ID tokens validate (signature, `iss`, `aud`, `nonce`) in one flow; a step opened in another browser, a response from an unexpected issuer, or an `auth_time` older than the flow fails and writes nothing; a join adding a privileged role waits for SRE; the absorbed person becomes a tombstone that resolves to the survivor; the survivor's cached authorization verdict is discarded.
- Tests: a separation-of-duties check refuses two actors who resolve to one person, whatever email or account each used.
- Tests: a person inactive for longer than the retention period keeps its id, keys and links and holds no profile attributes.
- grep: the people capability's `api.py` exports no field named `kind` and no role or permission field.

## Migration

Coordinator: TASK-83. Its slices follow the Decision's adoption order (expand, shadow, cut over, contract). Authorization by IdP group is TASK-129.

Tolerated until then:
- no person record;
- email-based resolution in legacy modules, in directory lookups (`capabilities/directory/`) and in `infrastructure/security/current_user.py`;
- chat adapters resolving an email to a platform account for invites and usergroup sync (the incident core's `IncidentConversation.account_ids_for`, `oncall_sync`'s Slack adapter), until TASK-83.6 links Slack accounts through the IdP-asserted email;
- Backstage callers resolved by `sso_email` until the deferred resolver-claim question is settled;
- no retention period set: inactive people keep their profile attributes until the privacy office agrees one (TASK-83);
- separation-of-duties checks comparing emails (access approvals, `approver_email`) until their records carry person ids;
- `actor_email` sort keys in access request decisions and the `user_email` audit index;
- existing records that refer to humans by email or Slack id;
- a self-managed rotation file naming a member's IANA time zone where it differs from the rotation's ([oncall.md](oncall.md)), until a person carries a working time zone (TASK-83);
- new records naming an HTTP caller by the `ActorReference` key (issuer, subject) instead of a person id, audit actors included, against the person-id rule above (TASK-116.1, R1-D1). That key is this record's platform account: for a Backstage caller the platform is `backstage`, the tenant is the trusted issuer and the account id is the user entity ref in `sub`. TASK-83 resolves the account to a person and adds an optional person id to the reference, so a key stored meanwhile stays resolvable through the account's link. The token's `email` claim travels as the reference's display email, used for display and, until TASK-83, for the role membership lookup ([authorization.md](authorization.md)); it is never stored as a key.
- new records naming a chat caller by the same key: a Slack user is kind `user`, issuer `slack:<the user's own team id>` (the interaction's workspace when the payload carries none) and subject the Slack user id, since a Slack user id is unique only within its workspace and a Slack Connect user keeps their own team ([user type](https://api.slack.com/types/user), [Enterprise orgs](https://docs.slack.dev/enterprise/developing-for-enterprise-orgs)); `contracts/security` builds it, and TASK-83 resolves it to a person like any account (TASK-37.6.4, human).
- a person named in a managed rotation record (an override's substitute, a time-off member) by the same Slack key, never in an item key, since Slack ids are opaque and unique only with the team id ([user object](https://docs.slack.dev/reference/objects/user-object)); TASK-83 resolves it as it resolves a caller's (TASK-221.4.1);

**Changes:**
- 2026-09-24: Migration names epic tickets only, and the capability's home is `app/capabilities/people/` per plugin-architecture.md.
- 2026-09-25: Accepted. The IdP decides who exists, accounts link only through what the IdP asserted, and person kind and permissions move to per-feature access policies (TASK-129).
- 2026-09-25: A person is offered a join across IdPs, proved by signing in to both, and merges leave a tombstone that resolves to the survivor.
- 2026-10-13: the storage contract is the records contract (`RecordStore`, TASK-27.4).
- 2026-11-18: chat-adapter email-to-account resolution tolerated until TASK-83.6 (TASK-145.7.9 OQ7): the on-call capability answers people by email or account, and invites need accounts.
- 2026-12-07: new records may name an HTTP caller by the actor reference's (issuer, subject), the platform-account key, until TASK-83 adds a person id; the Backstage sign-in resolver adds an `email` claim, display and interim membership only (TASK-116.1, human).
- 2026-12-07: TASK-145.10.4.2: retro attendees' emails are read by the postmortem attendee directory; the legacy `schedule_retro.py` is deleted.
- 2026-12-09: review against RFC 9700, NIST SP 800-63C-4, OWASP and vendor documentation: `sso_email` preconditions for Slack (SSO required for all, email locked, no Slack Connect, bots or apps) and Backstage (verified email, no guest or catalog bypass), confirmed and dated; `idp_subject` only from a trusted tenant; the import skips guests and non-human users; profile attributes scrubbed after a retention period; the join flow is browser-bound, mix-up defended and freshly authenticated; privileged joins wait for SRE; separation-of-duties checks compare person ids; unlinking discards the verdict.
- 2026-12-09: review follow-up (#1965): retention runs from the later of inactivity and the last administrative use; the join link is not proof, so its first step is a sign-in to the resolved person's own identity; `idp_subject` links only to an imported identity; a join records what moved, and unjoin moves exactly that back.
- 2026-12-10: a person known only by an address is shown by it only in a view private to the viewer, never in a channel post, and is never resolved to an account by it (TASK-145.10.6.2.2, M4b.2 plan OQ-D approved 2026-12-09, human).
- 2026-12-11: a Slack actor reference is (user, `slack:<the user's own team id>`, Slack user id) until TASK-83; first used by the legacy webhook admin's audit records (TASK-37.6.4, plan v2 D2, human; fills the chat-surface actor gap TASK-145.10.6 left to TASK-191).
- 2026-12-14: access to one object is granted to a person, never to an unlinked account (TASK-165.2 plan v2 OQ6, human).
- 2026-12-16: a person may carry a working time zone (IANA, as OIDC `zoneinfo` and SCIM `timezone`), its source to be decided (TASK-83.18); a rotation file's per-member zone is tolerated until then (TASK-221.3 plan v2 G3, human, H137).
- 2026-12-17: a person named in a managed rotation record is stored by the Slack actor key, never in an item key, until TASK-83 (TASK-221.4.1, human).
- 2026-12-17: the people table exists, one table keyed `pk` and `sk`, links in the person's partition and claims in their tenant's, no index; empty until TASK-83.4 (TASK-83.3 plan D1-D2, human).
- 2026-12-17: `app/capabilities/people/` exists, with no consumer: a person carries its refreshed profile attributes (no kind, no permissions); removing a link clears the claim and keeps the link as history, so no delete is needed; hookspecs land with their first consumer (TASK-83.4 plan D2, D5, D9, human).
- 2026-12-17: the people capability reads each IdP through `app/capabilities/directory/api.py`, a capability below it (TASK-119).
