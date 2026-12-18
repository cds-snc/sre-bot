---
id: TASK-83.7.2
title: Notify a person in Slack when an account is linked to them or unlinked
status: Done
assignee: []
created_date: '2026-12-18T18:48:00Z'
updated_date: '2026-12-18T20:38:00Z'
labels:
  - identity
dependencies:
  - TASK-83.7.1
references:
  - decisions/people-and-accounts.md
  - decisions/languages.md
  - https://pages.nist.gov/800-63-4/sp800-63c/Federation/
parent_task_id: TASK-83.7
priority: high
ordinal: 655000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Link notice (TASK-83.7 plan v1 P2-P5, approved 2026-12-18; NIST SP 800-63C-4 3.8). It gates production linking: the Slack import's apply and TASK-83.16's backstage_link_mode wait it. A link made or removed (sso_email by the Slack import or a Backstage request, admin) sets notice_due_at on the link and a notice#link listing item in the same atomic write. A Tier-2 job people_link_notice (every 5 minutes, lease) sends due notices as a Slack DM to the linked or unlinked account and to the person's other active Slack accounts, in the recipient's Slack locale (users.info include_locale) else the instance's first language, at most [people] link_notice_max_per_run (50) a run. Slack's permanent refusals close a notice as undeliverable (counted, WARN); transient errors keep it due; a person with no active Slack account keeps it due until one is linked. [people] link_notice_mode off|apply, default off (off writes nothing due). Text: what changed, when, by whom (the directory import, a Backstage sign-in, SRE), an admin's reason, and a 'not you?' pointer to [people] link_notice_contact_channel; no email. No notice for flag, unflag, keep, or anything turning inactive. Email is a recorded gap until a mail capability exists. people-and-accounts.md replaces the gap line with the notice rule.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A link created or removed writes the due notice with the link in one atomic write when link_notice_mode is apply, and nothing due when off (tests)
- [x] #2 The notice job sends each due notice once as a Slack DM to the account and to the person's other active Slack accounts, in the recipient's locale, at most link_notice_max_per_run a run, under a lease (tests)
- [x] #3 A permanent Slack refusal closes the notice as undeliverable and is counted; a transient error keeps it due; a person with no active Slack account keeps it due (tests)
- [x] #4 EN and FR catalogue entries exist with parity; the text names the change, when, who, an admin's reason and the contact channel, and holds no email (tests)
- [x] #5 decisions/people-and-accounts.md states the notice rule in place of the gap
- [x] #6 Ruff, targeted tests and the make checks pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-18 (human): implementation decisions J1-J10 approved as recommended (full text in the TASK-83.7 plan file, section 'TASK-83.7.2 implementation decisions v1'). J1: one notice#link item per link or unlink event (sk <claim key>#<event time>), carrying kind, time, by, admin and reason, account and person id, no email; added to the existing atomic write when the service passes a draft; no notice_due_at on the link (amends P3); key query on the partition, no index; closing is a conditional delete; no notice for the IdP identity link written at person creation. J2: Tier-2 job people_link_notice, [people] link_notice_interval_seconds 300, link_notice_lease_ttl_seconds 240, link_notice_max_per_run 50; registered only in apply with a Slack workspace; a coordination claim per reader, send then complete (at least once). J3: port LinkNoticeSender, adapter SlackLinkNotices (users.info include_locale; chat.postMessage to the user id on the write handle); undeliverable: user_not_found, user_not_visible, deleted, is_bot, channel_not_found, is_archived, not_in_channel, restricted_action, ekm_access_denied, user_disabled; operator fault stops the run: invalid_auth, not_authed, account_inactive, missing_scope, team_access_not_granted; anything else transient (ratelimited ends the run); corrects P3's list. J4: readers are the account named plus the person's other Slack links in the tenant, not removed, not flagged; delivered to one reader closes it; no reader keeps it due. J5: people.en-US/fr-FR catalogues, Slack date token, languages policy, [people] link_notice_contact_channel required in apply. J6: people_link_notice_run line (WARNING when undeliverable), people_link_notice_undeliverable per reader, operator faults to the job boundary with TODO(TASK-231); TASK-231 gains this caller. J7: people-and-accounts.md:95 replaced by the notice rule. J8: modes off|apply; settings refuse slack_import_mode or backstage_link_mode = apply while link_notice_mode is off. J9: the first Slack apply DMs every linked member; its PR carries a staff announcement posted before the merge. J10: test files as listed.

2026-12-18 implementation: J1-J10 as approved, with two changes found during TDD. (1) J2's per-reader coordination claims are replaced by a record on the notice itself (told map by Slack user id, under a version guard, reliability.md 2026-12-17 guarded-writes rule): completed claim records expire after record_ttl_seconds (3600), so a reader already told would be told again every hour while another reader kept failing; the record lives as long as the notice. (2) The notice sort key is <event time>#<account link sort> (J1 said <claim key>#<time>) so the listing reads the oldest first. Operator faults are logged once at ERROR by the job (the people jobs' precedent) rather than raised, with TODO(TASK-231). Verified: ruff clean; tests/unit/capabilities, tests/integration/capabilities (moto included), tests/unit/server, tests/integration/server, tests/unit/bin, tests/unit/infrastructure/configuration, the i18n hook discovery test: 3464 passed; lint-imports 21 kept; check_settings_key_ownership, check_package_shape, check_test_seams, check_task_references, check_exactly_once, check_fake_coverage and check_deploy_configuration (production, ssm) OK; full mypy 28 errors in 8 files, main's baseline, none in capabilities/people. app/.env.example not edited (the agent cannot read it): PEOPLE__LINK_NOTICE_* need no entry since the keys live in base.toml.

2026-12-18 Copilot review on #2058, five threads, all fixed: (1) Backstage apply is held to dry_run with people_backstage_link_held (WARNING) while no Slack tenant is configured, since no notice could be sent; (2) stored values (names, reasons, ids, the contact channel) are escaped for Slack markup before they enter the text; (3) closing a notice marks it closed under its version guard before the delete, and the listing skips closed items, so a stale run cannot close a notice another run changed; (4) the notice key ends with a random part, so two changes to one account at the same instant are two notices; (5) the users.info client is built with retries=0, like the write handle, so a rate limit reaches the job. Verified: ruff clean; tests/unit and tests/integration capabilities/people plus audit 427 passed; make checks OK; full mypy 28 errors in 8 files (main's baseline).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Link notices built dark (link_notice_mode off): notice#link item in the link change's atomic write, people.link_notice job DMs the account and the person's other Slack accounts in their language, per-reader record under a version guard, settings guard on slack_import_mode/backstage_link_mode apply, EN/FR catalogue, people-and-accounts.md rule.
<!-- SECTION:FINAL_SUMMARY:END -->
