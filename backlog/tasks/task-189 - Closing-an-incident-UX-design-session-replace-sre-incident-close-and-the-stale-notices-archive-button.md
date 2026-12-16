---
id: TASK-189
title: >-
  Closing an incident UX design session: replace /sre incident close and the
  stale notice's archive button
status: To Do
assignee: []
created_date: '2026-11-20T13:43:00Z'
updated_date: '2026-12-15T23:44:00Z'
labels:
  - incident
  - ux
  - design
dependencies: []
references:
  - decisions/incident-management.md
ordinal: 531000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Human-led design session (architecture mode, no code). /sre incident close and the stale notice's archive button were rebuilt as-is in response/ (TASK-145.8.5.3, archive_incident: find, join, change_status to Closed, archive the channel). Human 2026-11-20: the command's purpose is unclear and it is destructive when an inexperienced user runs it while the incident is still ongoing, so closing is designed afresh, not replicated; the command most likely goes away.

Evidence gathered 2026-11-20 (TASK-188 program-scope review): established tools keep the channel past resolution and archive it later, and archiving keeps it readable. PagerDuty archives by hand when the incident review is complete or 30 days after resolution, and keeps review discussion in the incident channel (pagerduty.com/eng/channels-are-free-why-we-gave-every-incident-its-own); FireHydrant archives at the Retrospective Completed milestone by default (docs.firehydrant.com/docs/runbook-step-archive-incident-channel); Rootly archives 24-48 h after Closed (docs.rootly.com/integrations/slack/workflows/archive-slack-channel); incident.io auto-archives 7, 14 or 28 days after close and runs a post-incident flow stage with its own tasks (docs.incident.io/incidents/lifecycle, incident.io/changelog/2022-01-10-auto-archive); Grafana one day after resolution with a warning; Jira Service Management after N days of inactivity, skipping channels linked to several incidents.

Gap in decisions/incident-management.md: when the conversation is archived relative to the postmortem is not decided. Today close archives at once, so postmortem's meeting post into the conversation is refused by conversation_is_writable (reading the transcript for draft should still work; verify that a bot can read an archived channel's history).

Questions for the session: who may close and what confirms it (a guard against closing an ongoing incident: status must be Resolved, a confirmation, a role); whether Closed is a status a person sets or the end of the postmortem stage; when and by what the conversation is archived (postmortem completed, a configurable delay as a typed setting per configuration.md, inactivity) and the warning before it; incidents with no postmortem; drills and verification incidents; what replaces the stale notice's archive button; whether /sre incident close is retired (migration.md step 4 retirement evidence: 90-day production usage) or kept as an explicit path; coordinated incidents (TASK-165: a parent closing with children open).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The closing flow is designed and approved by the human: who closes, the guard against closing an ongoing incident, and what Closed means relative to the postmortem
- [ ] #2 When and by what the conversation is archived is decided, with the warning and the case of an incident without a postmortem, and recorded in decisions/incident-management.md with cited practice
- [ ] #3 The fate of /sre incident close and the stale notice's archive button is decided with 90-day production usage evidence (migration.md step 4)
- [ ] #4 Implementation tasks are created or re-cut (the response archive service, the stale nudge in TASK-145.9.2 if affected, postmortem's meeting post) and placed in the doc-11 or doc-15 queue
- [ ] #5 Closing within a coordinated incident is designed: a parent with children still open, a child closing and its roll-up to the parent, and when each one's conversation is archived (TASK-165.5, TASK-165.3)
- [ ] #6 Nudge cadence and snooze are decided: how often a stale or overdue notice repeats, whether and how long Ignore delays it and where that is stored, designed together with TASK-192's overdue reminders in the same conversation
- [ ] #7 The closing flow writes the incident card's closed rendering (TASK-208) before the conversation is archived: chat.update answers is_inactive in an archived channel and the bot cannot unarchive
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-11-20 (human): closing a standard incident already has implications; closing a parent or a child of a coordinated incident (TASK-165) is in this session's scope (AC #5); TASK-165.5 plans against its outcome.

2026-12-15 (TASK-208 plan v3, human-approved; cascade): TASK-208.3 renders the card closed before the current archive path; the redesigned closing flow keeps that order.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-11-20T22:05:00Z

---

2026-11-20 (human, TASK-145.10 program-scope rulings): Closed comes after Reviewed or after a postmortem opt-out with a reason (TASK-147.1); archiving the conversation waits for it. The postmortem meeting lifecycle is TASK-145.10.6.

---

created: 2026-11-30T15:03:00Z

---

2026-11-30 (human, TASK-145.9.2 OQ4 and OQ8): AC added. Also resolve: the 2026-11-20 ruling (Closed comes after Reviewed, archiving waits for it) against the rebuilt archive button, which closes at once. TASK-145.9.2.4 keeps the three buttons and rewords Ignore's reply, which promised a 14-day delay that never happened.

---

created: 2026-12-01T20:31:00Z

---

2026-12-01 (TASK-145.12.2 program-scope assessment, proposed): AC #3 asks for 90-day usage evidence; the log group keeps 30 days (decisions/observability.md Log destinations, terraform/ecs.tf), so the check can cover 30 days at most. Use the query shape and control query of TASK-145.12.2's plan section 4, and count the plugin's own events (close has been a plugin command since TASK-145.8.5.3).

---

created: 2026-12-07T16:36:00Z

---

2026-12-07 (human, TASK-145.10.4 approval): the stale notice renders incident.postmortem's schedule button only while that plugin is enabled, read from the host value EnabledPlugins (TASK-145.10.4.1/.2). If this design replaces the nudge's buttons once a common/ extension point exists (TASK-147.7 amends plugins.md), the buttons may become contributions of their owning subdomains and the nudge stops reading EnabledPlugins.

---
<!-- COMMENTS:END -->
