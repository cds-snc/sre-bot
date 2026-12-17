---
id: TASK-166.1
title: >-
  Access eligibility policies: who may request which entitlement, on which
  platform, for how long, approved by whom
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - access
dependencies: []
parent_task_id: TASK-166
priority: medium
ordinal: 632000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Eligibility policies are organisation content: per entitlement, the people or groups who may request it, the maximum duration, and the approvers, who are the owners in the catalogue (TASK-165.1) or named people until it exists. Baseline: GC Cloud Guardrails, Manage Access (approval-based activation of privileged roles).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A request outside every eligibility policy is refused with the reason
- [ ] #2 Approvers for an entitlement come from its policy
<!-- AC:END -->
