locals {
  geodb_name  = "geodb_refresh_role"
  checks_name = "sre-bot-checks"
}

module "gh_oidc_roles" {
  source   = "github.com/cds-snc/terraform-modules//gh_oidc_role?ref=v11.4.7"
  org_name = "cds-snc"
  roles = [
    {
      name      = local.geodb_name
      repo_name = "sre-bot"
      claim     = "ref:refs/heads/main"
    },
    {
      name      = local.checks_name
      repo_name = "sre-bot"
      claim     = "ref:refs/heads/main"
    }
  ]

  billing_tag_value = var.billing_code

}

data "aws_iam_policy_document" "publish_techdocs" {
  statement {
    effect = "Allow"

    actions = [
      "s3:ListBucket",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:DeleteObjectVersion",
      "s3:GetObject",
    ]

    resources = [
      "${module.sre_bot_bucket.s3_bucket_arn}/*",
      "${module.sre_bot_bucket.s3_bucket_arn}"
    ]
  }
}

resource "aws_iam_policy" "geodb_refresh_policy" {
  name        = "geodb_refresh_policy"
  provider    = aws.core_services
  description = "Policy to allow the Geodb Refresh role to publish to the target bucket"
  policy      = data.aws_iam_policy_document.publish_techdocs.json
}

resource "aws_iam_role_policy_attachment" "geodb_refresh_attachment" {
  provider   = aws.core_services
  role       = local.geodb_name
  policy_arn = aws_iam_policy.geodb_refresh_policy.arn
}

# The post-deploy checks and the environment-name audit (decisions/toolchain.md, CI credentials):
# metadata and log queries only. DescribeTaskDefinition, GetQueryResults and DescribeParameters
# take no resource-level scope. DescribeParameters returns names and metadata, never a value.
data "aws_iam_policy_document" "checks" {
  statement {
    sid       = "DescribeService"
    effect    = "Allow"
    actions   = ["ecs:DescribeServices"]
    resources = [aws_ecs_service.main.id]
  }

  statement {
    sid       = "DescribeImages"
    effect    = "Allow"
    actions   = ["ecr:DescribeImages"]
    resources = [aws_ecr_repository.sre-bot.arn]
  }

  statement {
    sid       = "QueryAppLogs"
    effect    = "Allow"
    actions   = ["logs:StartQuery"]
    resources = ["${aws_cloudwatch_log_group.sre-bot_group.arn}:*"]
  }

  statement {
    sid    = "UnscopedReads"
    effect = "Allow"
    actions = [
      "ecs:DescribeTaskDefinition",
      "logs:GetQueryResults",
      "ssm:DescribeParameters",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "checks" {
  name        = "sre_bot_checks_policy"
  provider    = aws.core_services
  description = "Read-only access for the post-deploy checks and the environment-name audit"
  policy      = data.aws_iam_policy_document.checks.json
}

resource "aws_iam_role_policy_attachment" "checks" {
  provider   = aws.core_services
  role       = local.checks_name
  policy_arn = aws_iam_policy.checks.arn
  depends_on = [module.gh_oidc_roles]
}
