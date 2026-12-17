---
id: TASK-230
title: >-
  Cloud operations across AWS, Azure and GitHub: inventory, findings to owners,
  guardrail evidence, cost per owner
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
labels:
  - cloud
dependencies: []
priority: medium
ordinal: 639000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). COORDINATOR: contains no implementation. Every resource (AWS account, Azure subscription, GitHub repository) is tied to an owner in the catalogue (TASK-165.1), so findings, evidence and cost go to that owner. The bot reads and reports; account and subscription creation stays with the landing-zone owners. Azure is inventory and findings only, no write operation, until an Azure owner asks (human, 2026-12-16). Ordered after platform access (human, 2026-12-16).
<!-- SECTION:DESCRIPTION:END -->
