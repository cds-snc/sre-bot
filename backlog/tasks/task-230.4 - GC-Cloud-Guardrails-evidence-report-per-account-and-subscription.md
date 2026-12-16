---
id: TASK-230.4
title: GC Cloud Guardrails evidence report per account and subscription
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - cloud
  - security
dependencies: []
parent_task_id: TASK-230
priority: medium
ordinal: 643000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). A scheduled check of each AWS account and Azure subscription against the Government of Canada Cloud Guardrails that can be checked by API, keeping dated evidence and reporting failures to the owner and SRE, so guardrail reporting is a report the bot produces.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each account is checked on a schedule against the API-checkable guardrails and the dated evidence is kept
- [ ] #2 A failed guardrail is reported to the account owner and SRE
<!-- AC:END -->
