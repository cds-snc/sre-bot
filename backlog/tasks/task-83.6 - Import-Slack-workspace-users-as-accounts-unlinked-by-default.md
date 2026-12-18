---
id: TASK-83.6
title: >-
  Import Slack workspace users as accounts and link SSO members through the
  IdP-asserted email
status: Done
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-18T15:09:00Z'
labels:
  - identity
dependencies:
  - TASK-83.4
  - TASK-25.4
  - TASK-64
references:
  - decisions/people-and-accounts.md
  - https://github.com/cds-snc/sre-bot/issues/1630
parent_task_id: TASK-83
priority: medium
ordinal: 173000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Slack accounts are keyed by (slack, team_id, user_id), with known id aliases, because a Slack user id changes when a workspace joins an Enterprise org.

Slack enforces SSO against the IdP for full members, so their profile email was set by the IdP. decisions/people-and-accounts.md (Accepted 2026-09-25) allows an sso_email link when:
- the account is a full member (not is_restricted or is_ultra_restricted) of a workspace configured as SSO-enforced;
- its email matches exactly one active identity;
- the email is in an allowed domain of a trusted IdP.
Guests and accounts that don't match stay unlinked; per-feature access policies decide what they can use (TASK-129). The link is then keyed by the Slack user id, and the email is only recorded as its evidence.

Slack users are read through an adapter in app/capabilities/people/adapters/ built on the Slack client factory (TASK-25.4), with errors classified by classify_slack_error. The job registers through the register_background_jobs hookspec as a Tier-2 job with a lease from the coordination contract.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Each Slack user in the configured workspace becomes one account keyed by the configured Slack tenant id and the user id (enterprise_user.id when present), with email and display name as attributes
- [x] #2 A full member of an SSO-enforced workspace whose email matches exactly one active identity in an allowed domain gets one sso_email link with an audit event; a guest, no match or several matches stays unlinked
- [x] #3 On a re-run, an account whose email no longer matches its linked identity is flagged for SRE and never moved to another person
- [x] #4 Re-running the import creates no duplicate accounts
- [x] #5 The job runs behind a setting that defaults to off and makes no writes to Slack
- [x] #6 Slack is read only through app/capabilities/people/adapters/ using the Slack client factory; the job registers through register_background_jobs as a Tier-2 job with a lease
- [x] #7 Full test suite, ruff and mypy pass
- [x] #8 A bot (is_bot, is_workflow_bot, a profile bot_id, or Slackbot), a Slack Connect user (is_stranger, is_external, or a team_id or enterprise id that is not a configured workspace) or an account in a workspace configuration does not mark SSO-enforced never gets an sso_email link; the marking carries SRE's dated confirmation that SSO is required for every member and members cannot change their email (people-and-accounts.md, 2026-12-09 review); is_app_user alone does not exclude
- [x] #9 enterprise_user.id is preferred when present, and a listing whose users carry Enterprise ids while no enterprise id is configured stops the run with no writes; Enterprise id aliases from migration.exchange are TASK-83.19
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Plan v2 (2026-12-17): v1 plus online research for D1, D6, D8, D9, D10 and re-verified sources for D4 and D5 (human asked for it). Planned from branch task-83.5-people-google-import (#2041 open, not merged); re-check against main once #2041 merges. Branch: task-83.6-people-slack-accounts from origin/main.

## 0. Program-scope assessment (decisions; human validates each)

D1 Email lookup for "exactly one active identity" (TASK-83.3 D3, open)
- ADR: gap. people-and-accounts.md:159 "no index"; cloud-portability.md:27 a lookup goes through a declared index; people-and-accounts.md:92 and TASK-83.8/83.16 link first-seen accounts on the request.
- Prior: TASK-83.5 P11 identities_in (one strongly consistent claim-partition query, capped).
- Upcoming: TASK-83.16 (Lane B next) and 83.8 need a per-request lookup; TASK-83.13 (Entra) feeds the same lookup; TASK-83.17 scrubs.
- Practice:
  - DynamoDB GSIs are eventually consistent only; ConsistentRead on a GSI is a ValidationException; keys are not unique; sparse by default (docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_Query.html, developerguide/GSI.html). The pages give no bound on the lag, so a GSI "no hit" proves nothing.
  - An unsalted email hash is personal data: EDPB Guidelines 01/2025 (consultation version) paras 22, 76, 88 and fn 23 (a plain SHA-256 is reversible by matching known emails); UK ICO pseudonymisation guidance (under review); FTC 2024-07-24 "No, hashing still doesn't make your data anonymous"; OPC PIPEDA-2026-001 paras 25, 45 (a hashed email retained was personal information). Keyed hashes (HMAC) are the documented pattern for a hash that travels apart from its plaintext (EDPB paras 89, 107; AWS Database Encryption SDK beacons; CipherSweet blind index). No source covers a hash stored in the same table as its plaintext.
  - Correction to v1: NIST 800-63C-4's plaintext rule is about federated identifiers, not storage; it does not support D1.
- Recommendation: identity claims carry `email_key` = "v1:" + sha256(lowercased, trimmed email), written by the identity import on create and refresh, with a one-time backfill (no person write, no audit). It is a normalized fixed-length lookup value, not a privacy measure: it is personal data, never logged, never in audit records or metrics, and scrubbed with the email (TASK-83.17). The plaintext email already sits in the same table, so a key adds no protection inside it; the "v1:" prefix lets a v2 HMAC (secret in SSM) replace it if a hash ever has to leave the table. The Slack job matches in memory against one strongly consistent identities_in query per run. The per-request lookup ships with TASK-83.16 (GSI on `email_key`, terraform first, hits re-read by key); because a GSI can miss a just-written identity, a per-request link is re-checked by the next import, which flags a link whose evidence now matches more than one active identity (D8).
- Alternative: HMAC now (SSM secret, env name, deploy checks, rotation by recompute). Not recommended while the value never leaves the table.

D2 Slack account key and tenant (conflict)
- ADR: people-and-accounts.md:47 "team_id or enterprise id"; workplace-systems.md:86 the Enterprise org when configured, else the workspace; people-and-accounts.md:141 chat actor key uses the user's own team id; AC #1 says team_id.
- Prior: SlackTenant.tenant_id (integrations/slack/settings.py:70) = enterprise_id or team_id; production configures team_id only.
- Practice: docs.slack.dev/enterprise/developing-for-enterprise-orgs: one global id per org user, enterprise_user.id recommended over id; local ids change at migration.
- Recommendation: account = (slack, configured tenant id, enterprise_user.id when present else id); today this equals the chat actor key. A listed user carrying enterprise_user while no enterprise_id is configured stops the run with no writes (`slack_enterprise_unconfigured`).

D3 Enterprise aliases through migration.exchange (AC #4 alias part, AC #9)
- ADR: people-and-accounts.md:47. Practice: migration.exchange (docs.slack.dev/reference/methods/migration.exchange) needs a further scope and returns not_enterprise_team on a non-migrated workspace. Upcoming: none.
- Recommendation: defer alias claims and migration.exchange to a new task triggered by the workspace joining an Enterprise org (D2's stop protects until then); that task also weighs the Enterprise audit-log SSO events (D6). AC #4 becomes "no duplicate accounts on re-run"; AC #9 becomes "enterprise_user.id preferred when present; a workspace carrying Enterprise ids without a configured enterprise id stops the run".

D4 Which users become accounts (gap; v1 citation corrected)
- ADR: people-and-accounts.md:52, :57, :58, :117 say who is never linked, not who is stored. Correction: incident-coordination.md:48 ("no personal data is kept for them") is a rule about incident outsiders, an analogy, not a decision here.
- Practice: users.list "returns a list of all users in the workspace. This includes both invited users and deleted/deactivated users"; it does not say whether bots or Slack Connect users are included (docs.slack.dev/reference/methods/users.list). Slackbot has is_bot false (user object page).
- Recommendation: full members, guests and invited users become accounts (guests and invited unlinked: TASK-83.7 links guests). Skipped and counted, never stored: bots (D5), Slack Connect and any other tenant (is_stranger, is_external, team or enterprise mismatch), and deleted users never seen before. ADR fix: the import stores accounts of its own workspace only; another organisation's users are not stored (data minimisation, as incident-coordination.md:48 does for incidents).

D5 Eligibility for an sso_email link (conflict on "app users", verified)
- ADR: people-and-accounts.md:51-52, :116-117.
- Practice (docs.slack.dev/reference/objects/user-object, read twice): is_app_user "Indicates whether the user is an authorized user of the calling app" (a human); is_bot (Slackbot "is special, so is_bot will be false for it"); is_workflow_bot; profile bot_id "Bot ID if this is a bot user profile"; is_invited_user present only until first sign-in; is_email_confirmed. The page does not say whether workflow bots also set is_bot.
- Recommendation: not a bot = not is_bot, not is_workflow_bot, no profile bot_id, not USLACKBOT (each excluded independently, so the undocumented overlap does not matter). Eligible = full member (not is_restricted, is_ultra_restricted, is_invited_user), not a bot, is_email_confirmed, tenant in a current sso_email source (D6), email domain allowed, email_key matches exactly one active identity in the source's IdP tenant. ADR fix: "app users" becomes "bots, workflow bots and Slackbot"; is_app_user does not exclude.

D6 Where a workspace is marked SSO-enforced, and for how long (gap)
- ADR: people-and-accounts.md:52, :105, :119 configuration, dated, re-confirmed when settings change; no key, no period. TASK-83.16 AC #7 needs the same marking for a Backstage issuer.
- Prior: TASK-79 (To Do) owned domains as an IdP fact; TASK-74 allow-lists stay feature policy.
- Practice: no Slack API returns whether SSO is required or email changes are locked: admin.teams.settings.info returns no SSO field (docs.slack.dev/reference/methods/admin.teams.settings.info); the Audit Logs API has pref.sso_setting_changed but only on Enterprise plans with an org-owner token, and no action names the email-change toggle (docs.slack.dev/reference/audit-logs-api/methods-actions-reference). NIST SP 800-53 r5 CA-7 asks for organisation-defined monitoring frequencies and does not set one (csf.tools mirror; the NIST page did not render).
- Recommendation: `[people] sso_email_sources`, a list of {platform, tenant, idp, allowed_domains, confirmed_on}, empty by default, plus `[people] sso_email_reconfirm_days` (default 365). Boot refuses an entry without confirmed_on or domains. Past the period, the source makes no new link and the run counts `source_unconfirmed` and warns (TASK-231 notice); existing links are not flagged, so a lapsed date does not bury SRE in flags. Removing the entry flags its links (people-and-accounts.md:105). An empty list imports accounts and links nobody. Allowed domains stay policy; TASK-79 may later suggest them.

D7 Deleted and reactivated Slack accounts (gap)
- ADR: people-and-accounts.md:40 covers identities only. Practice: Entra provisioning disables before deleting and reactivates on return (learn.microsoft.com/en-us/entra/identity/app-provisioning/how-provisioning-works); SCIM active (RFC 7643 §4.1.1).
- Recommendation: account claims hold `platform_active` and `platform_inactive_since`; deleted turns false, a returning user true; the link stays; person status never derives from accounts. Guard as in TASK-83.5: more than `[people] slack_import_max_deactivations` (25) deactivations, or a listing with no eligible member, deactivates nobody and warns.

D8 Flagged links (revised by research)
- ADR: people-and-accounts.md:56 re-check each import, flag, log use, never move; :105 loss of SSO basis.
- Upcoming: TASK-83.7 AC #5 resolves flags; TASK-83.8/83.16 log a flagged link's use; TASK-231 notice.
- Practice: Entra duplicate-attribute resiliency quarantines a conflict instead of overwriting, reports it once, and an hourly task removes the quarantine when the conflict is resolved; there is no admin "accept" action (learn.microsoft.com/en-us/entra/identity/hybrid/connect/how-to-connect-syncservice-duplicate-attribute-resiliency). Okta halts auto-confirmation for an admin when a conflict touches an assigned account (support article, search snippet only). No source documents a persistent waiver.
- Recommendation: the link records its evidence as the pair (account email_key, identity email_key). Each run re-checks every sso_email link: the pair differs from the evidence, the evidence matches more than one active identity, the account is no longer eligible, or its source was removed: the link is flagged (`flagged_at`, `flag_reason` on the link, a flag item pk `flag#link`, sk the claim key, one atomic write, audited people.link.flag), reported once (counts `flagged_new` and `flagged_open`). A flag clears itself when the evidence agrees again (audited people.link.unflag), as Entra's quarantine does; otherwise it stays until SRE acts, never expiring. SRE keeping a link (TASK-83.7) records the current pair as its evidence, our own design, so only a new divergence flags again. The linked identity turning inactive does not flag (offboarding). Link gains `flag_reason: str | None`.

D9 Homes (changes the TASK-83.4 cascade note)
- ADR: people-and-accounts.md:86-88 a home defaults to the account the person uses; SRE can override.
- Prior: TASK-83.4 plan: "the chat home on the first sso_email link" here.
- Upcoming: first readers TASK-165.2.7 or TASK-83.9.
- Practice: SCIM's "primary" flag (RFC 7643 §2.4) appears at most once and is false when absent, so a resource may have no stored primary; PagerDuty contact methods are explicit profile entries and the page does not say a default is created (docs.pagerduty.com notification rules). No source models a preferred chat account.
- Recommendation: no stored default. A home item exists only as an explicit override (TASK-83.7), like SCIM's optional primary; otherwise the default is derived from links (the person's one active chat account). The read ships with its first reader. A stored default would need a backfill and a write on every first link, and a stale one after a platform move.

D10 Audit (confirmed by research)
- ADR: people-and-accounts.md:59 link create and remove audited; observability.md:117 job actor.
- Practice: OWASP Logging Cheat Sheet: always log user administration and privilege changes, and "data import and export"; logging should be proportionate. NIST SP 800-53 r5 AU-2 balances the event set against volume and the privacy risk of the trail. Entra keeps per-object outcomes in a separate provisioning log, not the security audit log.
- Recommendation: audit per event what changes access: people.link.create (sso_email), people.link.flag, people.link.unflag, with job_caller("people.slack_import"). Account upserts and (de)activations are data import: one people_slack_import_run log line with counts per run, as TASK-83.5 does; no email or email_key in either. TASK-191's catalogue gains the two new events.

D11 Adapter home and client
- ADR: transport-slack.md:21, :23-25; AC #6; people-and-accounts.md:82 reads IdPs through the directory capability (Slack is a platform).
- Prior: capabilities/oncall/adapters/slack.py; integrations/slack/users.py get_all_users returns a partial list on error (not reusable).
- Practice: users.list Tier 2 (20+/min per workspace), cursor paging, limit 200 recommended, 429 with Retry-After.
- Recommendation: capabilities/people/adapters/slack.py behind a SlackMembers Protocol returning frozen SlackMember records, on get_async_slack_web_client, limit 200, classify_slack_error; a failed page fails the whole listing. Bot token; the users read and users email read scopes are expected granted already (webhooks calls users.lookupByEmail); the human checks the live list in chat. TASK-209 notes gain users.list.

D12 Existing email-to-Slack resolutions (TASK-83.11 notes)
- Recommendation: no consumer changes; a note on TASK-83.11 that the people path exists and each tolerated resolution moves in its own shadowed task (people-and-accounts.md:96).

D13 Size
- About 1,000 production lines in 12 files plus people-and-accounts.md; all dark, one PR under the TASK-83 size exception (human 2026-12-17).

## 1. Steps (TDD: failing tests first in each)

1. domain.py: SlackMembership (MEMBER, GUEST, INVITED); AccountState (account, person_id | None, active, display_name, email, membership, fingerprint); Link.flag_reason; IdentityState.email_key.
2. store.py: email_key on identity claims (create_person, refresh_profile; backfill counted `email_keyed` in the Google report); accounts_in(platform, tenant, *, max_items) (PEOPLE_ACCOUNTS_LIMIT_EXCEEDED); upsert_account (MustNotExist put for a new claim, attribute update otherwise, never touching person_id); set_account_active; flag_link and unflag_link (link update + flag item keyed by the claim key, guarded on the holder); sso_email links record the evidence pair; link() on an existing account claim keeps its attributes (update guarded person_id None).
3. sso_email.py: SsoEmailSource and the pure decide(evidence, matches, source, today) -> Verdict (LINK, NO_MATCH, AMBIGUOUS, DOMAIN_REFUSED, INELIGIBLE, SOURCE_UNCONFIRMED) and recheck(link evidence, current pair, matches, eligible, source) -> keep / flag(reason) / unflag, shared by TASK-83.8/83.16; email_key() helper.
4. adapters/slack.py: SlackMembers Protocol, SlackMember mapping (D2 key, D4 skips, D5 bot rule), AsyncWebClient paging.
5. account_import.py: SlackAccountImport.run(apply) -> OperationResult[AccountImportReport]: list, identities_in, accounts_in, plan (creates, refreshes, deactivations, reactivations, links, flags, unflags), guard, apply; dry run counts only. IdentityImport (service.py) writes email_key.
6. settings.py and config/base.toml: slack_import_mode (off), slack_import_interval_minutes 60, slack_import_lease_ttl_seconds 900, slack_import_max_deactivations 25, slack_import_max_accounts 20000, sso_email_sources (), sso_email_reconfirm_days 365.
7. providers.py build_slack_import; entrypoints/slack_import_job.py (people_slack_import_run counts, failure line, guard and unconfirmed-source warnings); plugin.py registers it (register_interval with lease; off returns False; no Slack tenant warns).
8. api.py: AccountState, SlackMembership, accounts_in, Link.flag_reason, email_key(), slack_account(tenant, user_id) (the one key builder consumers use); README.
9. decisions/people-and-accounts.md: D1-D10 rules, D4 and D5 wording fixes, the configuration.md cross-reference fix (:39), changelog line.

## 2. AC traceability
- #1 steps 2, 4, 5: test_people_slack_import_runs (one account per member), test_people_store_accounts (conformance).
- #2 steps 3, 5: test_people_sso_email_decide (guest, no match, several, domain, unconfirmed source), test_people_slack_import_runs (audit event).
- #3 steps 2, 3, 5: diverged email flags once, never relinks; flag clears when evidence agrees again.
- #4 steps 2, 5: re-run creates nothing (alias part per D3).
- #5 steps 6, 7: off by default; only users.list is called.
- #6 steps 4, 7: adapter on the factory; register_interval with lease_ttl.
- #7 gates.
- #8 steps 3, 4: bot, workflow bot, bot_id, Slackbot, Connect, other team, unmarked workspace never linked; is_app_user member links.
- #9 step 4 per D3.

## 3. Test matrix
- Happy: member with one matching active identity links (sso_email, audited); re-run unchanged writes nothing.
- Boundary: two identities share the email_key (AMBIGUOUS); inactive identity only (NO_MATCH); domain outside allowed (DOMAIN_REFUSED); invited, unconfirmed email, guest (INELIGIBLE); confirmed_on older than sso_email_reconfirm_days (SOURCE_UNCONFIRMED, no new link, existing kept); empty sso_email_sources links nobody; is_app_user member links.
- Skips: is_bot, is_workflow_bot, profile bot_id, USLACKBOT, is_stranger, is_external, other team_id, enterprise mismatch, deleted never seen.
- Lifecycle: deleted turns account inactive and keeps the link; return reactivates; guard at 26 deactivations and at a listing with no eligible member.
- Flags: email changed, demoted to guest, source removed, evidence now ambiguous: flagged once and audited; re-run reports flagged_open, writes nothing; evidence agrees again: unflagged and audited; linked identity inactive: no flag.
- Privacy: no log line or audit record carries an email or email_key (assert on captured logs and audit fakes).
- Failure: a transient error on page 2 writes nothing (stopped); enterprise_user without configured enterprise writes nothing; accounts over max fail whole.
- Google side: create and refresh write email_key; a claim without it is backfilled once, counted email_keyed, no audit.
- Job: off registers nothing; dry run calls run(apply=False); lease_ttl passed.
Files: unit/capabilities/people/test_people_slack_import_runs.py, test_people_sso_email_decide.py, test_people_slack_members_list.py, test_people_slack_import_job_registers.py, test_people_settings_load.py (extended), test_people_google_import_runs.py (extended); integration/capabilities/people/test_people_store_accounts.py.

## 4. Assumptions and doubts
- The bot already holds the users read and users email read scopes: the human checks the live list in chat before the dry run.
- With a workspace token, users.list returns that workspace's users (users.list page: team_id only for org tokens); Slack Connect users, if returned, carry is_stranger or another team_id.
- Google primary emails and Slack profile emails compare equal after lowercasing: checked on the dry-run counts (link_no_match).
- The EDPB guidelines read are the consultation version; the ICO page is under review. D1 does not depend on their final wording.

## 5. Blast radius and rollback
- Merge: nothing runs (slack_import_mode off, sso_email_sources empty). If the Google import already runs in apply, it writes email_key once per identity claim (no person write, no audit).
- Dry run: hourly ceil(users / 200) users.list calls (Tier 2 allows 20+ a minute), two people-table queries, no writes, one people_slack_import_run line.
- Apply: first run one claim write per account, then only changes; links only after an sso_email_sources entry with SRE's dated confirmation is merged.
- Rollback: one revert; written claims and email_key attributes are inert without the code. No terraform, IAM, SSM or env-name change: bin/deploy-checks.zsh does not apply.

## 6. Domain-model evolution
- Entities: Account (key unchanged), AccountState (new read model), Link (+flag_reason, evidence pair), IdentityState (+email_key), SsoEmailSource (settings value).
- Scenarios: one person with Slack and Backstage accounts (two links, one person); guest promoted (unlinked then linked); member demoted (flag); email reused by a new hire (old identity inactive, new identity matches, the old link flags on its evidence, never moves); workspace joins Enterprise (run stops, alias task); same email in Google and Entra (AMBIGUOUS only within one source's IdP tenant; joins stay TASK-83.14); confirmation lapses (no new links, old ones kept).
- Cardinality: account 0..1 person; person 0..n accounts; email_key 0..n identities (never unique).
- Compatibility: additive attributes; no key change; claims without email_key backfilled by the identity import.

## 7. Second pass: what changed after the draft
Checked against every current ADR, both lanes' open PRs (#2041, #2042, #2000) and the sibling tasks.
1. TASK-83.16 and 83.8: email_key() and its normalization are exported from api.py, so a per-request lookup hashes exactly as the import does (D1).
2. TASK-83.7: flags keyed by the claim key, so a join (TASK-83.14) moves nothing for them; the evidence pair lets a kept link stay quiet (D8).
3. Offboarding noise: an inactive linked identity does not flag (D8).
4. TASK-165.2.5/165.2.7 (Lane A): slack_account(tenant, user_id) in api.py is the one key builder (D2); the derived chat home ships with its first reader (D9); the note goes to Lane A through doc-11.
5. H193 readability: the Google backfill counts as email_keyed (D1).
6. TASK-83.17: the scrub also covers account claims (display_name, email) of inactive people and inactive unlinked accounts, and email_key attributes and link evidence pairs (personal data, D1).
7. TASK-83.15: the on-demand trigger covers both imports under their own lease names.
8. TASK-231 and TASK-209: TASK-231 gains new flags, the Slack import guard and unconfirmed sources as notice sources; TASK-209's method map gains users.list.
## Research revision (v2)
9. D1: email_key is personal data, never logged, scrubbed; v1's NIST citation withdrawn; HMAC is the upgrade path if a hash leaves the table; GSI staleness is covered by the next import's ambiguity re-check.
10. D4: the incident-coordination.md:48 citation is an analogy; the storage rule is a gap fixed in the ADR.
11. D5: bots are excluded by is_bot, is_workflow_bot, profile bot_id or USLACKBOT; is_app_user does not exclude.
12. D6: sso_email_reconfirm_days (365) added; a lapsed date blocks new links without flagging old ones.
13. D8: flags clear themselves when the evidence agrees again (Entra pattern) and are reported once; ambiguity added as a reason; people.link.unflag added.
14. D9 and D10: unchanged, now backed by SCIM §2.4, PagerDuty, OWASP and AU-2.
No shared ADR, scope list, CLAUDE.md, skill, .github/ or bin/ file is edited. Overlap: config/base.toml with #2042 (other hunks) and #2041 ([people]).

## Scope changes on approval (cascade)
- TASK-83.6 AC #4 and #9 reworded per D3; a new task "Record Slack Enterprise id aliases through migration.exchange when the workspace joins an Enterprise org" (parent TASK-83), which also weighs the Enterprise audit-log SSO events.
- Notes on TASK-83.16 (D1 GSI on email_key and the next-import re-check, D6 source entry and reconfirm period), 83.17 (item 6), 83.15 (item 7), 83.7 (D8 keep records the evidence pair, D9 home override), 83.11 (D12), TASK-231 and TASK-209 (item 8), TASK-191 (people.link.flag, people.link.unflag).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-17 (TASK-83.3 plan D3, human): the people table has no index. Decide at planning how sso_email finds 'exactly one active identity' by email: a Directory lookup by email, or an email index on identity claims (eventually consistent, never a uniqueness check). An index ships in a terraform change merged and applied before the code that queries it, with its iam.tf /index/* line, local copy and drift test.

2026-12-17 (TASK-83.4 plan v1, human-approved): 83.4 ships link_account/unlink_account (soft removal: the claim's person_id cleared under an Expected guard, the link marked removed). This task adds homes (sk home#<kind>; the chat home on the first sso_email link), unlinked account claims (claim item without person_id) and alias claims (alias_of), the flagged state on an sso_email link, and the email lookup (index terraform-first or a Directory lookup, 83.3 D3).

2026-12-17 (plan v2, human-approved; scopes confirmed in chat): D1-D13 approved as written in the plan. AC #1, #4, #8, #9 reworded to match D2, D3 and D5 (aliases and migration.exchange moved to TASK-83.19). D9 supersedes the TASK-83.4 cascade note: no stored chat home; a home item is only an explicit override (TASK-83.7) and the derived default ships with its first reader. Next: list unsettled implementation decisions, then TDD on task-83.6-people-slack-accounts once #2041 merges.

2026-12-17 (TASK-83.6 implementation decisions I1-I9, human-approved), after a program-scope assessment (ADRs, open docs, both lanes' tasks, online practice):
- I1 layout: only layout-table names (feature-packages.md:25-42, bin/package_layout.toml). The Slack import goes in service.py beside IdentityImport; decide()/recheck() and EmailKey in domain.py (pure rules); the SlackMembers Protocol in interfaces.py; the adapter in adapters/slack.py; the job in entrypoints/slack_import_job.py; store.py stays one file (~970 lines; pylint max-module-lines default 1000). Replaces plan v2's account_import.py and sso_email.py.
- I2 surface: api.py exports no new function (plugin-architecture.md:94, :87-88). Account.slack(tenant, user_id) is a classmethod on the exported Account; Link.flag_reason is a field. EmailKey, decide() and recheck() stay private until TASK-83.16 exports them. Import-only writes stay on RecordPeople (TASK-83.5 precedent). Replaces plan v2 step 8's email_key() and slack_account().
- I3 change detection: compare the attributes stored on the account claim; no account fingerprint (Entra provisioning skips objects that already match).
- I4 normalization: strip then lower(), ASCII only; a non-ASCII email gets no email_key and never auto-links (counted link_non_ascii); only directory-read values are compared (RFC 8265 lower not casefold; RFC 5321 §2.4; GitHub 2019 dotless-i). The rule goes in people-and-accounts.md.
- I5 aliases: primary email only; an alias match would only ever be a TASK-83.7 suggestion (Google NameID is the primary email; Entra soft-matches the primary SMTP address and Microsoft advises soft match off).
- I6 settings: [[people.sso_email_sources]] array of tables, a frozen BaseModel entry with extra=forbid and a uniqueness validator (server/security/settings.py GroupEntry precedent), confirmed_on a TOML date, no confirmer name; providers convert to a frozen dataclass.
- I7 tenant: a source names its IdP; the IdP tenant comes from ConfiguredSystems (Google customer id, as identity claims are keyed); an unconfigured IdP is ignored with a warning. The customer-id vs primary-domain conflict (configuration.md:21 vs authorization.md:38, workplace-systems.md:42) is noted on TASK-131.
- I8 run bound: each import runs under asyncio.timeout(lease_ttl - 60 s), the Google job too; a timeout during listing writes nothing, during writes stops between guarded writes (reported stopped); Expected guards make an overlapping run conflict, not corrupt (Kleppmann fencing; Kubernetes activeDeadlineSeconds). Slack client on the [slack] defaults (10 s, 2 retries). Rule added to reliability.md.
- I9 live-data checks: the dry run counts email_not_lowercase and link_no_match (no addresses).

2026-12-17 implementation verified: AC trace: #1 Account.slack keyed by the configured tenant and enterprise_user.id when present (test_people_slack_import_runs, test_people_slack_members_list); #2 decide_sso_email and link_sso_email, audited people.link.create (test_people_sso_email_decide, test_people_store_account_writes over in-memory and moto); #3 recheck flags diverged, ambiguous, ineligible and removed-source links, never moves, unflags on agreement; #4 rerun writes nothing new; #5 slack_import_mode off by default, no Slack write (users.list only); #6 adapters/slack.py on get_async_slack_web_client, register_slack_import_job Tier-2 with lease; #8 bots, Slack Connect, unmarked and lapsed sources never linked, is_app_user not read; #9 Enterprise ids without a configured enterprise stop the run unwritten. I8: both import jobs run under asyncio.timeout(lease - min(60, lease/10)). Gates: ruff check and format clean; people unit and integration tests 213 passed; pinning tests (contracts, server configuration and plugins, lifespan scheduler, bin, slack integration) 1339 passed; make check-import-contracts, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references OK; full mypy once: the 4 errors in people files fixed, 28 remaining are in untouched files (infrastructure/i18n, modules/webhooks, modules/role); mypy on the people package and its tests: no issues. CI runs the full pytest. ADRs: people-and-accounts.md (account key, storage scope, eligibility, sso_email_sources, email normalization and email_key, evidence and flags, migration line, checks) and reliability.md (Tier-2 run bounded by its lease).

2026-12-17 (#2044 Copilot review): a listing that would make the tenant hold more than max_accounts (Slack) or max_identities (Google) fails before any write; save_account updates are guarded on the claim's seen_at and Google refreshes on the fingerprint and email key as read (WRITE_CONFLICT on a stale read); a timed-out run returns only after its in-flight worker call (pinned by a test). Kept: Enterprise-mode scope (TASK-83.19 note) and no flag on a deleted or absent account (offboarding), both now explicit in people-and-accounts.md.

2026-12-18 (TASK-83.16 plan v2 P3, human): I2 superseded: EmailKey, decide_sso_email and recheck_sso_email stay private; the people api.py exports a CallerResolver that applies them, which TASK-83.16 (Backstage) and TASK-83.8 (Slack) call.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Slack workspace users are imported as people accounts by a scheduled, read-only Tier-2 job (people.slack_import, off by default): keyed by the configured tenant and enterprise_user.id when present, full members, guests and invited users stored unlinked, bots and other-organisation users never stored, deleted users deactivated under a guard. Full SSO members link by sso_email through a dated [[people.sso_email_sources]] entry and the identity claims' email_key; links record their evidence, are re-checked each run, and are flagged (never moved) when it no longer holds. Both import jobs are bounded by their lease. Enterprise aliases are TASK-83.19.
<!-- SECTION:FINAL_SUMMARY:END -->
