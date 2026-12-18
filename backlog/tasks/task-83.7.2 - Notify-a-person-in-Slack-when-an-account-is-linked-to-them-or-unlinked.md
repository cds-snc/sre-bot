---
id: TASK-83.7.2
title: Notify a person in Slack when an account is linked to them or unlinked
status: To Do
assignee: []
created_date: '2026-12-18T18:48:00Z'
updated_date: '2026-12-18T19:37:00Z'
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
- [ ] #1 A link created or removed writes the due notice with the link in one atomic write when link_notice_mode is apply, and nothing due when off (tests)
- [ ] #2 The notice job sends each due notice once as a Slack DM to the account and to the person's other active Slack accounts, in the recipient's locale, at most link_notice_max_per_run a run, under a lease (tests)
- [ ] #3 A permanent Slack refusal closes the notice as undeliverable and is counted; a transient error keeps it due; a person with no active Slack account keeps it due (tests)
- [ ] #4 EN and FR catalogue entries exist with parity; the text names the change, when, who, an admin's reason and the contact channel, and holds no email (tests)
- [ ] #5 decisions/people-and-accounts.md states the notice rule in place of the gap
- [ ] #6 Ruff, targeted tests and the make checks pass, and full mypy adds no error to main's baseline (28 errors in 8 files on 2026-12-18; pre-existing errors are called out, not fixed)
<!-- AC:END -->
