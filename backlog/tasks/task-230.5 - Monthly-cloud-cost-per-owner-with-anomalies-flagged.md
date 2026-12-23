---
id: TASK-230.5
title: Monthly cloud cost per owner with anomalies flagged
status: To Do
assignee: []
created_date: '2026-12-16T21:45:00Z'
updated_date: '2026-12-23T15:50:00Z'
labels:
  - cloud
dependencies:
  - TASK-165.1.5
  - TASK-93
parent_task_id: TASK-230
priority: low
ordinal: 644000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Roadmap ruling (human, 2026-12-16): the bot is the operations platform that lets a very small SRE team run incident response, cloud estates (AWS, Azure, GitHub) and SaaS access for an organisation at enterprise scale, through automation and delegation rather than headcount (decisions/product-scope.md). Spend per account grouped by owner from the catalogue, monthly, with a spend anomaly flagged to the owner; amounts in CAD at invoice rates (TASK-93).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Each owner gets its monthly spend across its accounts
- [ ] #2 A spend anomaly is flagged to the owner
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23 (human, scope ruling): owners come with TASK-165.1.5; the bot's own catalogue holds on-call products only.
<!-- SECTION:NOTES:END -->
