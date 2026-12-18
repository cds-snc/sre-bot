---
id: TASK-83.7
title: >-
  Let SRE link accounts outside SSO, join people across IdPs and resolve flagged
  links
status: In Progress
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-18T19:09:00Z'
labels:
  - identity
dependencies:
  - TASK-83.5
  - TASK-83.6
  - TASK-129
references:
  - decisions/people-and-accounts.md
  - decisions/security.md
  - https://github.com/cds-snc/sre-bot/issues/1631
parent_task_id: TASK-83
priority: medium
ordinal: 174000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
With the IdP import (TASK-83.5) and sso_email links (TASK-83.6), most accounts link without manual work (decisions/people-and-accounts.md, Accepted 2026-09-25). SRE handles three cases by hand:
- an account outside SSO, such as a Slack guest who should be recognised;
- a flagged sso_email link whose evidence diverged;
- a human with identities in two IdPs, who starts as two people. A shared email may suggest a join, but only an SRE action creates one.

Who counts as SRE is an IdP-group access policy (TASK-129). The interface (a Slack command and modal, or an HTTP admin endpoint) is chosen during planning.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Only callers allowed by the feature's access policy (TASK-129) can create, confirm or remove links or joins
- [ ] #2 Suggested cross-IdP joins come from shared attributes and are listed for review; they never create a join on their own
- [ ] #3 An admin link or join records admin provenance and one audit event naming who made it
- [ ] #4 A link to an identity or account already claimed by another person is rejected and shown to the reviewer
- [ ] #5 Resolving a flagged sso_email link either keeps it (audited) or removes it, leaving the account unlinked
- [ ] #6 Full test suite and ruff pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
- [ ] #7 Removing a link discards the person's cached authorization verdict and the removed identity or account no longer resolves to the person; undoing a join reverses the tombstone and moves back, in one atomic write, exactly the identities, accounts and homes the join recorded (ones linked after it stay unless SRE moves them in the same action), so those no longer resolve to the survivor, and discards both people's cached verdicts (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
# TASK-83.7 plan v1 (2026-12-18, approved by the human 2026-12-18; P7: TASK-131.2.2 is not held by the webhooks pause)

SRE links accounts outside SSO, resolves flagged links, and the person is told when an account is linked to them or unlinked (link notice). Slack-first, no Backstage part.

## Program-scope assessment (decisions)

Each: ADR / prior / upcoming / practice, then the recommendation.

**P1 Decomposition.** Size gate trips (four surfaces: notice, admin service and HTTP, authorization, Slack binding; ~1,200 production LOC). Prior: TASK-83.6 I-decision "start with a move-only store.py split" (83.7 notes, human 2026-12-17); split-by-production-impact ruling (implementation-planning). Size exception for every TASK-83 subtask (human 2026-12-17), but the notice gates the Slack apply and should not wait the admin work.
Recommend TASK-83.7 becomes the coordinator, with:
- 83.7.1 move-only: store.py into store/ (feature-packages.md:43 lets only service.py and domain.py grow, so it amends that line and bin/package_layout.toml together). No behaviour.
- 83.7.2 link notice (dark: no link is made in production while the Slack import runs dry_run and backstage_link_mode is off).
- 83.7.3 admin operations in the people service, HTTP routes `/api/v1/people/...`, and person-aware membership with the verdict key (dark: no production role grants the permission).
- 83.7.4 `/sre people` Slack binding (production-visible: the command exists, refuses everyone until a role grants it).
- 83.7.5 SRE join, unjoin and suggested joins, waiting TASK-83.13 (P10).

**P2 Notice channel.** ADR: people-and-accounts.md:95 records the gap; :78 announces joins on chat homes and to the absorbed identity's email; no mail capability in workplace-systems.md (gap). Practice: NIST SP 800-63C-4 §3.8 SHALL notify on add and on remove (not on termination), names no channel or content; SP 800-63B-4 §4.1.2.1 and §4.6 (authenticators, by analogy only) want a channel independent of the one being bound, to every notification address; Keycloak confirms by the existing account's email. Read 2026-12-18.
Recommend: a Slack DM to the account linked or unlinked, and, when the person holds another active Slack account, to that one as well (independent channel for admin links of guests). An `sso_email` Slack link was asserted by the IdP to the same human, so the DM to it reaches who the IdP authenticated. A Backstage link is told through the person's active Slack accounts. No active Slack account: the notice stays pending and is delivered once one is linked. Email is a recorded gap, built with the first mail capability (it needs a mail-send grant for the bot's Workspace user, an org change), not here.
Alternative: email now to the identity's primary address (new mail adapter and grant; blocks the Slack apply on an org change).

**P3 Notice durability.** ADR: observability.md:65 (record follows commit); no outbox rule. Prior: flag item pattern `flag#link` (83.6 D-decisions). Upcoming: TASK-34 queue has no production consumer and needs the scheduler (Lane A item 2).
Recommend: the link or unlink write also sets `notice_due_at` on the link and a `notice#link` listing item, in the same atomic write; a Tier-2 job `people_link_notice` (every 5 minutes, lease) sends due notices, at most `[people] link_notice_max_per_run` (50), and clears the item; an admin action also tries at once after commit. Slack's permanent refusals (`user_not_found`, `user_disabled`, `channel_not_found`) close it as undeliverable, counted and logged at WARN; transient errors stay due. Setting `[people] link_notice_mode` off|apply, default off (off writes nothing due, so the job is inert).
Alternative: TASK-34's queue as first consumer (needs `[queue] enabled` and the scheduler first).

**P4 Content and language.** ADR: languages.md:24 (direct interactions in the user's language), oncall.md 2026-12-17 (DM in the recipient's locale, K10, `users.info include_locale`); people-and-accounts.md:14 (an address only in a private view). Practice: 800-63B-4 §4.6 (instructions and contact on repudiation), 800-63C-4 §3.5.3 redress.
Recommend: EN/FR catalogue in `capabilities/people/locales/`, sent in the recipient's Slack locale, else the instance's first language; it says what changed (your Slack account linked to or unlinked from your record as `<display name>`), when, by whom (the directory import, a Backstage sign-in, or SRE `<@admin>`) and an admin's reason; "not you?" points to `[people] link_notice_contact_channel` (a channel id). No email in the text.

**P5 What sends a notice.** ADR: 800-63C-4 §3.8 add and remove. Recommend: link created (sso_email by import or request, admin) and link removed (admin, flag resolved by removal). No notice for flag, unflag, keep, identity or account turning inactive (offboarding, the IdP's notice), or a person's deactivation.

**P6 Admin interface.** ADR: gap at program level; webhooks.md:154 API first; oncall.md (both Slack and `/api/v1/oncall`); feedback: bot runs standalone, API first, chat optional. errors-and-http.md:28-30, :58.
Recommend: operations on the people service (the API), HTTP routes under `/api/v1/people/` (list flags, list unlinked accounts, link, unlink, resolve a flag) and the `/sre people` Slack binding in `capabilities/people/entrypoints/slack.py` (oncall precedent, oncall.md:66). Both behind one permission `people.link.manage` (write, privileged: the lists hold personal data and a link moves access).

**P7 Authorizing SRE from Slack.** ADR: authorization.md:31-50 (roles from groups; privileged always re-checks); membership.py:6 (moving from display email to the linked person changes the adapter only); authorization.md:109 (no group role in production until TASK-131.2.2). Prior: TASK-221.4.2 K11 (Slack callers carry no email, so no group role reaches them). Upcoming: TASK-83.8 resolves Slack callers at the entry point (waits TASK-26.2); TASK-131.2.2 (Lane B item 3, webhooks_admin).
Recommend: the people Slack handler resolves its caller to a person through the people API (`TODO(TASK-83.8)`: the entry point takes it over); the Google membership adapter asks by the person's active identity subjects when the actor's person is linked and not flagged, by display email otherwise; the authorizer's verdict key gains the person link, so an unlink or join changes the key on every task without a hook (AC #7's verdict discard). Production role for SRE: a separate one-line production.toml PR after TASK-131.2.2. Question for you: is TASK-131.2.2 (a role, no webhook behaviour) held by the webhooks holiday pause? If yes, SRE admin from Slack starts 2027-01-12 at the earliest.

**P8 Naming the person.** ADR: people-and-accounts.md:116 (no email joins outside the sso_email rule; an SRE's lookup is not a join); :60 (guests unlinked until SRE links). Recommend: SRE names the person by mentioning their linked Slack account or by the IdP primary email (exact `email_key` match on one active identity); a modal shows the person's name and identity before commit; a reason is required (one line, capped, observability.md:61). Slack Connect users and bots are never stored, so never linkable. AC #4: a claimed account is refused, and the reply names the holder (person id and name, ephemeral).

**P9 Flag resolution.** ADR: people-and-accounts.md:58, security.md:22 (a flagged link keeps its person for display, grants nothing). Prior: 83.6 D8 (keep records the current evidence pair). Recommend: keep records the current pair, clears the flag item, audited `people.link.keep` with reason; remove is an admin unlink (notice), the account left unlinked; self-clearing unchanged.

**P10 Joins.** ADR: people-and-accounts.md:63-80, :107 (self-service join only when a second IdP is trusted); cloud-portability.md:71 (100 writes per atomic write, gap for joins). Practice: Okta and Entra keep admin accounts out of linking. Upcoming: TASK-83.13 (Entra) depends on 83.7, TASK-83.14 self-service join.
Recommend: defer SRE join, unjoin and suggestions to 83.7.5, waiting TASK-83.13: with one IdP no suggestion can arise, and a human's second Google account is usually a privileged admin account that must not merge (roles are the union). AC #2 and AC #7's join half move there; 83.7.5 decides the 100-write bound.

**P11 Audit.** ADR: observability.md:54-63; people-and-accounts.md:144 (Slack actor reference). Recommend: actor = the Slack actor reference with its person link, surface chat (HTTP: the request's actor, surface api); events `people.link.create`/`people.link.remove` with `admin` provenance and reason, new `people.link.keep`; notice delivery is logged (`people_link_notice`), not audited.

**P12 ADR edits (ride with each slice).** people-and-accounts.md: the notice rule replaces the gap at :95 (83.7.2), joins deferred to 83.7.5; feature-packages.md:43 store.py may grow (83.7.1); authorization.md: membership by the linked person and the verdict key (83.7.3).

## Steps per slice (files)

83.7.1: app/capabilities/people/store.py -> store/ (links, flags, accounts, identities, shared helpers; split points store.py:299, 373-441, 498-597, 654-860, 915-980); imports in service.py, providers.py, tests; decisions/feature-packages.md:43; app/bin/package_layout.toml. Verbatim moves only.
83.7.2: domain.py (LinkNotice, NoticeKind), store/ (notice_due on link and unlink writes, notice#link item, due listing, close), interfaces.py (LinkNotices port), adapters/slack.py (DM via chat.postMessage to the user id, users.info locale), service.py (notice job use case), entrypoints/link_notice_job.py, plugin.py (job, i18n), settings.py + config/base.toml ([people] link_notice_mode, link_notice_max_per_run, link_notice_contact_channel), locales/people.{en-US,fr-FR}.yml, decisions/people-and-accounts.md.
83.7.3: service.py (admin link, unlink, list flags, list unlinked, keep, remove), store/ (flag listing, keep), entrypoints/http_admin.py, plugin.py (permission, router), server/security/authorizer.py (key), the Google membership adapter, decisions/authorization.md.
83.7.4: entrypoints/slack.py (`/sre people` list, link, unlink, flags with Keep and Remove buttons, modal), plugin.py, locales.

## AC traceability

#1 -> 83.7.3 (permission on routes) and 83.7.4 (Slack); tests test_people_admin_routes_authorize, test_people_slack_admin_authorize.
#2 -> 83.7.5. #3 -> 83.7.3 test_people_admin_link_audit. #4 -> 83.7.3 test_people_admin_link_conflict. #5 -> 83.7.3 test_people_flag_resolve.
#7 -> 83.7.3 test_security_authorizer_verdict_key (unlink half); join half 83.7.5. #6 each slice.
New AC on 83.7.2: the person is notified on link and unlink (test_people_link_notice_send, _due, _undeliverable, _locale).

## Test matrix (83.7.2 and 83.7.3)

Happy: notice sent EN and FR by locale; admin link of a guest notifies both accounts; keep clears flag with evidence. Boundary: max per run; no active Slack account stays due; mode off writes nothing due. Failure: Slack transient keeps due; permanent closes undeliverable; claimed account refused naming the holder, nothing written; stale flag (already cleared) answers 409. Authorization: non-member 403; flagged or unlinked Slack caller refused; unlink changes the verdict key (no cached yes after unlink).

## Assumptions and doubts

- A bot can DM a single-channel guest (Slack documents member-to-guest DMs only): verify on the dev workspace before 83.7.4 relies on it; refusal closes the notice as undeliverable.
- chat:write and users:read already granted (users.info include_locale is used by oncall): verify the manifest scopes; no im:write needed when posting to a user id.
- The Directory `members.hasMember` accepts the user id as memberKey: verify on the dev tenant in 83.7.3.

## Blast radius and rollback

83.7.1 none (moves). 83.7.2 dark (mode off; no production link yet); one revert. 83.7.3 dark routes (403 for all without a role); the verdict key change touches every authorization decision: a revert restores it; the membership adapter change only applies to linked person actors, none in production. 83.7.4 adds a visible `/sre people` that refuses everyone until the role PR; one revert. Turning `link_notice_mode = "apply"` is its own one-line PR, before the Slack import's apply.

## Domain-model evolution

Link gains `notice_due_at` (optional, absent on old items: no backfill, absent = nothing due) and a `notice#link` listing item; `kept_evidence` reuses 83.6's evidence pair. No person or claim shape change. Joins untouched (83.7.5).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25: an SRE join takes a recorded reason and leaves the absorbed person as a merged_into tombstone. SRE can split a join by reversing the tombstone, with an audit record. The self-service join is TASK-83.14.

2026-12-17 (TASK-83.3 plan D8, human): write_atomically has Put and Update only. Removing a link removes a claim and a link together, so this task adds a guarded delete to the atomic write (or keeps the claim with person_id cleared and the link marked removed; decide at planning). TASK-83.14's unjoin reuses it.

2026-12-17 (TASK-83.4 plan v1, human-approved): D5 soft removal replaces the guarded delete in write_atomically: unlink is one atomic write that clears the claim's person_id with expected={person_id: <person>} and marks the link removed (removed_at, removed_provenance); re-linking takes over a cleared claim with Expected({person_id: None}). No records-contract change here (supersedes the 83.3 D8 cascade note). If the authorization verdict cache needs a signal on unlink or join, its hookspec (the people capability's first) lands here.

2026-12-17 (TASK-83.6 plan v2, human-approved): flags are a flag_reason and flagged_at on the link plus an item pk flag#link, sk the account's claim key, so listing flags is one query and a join moves nothing for them. A flag clears itself when the evidence agrees again (people.link.unflag); keeping a flagged link records the current evidence pair (account email_key, identity email_key) on the link, so only a new divergence flags again; removing it unlinks. Homes: no stored default exists; a home item is only SRE's explicit override (like SCIM's optional primary), and the default is derived from links. Guests and invited users are stored as unlinked accounts (accounts_in) for SRE to link.

2026-12-17 (TASK-83.6 implementation decisions I1-I9, human-approved): store.py reaches about 970 lines with TASK-83.6. Start this task with a move-only PR splitting store.py, which first needs store.py added to grows_into_package in decisions/feature-packages.md and bin/package_layout.toml (they change together). Alias-address matches, if ever added, are suggestions here (AC #2), never automatic links.

2026-12-18 (TASK-83.16 plan v2 P15, human): scope gains the link notice: the person is notified when a platform account is linked to them or unlinked (NIST SP 800-63C-4 section 3.8), for sso_email links made by the Slack import and by Backstage requests alike; people-and-accounts.md records the gap until then.

2026-12-18 (TASK-83.16 I8, human): the link notice gates production: TASK-83.16's backstage_link_mode apply and the Slack import's apply wait it. Slack link: DM to the linked Slack account; Backstage link: through the person's linked Slack account, fallback decided here.

2026-12-18 (human): plan v1 P1-P12 approved as written. P7: TASK-131.2.2 (the first production group role, webhooks_admin) is a role, not webhook behaviour, and is not held by the webhooks holiday pause; the SRE people role follows it in its own one-line production.toml PR. TASK-83.7 is the coordinator of TASK-83.7.1 to 83.7.5; AC #2 and AC #7's join half are delivered by TASK-83.7.5, AC #1 and #3-#5 and AC #7's unlink half by 83.7.3 and 83.7.4.

2026-12-18 (human, TASK-83.7.1 I1): RecordPeople stays one class. If it keeps growing, the next step is composition, one repository per aggregate (Cosmic Python ch. 7): the Person aggregate (person, links, claims, flags) apart from the imports' account and identity records, each with its own fake. That is an API change in its own PR, not planned until a reader needs it.
<!-- SECTION:NOTES:END -->
