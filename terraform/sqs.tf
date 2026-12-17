# Work queue: durable at-least-once work handoff behind the QueueService contract
# (decisions/reliability.md, Queuing and Outbox). A Standard queue, since delivery is
# at-least-once and possibly out of order and consumers deduplicate on the message's own
# id; the outbox relay and the in-process consumers are its only callers. Messages are
# small control-plane signals, encrypted with SQS-managed keys.
resource "aws_sqs_queue" "sre_bot_work" {
  name                       = "sre-bot-work"
  provider                   = aws.core_services
  sqs_managed_sse_enabled    = true
  message_retention_seconds  = var.work_queue_retention_seconds
  visibility_timeout_seconds = var.work_queue_visibility_timeout_seconds

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.sre_bot_work_dlq.arn
    maxReceiveCount     = var.work_queue_max_receive_count
  })
}

# Dead-letter queue: messages received work_queue_max_receive_count times without being
# deleted. A Standard DLQ counts retention from the original enqueue time, so it keeps
# messages longer than the work queue. Moving them back is an authenticated operator
# action through the app (StartMessageMoveTask); the DLQ alarm is in alarms.tf.
resource "aws_sqs_queue" "sre_bot_work_dlq" {
  name                      = "sre-bot-work-dlq"
  provider                  = aws.core_services
  sqs_managed_sse_enabled   = true
  message_retention_seconds = var.work_queue_dlq_retention_seconds

  lifecycle {
    precondition {
      condition     = var.work_queue_dlq_retention_seconds > var.work_queue_retention_seconds
      error_message = "work_queue_dlq_retention_seconds must exceed work_queue_retention_seconds: a Standard DLQ counts from the original enqueue time."
    }
  }
}

# Only the work queue may use this DLQ. A separate resource, because the work queue's
# redrive policy already refers to the DLQ and the two queues cannot refer to each other.
resource "aws_sqs_queue_redrive_allow_policy" "sre_bot_work_dlq" {
  provider  = aws.core_services
  queue_url = aws_sqs_queue.sre_bot_work_dlq.id

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.sre_bot_work.arn]
  })
}
