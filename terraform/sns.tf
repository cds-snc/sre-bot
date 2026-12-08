#
# SNS: topic & subscription
#
resource "aws_sns_topic" "cloudwatch_warning" {
  name              = "sre-bot-cloudwatch-alarms-warning"
  provider          = aws.core_services
  kms_master_key_id = aws_kms_key.sns_cloudwatch.id


  tags = {
    CostCentre = var.billing_code
    Terraform  = true
  }
}

# The topic's whole policy: the default owner statement SNS creates with a topic (CloudWatch
# alarms publish through it), and AWS Budgets publishing for this account's budgets only
# (decisions/deployment.md: a service principal is scoped by its source account and ARN).
resource "aws_sns_topic_policy" "cloudwatch_warning" {
  arn      = aws_sns_topic.cloudwatch_warning.arn
  provider = aws.core_services
  policy   = data.aws_iam_policy_document.cloudwatch_warning_topic.json
}

data "aws_iam_policy_document" "cloudwatch_warning_topic" {
  policy_id = "__default_policy_ID"

  statement {
    sid    = "__default_statement_ID"
    effect = "Allow"
    actions = [
      "SNS:GetTopicAttributes",
      "SNS:SetTopicAttributes",
      "SNS:AddPermission",
      "SNS:RemovePermission",
      "SNS:DeleteTopic",
      "SNS:Subscribe",
      "SNS:ListSubscriptionsByTopic",
      "SNS:Publish",
    ]
    resources = [aws_sns_topic.cloudwatch_warning.arn]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceOwner"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }

  statement {
    sid       = "BudgetsPublish"
    effect    = "Allow"
    actions   = ["SNS:Publish"]
    resources = [aws_sns_topic.cloudwatch_warning.arn]

    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:budgets::${data.aws_caller_identity.current.account_id}:*"]
    }
  }
}

resource "aws_sns_topic_subscription" "alert_warning" {
  topic_arn = aws_sns_topic.cloudwatch_warning.arn
  provider  = aws.core_services
  protocol  = "https"
  endpoint  = var.slack_webhook_url
}


#
# KMS: SNS topic encryption keys
# A CMK is required so we can apply a policy that allows CloudWatch to use it
#
resource "aws_kms_key" "sns_cloudwatch" {
  description = "KMS key for CloudWatch SNS topic"
  provider    = aws.core_services
  policy      = data.aws_iam_policy_document.sns_cloudwatch.json
}


data "aws_iam_policy_document" "sns_cloudwatch" {
  statement {
    effect    = "Allow"
    resources = ["*"]
    actions   = ["kms:*"]

    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::283582579564:root"]
    }
  }

  statement {
    effect    = "Allow"
    resources = ["*"]
    actions = [
      "kms:Decrypt",
      "kms:GenerateDataKey*",
    ]

    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
  }
  # AWS Budgets encrypts what it publishes to the topic with this key.
  statement {
    effect    = "Allow"
    resources = ["*"]
    actions = [
      "kms:Decrypt",
      "kms:GenerateDataKey*",
    ]

    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:budgets::${data.aws_caller_identity.current.account_id}:*"]
    }
  }
}
