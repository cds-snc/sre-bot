---
id: TASK-83.7
title: >-
  Let SRE link accounts outside SSO, join people across IdPs and resolve flagged
  links
status: To Do
assignee: []
created_date: 2026-09-10 16:18
updated_date: '2026-12-18T15:25:00Z'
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
- [ ] #6 Full test suite, ruff and mypy pass
- [ ] #7 Removing a link discards the person's cached authorization verdict and the removed identity or account no longer resolves to the person; undoing a join reverses the tombstone and moves back, in one atomic write, exactly the identities, accounts and homes the join recorded (ones linked after it stay unless SRE moves them in the same action), so those no longer resolve to the survivor, and discards both people's cached verdicts (people-and-accounts.md, 2026-12-09 review)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-09-25: an SRE join takes a recorded reason and leaves the absorbed person as a merged_into tombstone. SRE can split a join by reversing the tombstone, with an audit record. The self-service join is TASK-83.14.

2026-12-17 (TASK-83.3 plan D8, human): write_atomically has Put and Update only. Removing a link removes a claim and a link together, so this task adds a guarded delete to the atomic write (or keeps the claim with person_id cleared and the link marked removed; decide at planning). TASK-83.14's unjoin reuses it.

2026-12-17 (TASK-83.4 plan v1, human-approved): D5 soft removal replaces the guarded delete in write_atomically: unlink is one atomic write that clears the claim's person_id with expected={person_id: <person>} and marks the link removed (removed_at, removed_provenance); re-linking takes over a cleared claim with Expected({person_id: None}). No records-contract change here (supersedes the 83.3 D8 cascade note). If the authorization verdict cache needs a signal on unlink or join, its hookspec (the people capability's first) lands here.

2026-12-17 (TASK-83.6 plan v2, human-approved): flags are a flag_reason and flagged_at on the link plus an item pk flag#link, sk the account's claim key, so listing flags is one query and a join moves nothing for them. A flag clears itself when the evidence agrees again (people.link.unflag); keeping a flagged link records the current evidence pair (account email_key, identity email_key) on the link, so only a new divergence flags again; removing it unlinks. Homes: no stored default exists; a home item is only SRE's explicit override (like SCIM's optional primary), and the default is derived from links. Guests and invited users are stored as unlinked accounts (accounts_in) for SRE to link.

2026-12-17 (TASK-83.6 implementation decisions I1-I9, human-approved): store.py reaches about 970 lines with TASK-83.6. Start this task with a move-only PR splitting store.py, which first needs store.py added to grows_into_package in decisions/feature-packages.md and bin/package_layout.toml (they change together). Alias-address matches, if ever added, are suggestions here (AC #2), never automatic links.

2026-12-18 (TASK-83.16 plan v2 P15, human): scope gains the link notice: the person is notified when a platform account is linked to them or unlinked (NIST SP 800-63C-4 section 3.8), for sso_email links made by the Slack import and by Backstage requests alike; people-and-accounts.md records the gap until then.

2026-12-18 (TASK-83.16 I8, human): the link notice gates production: TASK-83.16's backstage_link_mode apply and the Slack import's apply wait it. Slack link: DM to the linked Slack account; Backstage link: through the person's linked Slack account, fallback decided here.
<!-- SECTION:NOTES:END -->
