---
id: TASK-166.2
title: Time-limited access grants removed automatically when their window ends
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - access
  - security
dependencies:
  - TASK-166.1
parent_task_id: TASK-166
priority: high
ordinal: 633000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Today only the request expires (72 hours); granted access never does. A grant now carries an end time within its policy's maximum duration and is removed from the platform when it ends; an extension is a new request. Baseline: GC Cloud Guardrails, Manage Access (just-in-time activation of privileged roles).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A granted entitlement is removed from the platform at its end time without anyone acting
- [ ] #2 A grant cannot outlast its policy's maximum duration; an extension is a new request
<!-- AC:END -->
