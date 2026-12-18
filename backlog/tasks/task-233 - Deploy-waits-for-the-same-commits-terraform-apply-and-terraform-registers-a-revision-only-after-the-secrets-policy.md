---
id: TASK-233
title: >-
  Deploy waits for the same commit's terraform apply, and terraform registers a
  revision only after the secrets policy
status: Done
assignee: []
created_date: '2026-12-18T19:01:00Z'
updated_date: '2026-12-18T19:01:00Z'
labels:
  - deploy
  - terraform
dependencies: []
ordinal: 654000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Run 50361039490 (#2053) rolled back: the push changed terraform and the app, so Terraform Apply and the deploy ran in parallel. Terraform registered a task definition naming the new PEOPLE__EMAIL_KEY_SECRET parameter at 18:30:29 but updated sre-botSecretsManagerKeyRetrieval only at 18:39:25, held behind a DynamoDB index build; the deploy rendered from that revision at 18:31 and every task failed to pull the secret.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 aws_ecs_task_definition.sre-bot depends on the secrets policy and its attachment
- [x] #2 On push, the deploy job waits for the Apply Terraform step of the same commit's Terraform Apply run before its AWS session, and stops if that step did not succeed or the wait budget runs out
- [x] #3 A push without a Terraform Apply run and manual runs do not wait
- [x] #4 decisions/deployment.md records the ordering
- [x] #5 The wait script is tested with a stubbed gh
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
No plan by the user's choice (small incident fix). Recovery of production is a re-run of run 50361039490's deploy job, outside this PR.
<!-- SECTION:NOTES:END -->
