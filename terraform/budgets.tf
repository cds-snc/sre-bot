#
# Budgets: the spend bounds (decisions/deployment.md, Tables and Rate-limit store).
# The table and index ceilings bound DynamoDB's request rate and the usage caps bound the rate-limit store;
# each budget alerts the warning topic when the month's actual or forecast cost of its service passes each
# threshold.
#
resource "aws_budgets_budget" "dynamodb" {
  name         = "sre-bot-dynamodb-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.dynamodb_monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "Service"
    values = ["Amazon DynamoDB"]
  }

  dynamic "notification" {
    for_each = toset(var.dynamodb_budget_actual_alert_percentages)
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "PERCENTAGE"
      notification_type         = "ACTUAL"
      subscriber_sns_topic_arns = [aws_sns_topic.cloudwatch_warning.arn]
    }
  }

  dynamic "notification" {
    for_each = toset(var.dynamodb_budget_forecast_alert_percentages)
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "PERCENTAGE"
      notification_type         = "FORECASTED"
      subscriber_sns_topic_arns = [aws_sns_topic.cloudwatch_warning.arn]
    }
  }

  tags = {
    CostCentre = var.billing_code
    Terraform  = true
  }

  # Budgets refuses a notification to a topic it cannot publish to.
  depends_on = [aws_sns_topic_policy.cloudwatch_warning, aws_kms_key.sns_cloudwatch]
}

# The ElastiCache spend bound: the rate-limit store (elasticache.tf), at the DynamoDB budget's percentages.
resource "aws_budgets_budget" "elasticache" {
  name         = "sre-bot-elasticache-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.elasticache_monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "Service"
    values = ["Amazon ElastiCache"]
  }

  dynamic "notification" {
    for_each = toset(var.dynamodb_budget_actual_alert_percentages)
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "PERCENTAGE"
      notification_type         = "ACTUAL"
      subscriber_sns_topic_arns = [aws_sns_topic.cloudwatch_warning.arn]
    }
  }

  dynamic "notification" {
    for_each = toset(var.dynamodb_budget_forecast_alert_percentages)
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "PERCENTAGE"
      notification_type         = "FORECASTED"
      subscriber_sns_topic_arns = [aws_sns_topic.cloudwatch_warning.arn]
    }
  }

  tags = {
    CostCentre = var.billing_code
    Terraform  = true
  }

  # Budgets refuses a notification to a topic it cannot publish to.
  depends_on = [aws_sns_topic_policy.cloudwatch_warning, aws_kms_key.sns_cloudwatch]
}
