data "aws_iam_policy_document" "sre-bot" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "sre-bot_secrets_manager" {
  statement {
    effect = "Allow"
    actions = [
      "sts:AssumeRole",
    ]
    resources = [
      "arn:aws:iam::274536870005:role/sre_bot_role",
      "arn:aws:iam::659087519042:role/sre_bot_role",
      "arn:aws:iam::886481071419:role/sre_bot_role"
    ]
  }

  statement {
    effect = "Allow"
    actions = [
      "ssm:GetParameters",
      "ssm:GetParameter",
    ]
    resources = [for name in sort(local.sre_bot_secret_names) : aws_ssm_parameter.sre_bot_secret[name].arn]
  }

  statement {
    effect = "Allow"

    actions = [
      "dynamodb:Query",
      "dynamodb:Scan",
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:UpdateItem",
      "dynamodb:DeleteItem"
    ]

    resources = local.dynamodb_table_arns

  }

  statement {
    effect = "Allow"

    actions = [
      "dynamodb:Query"
    ]

    resources = [
      "${aws_dynamodb_table.incidents_table.arn}/index/*",
      "${aws_dynamodb_table.sre_bot_incident_bindings.arn}/index/*",
      "${aws_dynamodb_table.sre_bot_audit_trail.arn}/index/*",
      "${aws_dynamodb_table.webhooks_table.arn}/index/*",
      "${aws_dynamodb_table.sre_bot_webhook_inbox.arn}/index/*"
    ]
  }

  # IAM authentication to the rate-limit store (elasticache.tf): the cache and its one user only.
  statement {
    effect = "Allow"

    actions = [
      "elasticache:Connect"
    ]

    resources = [
      aws_elasticache_serverless_cache.rate_limit.arn,
      aws_elasticache_user.rate_limit.arn
    ]
  }
}

resource "aws_iam_policy" "sre-bot_secrets_manager" {
  name     = "sre-botSecretsManagerKeyRetrieval"
  provider = aws.core_services
  path     = "/"
  policy   = data.aws_iam_policy_document.sre-bot_secrets_manager.json
}

resource "aws_iam_role" "sre-bot" {
  name               = "sre-bot-ecs-role"
  provider           = aws.core_services
  assume_role_policy = data.aws_iam_policy_document.sre-bot.json

  tags = {
    "CostCentre" = var.billing_code
  }
}

resource "aws_iam_role_policy_attachment" "ecs_task_execution" {
  role       = aws_iam_role.sre-bot.name
  provider   = aws.core_services
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy_attachment" "secrets_manager" {
  role       = aws_iam_role.sre-bot.name
  provider   = aws.core_services
  policy_arn = aws_iam_policy.sre-bot_secrets_manager.arn
}

resource "aws_iam_role_policy_attachment" "lambda_read_only" {
  role       = aws_iam_role.sre-bot.name
  provider   = aws.core_services
  policy_arn = "arn:aws:iam::aws:policy/AWSLambda_ReadOnlyAccess"
}

# SRE Bot's S3 bucket policy

data "aws_iam_policy_document" "sre_bot_bucket" {
  statement {
    actions = [
      "s3:ListBucket",
      "s3:GetObject",
      "s3:PutObject",
    ]
    resources = [
      "arn:aws:s3:::sre-bot-bucket",
      "arn:aws:s3:::sre-bot-bucket/*",
    ]
  }
}

resource "aws_iam_policy" "sre_bot_bucket" {
  name        = "sre_bot_bucket"
  provider    = aws.core_services
  description = "Allows access to the sre-bot-bucket"
  policy      = data.aws_iam_policy_document.sre_bot_bucket.json
}

resource "aws_iam_role_policy_attachment" "sre_bot_bucket" {
  role       = aws_iam_role.sre-bot.name
  provider   = aws.core_services
  policy_arn = aws_iam_policy.sre_bot_bucket.arn
}

# Create an IAM role and policy to allow the SRE Bot to access the SQS queue
resource "aws_iam_role" "sre_bot_sqs_access_role" {
  name     = "sre_bot_sqs_access_role"
  provider = aws.core_services
  assume_role_policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      {
        Effect = "Allow",
        Principal = {
          Service = "ecs-tasks.amazonaws.com",
        },
        Action = "sts:AssumeRole",
      },
    ],
  })
}

# Create an IAM policy to allow the SRE Bot to access the SQS queue via the role
resource "aws_iam_role_policy" "sre_bot_sqs_access_policy" {
  name     = "sre_bot_sqs_access_policy"
  provider = aws.core_services
  role     = aws_iam_role.sre_bot_sqs_access_role.id

  policy = jsonencode({
    Version = "2012-10-17",
    Statement = [
      {
        Effect = "Allow",
        Action = [
          "sqs:SendMessage",
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
        ],
        Resource = aws_sqs_queue.sre_bot_fifo_queue.arn,
      },
    ],
  })
}
