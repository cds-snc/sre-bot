resource "aws_cloudwatch_log_metric_filter" "sre_bot_error" {
  provider       = aws.core_services
  name           = local.error_logged
  pattern        = local.error_logged_pattern
  log_group_name = local.api_cloudwatch_log_group

  metric_transformation {
    name      = local.error_logged
    namespace = local.error_namespace
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "sre_bot_error" {
  provider            = aws.core_services
  alarm_name          = "SRE Bot Errors"
  alarm_description   = "Errors logged by the SRE Bot"
  comparison_operator = "GreaterThanOrEqualToThreshold"

  metric_name        = aws_cloudwatch_log_metric_filter.sre_bot_error.metric_transformation[0].name
  namespace          = aws_cloudwatch_log_metric_filter.sre_bot_error.metric_transformation[0].namespace
  period             = "60"
  evaluation_periods = "1"
  statistic          = "Sum"
  threshold          = var.error_threshold
  treat_missing_data = "notBreaching"

  alarm_actions = [aws_sns_topic.cloudwatch_warning.arn]
  ok_actions    = [aws_sns_topic.cloudwatch_warning.arn]
}

resource "aws_cloudwatch_log_metric_filter" "sre_bot_warning" {
  provider       = aws.core_services
  name           = local.warning_logged
  pattern        = local.warning_logged_pattern
  log_group_name = local.api_cloudwatch_log_group

  metric_transformation {
    name      = local.warning_logged
    namespace = local.error_namespace
    value     = "1"
  }
}

resource "aws_cloudwatch_metric_alarm" "sre_bot_warning" {
  provider            = aws.core_services
  alarm_name          = "SRE Bot Warnings"
  alarm_description   = "Warnings logged by the SRE Bot"
  comparison_operator = "GreaterThanOrEqualToThreshold"

  metric_name        = aws_cloudwatch_log_metric_filter.sre_bot_warning.metric_transformation[0].name
  namespace          = aws_cloudwatch_log_metric_filter.sre_bot_warning.metric_transformation[0].namespace
  period             = "60"
  evaluation_periods = "1"
  statistic          = "Sum"
  threshold          = var.warning_threshold
  treat_missing_data = "notBreaching"

  alarm_actions = [aws_sns_topic.cloudwatch_warning.arn]
  ok_actions    = [aws_sns_topic.cloudwatch_warning.arn]
}

resource "aws_cloudwatch_metric_alarm" "sre_bot_high_cpu" {
  provider            = aws.core_services
  alarm_name          = "SRE Bot ECS High CPU Utilization"
  alarm_description   = "ECS High CPU Utilization has been detected"
  comparison_operator = "GreaterThanOrEqualToThreshold"

  metric_name               = "CPUUtilization"
  namespace                 = "AWS/ECS"
  period                    = "60" # for 1 minute period
  evaluation_periods        = "5"
  statistic                 = "Maximum"
  threshold                 = "80" # trigger if cpu usage is above 80%
  insufficient_data_actions = []
  treat_missing_data        = "notBreaching"
  dimensions = {
    ClusterName = "sre-bot-cluster"
    ServiceName = "sre-bot-service"
  }

  alarm_actions = [aws_sns_topic.cloudwatch_warning.arn]
  ok_actions    = [aws_sns_topic.cloudwatch_warning.arn]
}

resource "aws_cloudwatch_metric_alarm" "sre_bot_high_memory" {
  provider            = aws.core_services
  alarm_name          = "SRE Bot ECS High Memory Utilization"
  alarm_description   = "ECS High Memory Utilization has been detected"
  comparison_operator = "GreaterThanOrEqualToThreshold"

  metric_name               = "MemoryUtilization"
  namespace                 = "AWS/ECS"
  period                    = "60"
  evaluation_periods        = "5"
  statistic                 = "Maximum"
  threshold                 = "80" # trigger if memory usage is > 80% for 60 seconds period. 
  insufficient_data_actions = []
  treat_missing_data        = "notBreaching"
  dimensions = {
    ClusterName = "sre-bot-cluster"
    ServiceName = "sre-bot-service"
  }

  alarm_actions = [aws_sns_topic.cloudwatch_warning.arn]
  ok_actions    = [aws_sns_topic.cloudwatch_warning.arn]
}

# Passive probing trend view, no alarm: background scanning is continuous and
# blocked requests need no action. Open it in CloudWatch > Contributor Insights.
resource "aws_cloudwatch_contributor_insight_rule" "sre_bot_waf_blocked_by_client_ip" {
  provider   = aws.core_services
  rule_name  = "sre-bot-waf-blocked-by-client-ip"
  rule_state = "ENABLED"
  rule_definition = jsonencode({
    Schema        = { Name = "CloudWatchLogRule", Version = 1 }
    LogGroupNames = [aws_cloudwatch_log_group.sre_bot_waf_log_group.name]
    LogFormat     = "JSON"
    Contribution = {
      Keys    = ["$.httpRequest.clientIp"]
      Filters = [{ Match = "$.action", In = ["BLOCK"] }]
    }
    AggregateOn = "Count"
  })
}

# Work queue (sqs.tf). Any message in the DLQ is work that failed every receive and waits for an
# operator to look at it and move it back; an old message on the work queue means its consumers
# are stopped or failing. Both notify the warning topic.
resource "aws_cloudwatch_metric_alarm" "sre_bot_work_dlq_messages" {
  provider            = aws.core_services
  alarm_name          = "SRE Bot Work Queue DLQ Messages"
  alarm_description   = "Messages in the SRE Bot work queue's dead-letter queue"
  comparison_operator = "GreaterThanOrEqualToThreshold"

  namespace          = "AWS/SQS"
  metric_name        = "ApproximateNumberOfMessagesVisible"
  period             = "300"
  evaluation_periods = "1"
  statistic          = "Maximum"
  threshold          = "1"
  treat_missing_data = "notBreaching"

  dimensions = {
    QueueName = aws_sqs_queue.sre_bot_work_dlq.name
  }

  alarm_actions = [aws_sns_topic.cloudwatch_warning.arn]
  ok_actions    = [aws_sns_topic.cloudwatch_warning.arn]
}

resource "aws_cloudwatch_metric_alarm" "sre_bot_work_oldest_message" {
  provider            = aws.core_services
  alarm_name          = "SRE Bot Work Queue Oldest Message"
  alarm_description   = "The SRE Bot work queue's oldest message is older than expected"
  comparison_operator = "GreaterThanThreshold"

  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  period              = "60"
  evaluation_periods  = "5"
  datapoints_to_alarm = "5"
  statistic           = "Maximum"
  threshold           = var.work_queue_oldest_message_alarm_seconds
  treat_missing_data  = "notBreaching"

  dimensions = {
    QueueName = aws_sqs_queue.sre_bot_work.name
  }

  alarm_actions = [aws_sns_topic.cloudwatch_warning.arn]
  ok_actions    = [aws_sns_topic.cloudwatch_warning.arn]
}
