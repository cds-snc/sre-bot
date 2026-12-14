---
id: DRAFT-14
title: Privacy flag on the incident record and policy-lead notification at declare
status: Draft
assignee: []
created_date: 2026-10-09 16:44
updated_date: '2026-12-14T23:05:00Z'
labels:
  - incident
  - features
dependencies: []
priority: low
type: enhancement
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Optional enhancement, not scheduled; needs the policy role to adopt it. The record carries a security flag (yes, no, unknown). This draft adds a privacy flag with the same three values, set at declare and changed from the update modal, used two ways: the policy lead is invited to the conversation when it is yes or unknown, and the comms AI drafting applies the same confirmation it applies to the security flag. Nothing is sent outside Slack; the organisation's privacy-breach reporting stays a human step the bot only reminds about.
<!-- SECTION:DESCRIPTION:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-14T23:05:00Z

---

2026-12-14 (from the archived planning docs and the incident runbook; human, 2026-12-10): two steps people do by hand today belong in this draft's scope when it is picked up. (1) At declare, the organisation's security mailbox gets a short description of the incident and the link to its channel; for a security incident declared with a private channel, the email names who to contact and no details. (2) A privacy breach is reported to the privacy management team through the department's form: the bot can remind the policy lead and link the form, and the report itself stays a human step.

---
<!-- COMMENTS:END -->
