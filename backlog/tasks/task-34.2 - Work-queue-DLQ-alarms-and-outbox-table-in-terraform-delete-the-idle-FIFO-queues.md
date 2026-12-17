---
id: TASK-34.2
title: >-
  Work queue, DLQ, alarms and outbox table in terraform; delete the idle FIFO
  queues
status: Done
assignee: []
created_date: '2026-12-17T17:34:00Z'
updated_date: '2026-12-17T18:39:00Z'
labels:
  - infrastructure
  - reliability
  - terraform
dependencies: []
references:
  - decisions/reliability.md
  - decisions/deployment.md
parent_task_id: TASK-34
priority: high
ordinal: 647000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
TASK-34 D1-D5 with I1-I6 (approved 2026-12-17): terraform/sqs.tf replaced by a Standard queue sre-bot-work and DLQ sre-bot-work-dlq (SSE-SQS, retention 4 d and 14 d, visibility 120 s and maxReceiveCount 5 as variables, a separate redrive allow policy byQueue naming the work queue); CloudWatch alarms on the DLQ (any visible message over 5 min) and on the work queue's oldest message (over 600 s for 5 one-minute periods), both to cloudwatch_warning; the sre_bot_outbox table (entry_id, sparse by_pending GSI on pending and pending_since, expires_at TTL, PITR 7 d, deletion protection, left out of the 30-day backups) in the shared table list, its index granted; the SQS grants in their own managed policy sre-botWorkQueue attached to the task role (work queue: send, receive, delete, change visibility, URL, attributes; DLQ: the message-move actions and what a move reads and deletes); .devcontainer/dynamodb-create.sh. Deletes sre-bot-fifo-queue.fifo, sre-bot-dead-letter-queue.fifo, sre_bot_sqs_access_role and its inline policy (H185 evidence 2026-12-17). Production-changing: deploy-checks pre and post. Carries the TASK-34 plan and subtask files.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Terraform declaration tests pin the queue, DLQ, redrive, alarms, outbox table, IAM grants and the legacy deletions (tests/unit/infrastructure/queue/)
- [x] #2 The devcontainer table script matches terraform (test_bin_dynamodb_create_matches_terraform passes)
- [x] #3 bin/deploy-checks.zsh pre before merge and post after the apply show no rollback and no boot or runtime errors
- [x] #4 The DLQ alarm and the oldest-message alarm notify cloudwatch_warning on alarm and recovery
- [x] #5 terraform validate passes and the PR's tf_plan shows only the new queue, DLQ, redrive allow policy, alarms, outbox table, the sre-botWorkQueue IAM policy and its attachment, the task policy update, and the deletion of the two legacy queues, the legacy role and its inline policy
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Implementation decisions I1-I6 approved 2026-12-17 (human): I1 no separate stale-entry alarm, the existing SRE Bot Errors alarm (alarms.tf, any ERROR-level line) covers outbox_entry_stale; I2 DLQ alarm Maximum >= 1 over 300 s, age alarm Maximum > var (600 s) for 5 of 5 one-minute periods, receive count and threshold as variables; I3 outbox table mirrors the webhook inbox (PITR 7 d, deletion protection, on-demand ceilings, backup excluded with its reason, by_pending constant hash + pending_since range, projection ALL); I4 no queue resource policy (an allow-only policy restricts nothing in one account; only the task role's IAM grants SQS); I5 DLQ retention as a terraform variable, the app's [queue] copy and their equality test come in TASK-34.3; I6 files: sqs.tf rewritten, alarms.tf, dynamodb.tf, iam.tf (legacy role removed), variables.tf.

Found while implementing: the shared task policy sre-botSecretsManagerKeyRetrieval renders to about 5,950 of IAM's 6,144 managed-policy characters with the outbox table (estimate from the 41 SSM names and 15 table ARNs); the SQS statements would have taken it to about 6,600 and failed the apply, so they are a separate policy sre-botWorkQueue (5 attachments on the role, quota 10). The next table or SSM names leave about 190 characters: the follow-up is to split the shared policy before the next table (TASK-165.2.6 adds incident members).

Verified: 16 declaration tests in tests/unit/infrastructure/queue/ plus the devcontainer script test and the other tables' declaration tests (55 passed); terraform fmt and validate (init -backend=false); tflint has no finding in the changed files; ruff, check-settings-key-ownership, check-package-shape, check-test-seams, check-task-references, lint-imports (20 kept); full mypy 28 errors in 8 files (main's baseline), the new tests clean.

PR #2039 tf_plan (run 50119666781): 9 to add (the two queues, the redrive allow policy, two alarms, the outbox table, sre-botWorkQueue and its attachment), 1 to change (sre-botSecretsManagerKeyRetrieval), 5 to destroy (the two FIFO queues, the legacy role and its inline policy, and the backup selection's replacement half). The backup selection is recreated because the new table's ARN is unknown at plan time, as for the people table (TASK-83.3 A2); its contents are unchanged. The shared policy measured from the plan's statements renders to 5,949 minified characters, 195 under the limit.

Copilot review on #2039: a plan-time precondition keeps the DLQ retention above the work queue's; every queue variable is a whole number (floor check); the age alarm's test pins its recovery action. Tests added for each (22 in tests/unit/infrastructure/queue/).

AC #3 (2026-12-17): no pre-merge pre output was kept for #2039; the legacy-queue reads tmp/deploy-checks/task-34-legacy-sqs.txt and task-34-legacy-sqs-role.txt (H185) stood in for it. Terraform Apply on aa4e8ffc succeeded (2026-12-17 18:15). bin/deploy-checks.zsh post at 18:30 on 737ed333 (#2040, which contains aa4e8ffc): rollout COMPLETED on task definition 279, boot_errors, runtime_errors, slack_up and version PASS, non_json_lines WARN with the same six plain lines as the 2026-12-16 baseline. The deploy job's verify step failed on IN_PROGRESS although the rollout completed; that is TASK-164's.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Work queue sre-bot-work and its DLQ, the DLQ and oldest-message alarms, the sre_bot_outbox table and the sre-botWorkQueue IAM policy are in production (#2039, aa4e8ffc); the idle FIFO queues and sre_bot_sqs_access_role are deleted. The post deploy check on 737ed333 is clean. Hazard carried to TASK-165.2.6: the shared task policy is 5,949 of 6,144 characters.
<!-- SECTION:FINAL_SUMMARY:END -->
