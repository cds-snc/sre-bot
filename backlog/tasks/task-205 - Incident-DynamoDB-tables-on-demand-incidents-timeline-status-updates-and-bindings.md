---
id: TASK-205
title: >-
  Incident DynamoDB tables on-demand: incidents, timeline, status updates and
  bindings
status: To Do
assignee: []
created_date: '2026-12-01T21:14:00Z'
labels:
  - incident
  - terraform
dependencies: []
references:
  - decisions/deployment.md
priority: high
type: chore
ordinal: 567000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
decisions/deployment.md Tables: a provisioned table moves to on-demand in the next task that changes it. The four incident tables are at 1-2 units and throttled the legacy upgrade apply (2026-11-26). Terraform only: billing_mode PAY_PER_REQUEST with on_demand_throughput from the dynamodb_max_read_request_units and dynamodb_max_write_request_units variables, on the tables and their indexes, removing the fixed capacities. Doc-11 row 18.L12 waits on this.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The four tables and their indexes are PAY_PER_REQUEST with the two ceiling variables; no fixed read or write capacity remains on them
- [ ] #2 decisions/deployment.md Tolerated no longer lists these tables, with a dated Changes line
- [ ] #3 make deploy-checks pre and post (or bin/deploy-checks.zsh) run and recorded; terraform plan shows in-place updates only, no replacement
<!-- AC:END -->
