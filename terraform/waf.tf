resource "aws_wafv2_web_acl" "sre-bot" {
  name        = "sre-bot"
  provider    = aws.core_services
  scope       = "REGIONAL"
  description = "WAF Web ACL for SRE Bot"
  default_action {
    allow {}
  }
  rule {
    name     = "AWS-AWSManagedRulesCommonRuleSet"
    priority = 1

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesCommonRuleSet"
        # The 8 KB body rule only labels here; BodySizeOutsideApi blocks its matches outside /api/v1/, where
        # the app's 512 KiB cap is the body limit (decisions/security.md, Edge limits).
        rule_action_override {
          name = "SizeRestrictions_BODY"
          action_to_use {
            count {}
          }
        }
        scope_down_statement {
          not_statement {
            statement {
              byte_match_statement {
                search_string = "/hook/"
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "NONE"
                }
                positional_constraint = "STARTS_WITH"
              }
            }
          }
        }
      }
    }

    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "AWS-AWSManagedRulesCommonRuleSet"
    }
  }
  rule {
    name     = "AWS-AWSManagedRulesKnownBadInputsRuleSet"
    priority = 2

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
      }
    }

    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "AWS-AWSManagedRulesKnownBadInputsRuleSet"
    }
  }
  rule {
    name     = "AWSManagedRulesLinuxRuleSet"
    priority = 3

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesLinuxRuleSet"
      }
    }

    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "AWSManagedRulesLinuxRuleSet"
    }
  }
  rule {
    name     = "AWS-AWSManagedRulesAmazonIpReputationList"
    priority = 4

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesAmazonIpReputationList"

        scope_down_statement {
          not_statement {
            statement {
              byte_match_statement {
                search_string = "/hook/"
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "NONE"
                }
                positional_constraint = "STARTS_WITH"
              }
            }
          }
        }
      }
    }

    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "AWS-AWSManagedRulesAmazonIpReputationList"
    }
  }
  rule {
    name     = "Blocked_ips"
    priority = 5

    action {
      block {}
    }

    statement {
      ip_set_reference_statement {
        arn = aws_wafv2_ip_set.blocked_ips.arn
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "Blocked_ips"
    }
  }
  rule {
    name     = "AuthorizedEndpoints"
    priority = 6

    action {
      block {}
    }

    statement {
      not_statement {
        statement {
          or_statement {
            dynamic "statement" {
              for_each = local.authorized_endpoints
              content {
                byte_match_statement {
                  search_string = statement.value.path
                  field_to_match {
                    uri_path {}
                  }
                  text_transformation {
                    priority = 0
                    type     = "NONE"
                  }
                  positional_constraint = statement.value.positional_constraint
                }
              }
            }
          }
        }
      }
    }

    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "AuthorizedEndpoints"
    }
  }
  # Blanket per-address limit, first so that requests later rules block count too. The authenticated API
  # has its own higher limit in ApiRateLimit (decisions/security.md, Edge limits).
  rule {
    name     = "rate-limit-rule"
    priority = 0

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = var.waf_rate_limit_per_address
        aggregate_key_type = "IP"
        scope_down_statement {
          or_statement {
            statement {
              not_statement {
                statement {
                  byte_match_statement {
                    search_string = local.api_path_prefix
                    field_to_match {
                      uri_path {}
                    }
                    text_transformation {
                      priority = 0
                      type     = "NONE"
                    }
                    positional_constraint = "STARTS_WITH"
                  }
                }
              }
            }
            statement {
              byte_match_statement {
                search_string = local.api_webhook_path_prefix
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "NONE"
                }
                positional_constraint = "STARTS_WITH"
              }
            }
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rateLimitRule"
      sampled_requests_enabled   = true
    }
  }
  # The landing page takes no parameters; long query strings on it are
  # parameter-discovery probes that stay under the Common Rule Set size limit.
  rule {
    name     = "LandingPageQueryLimit"
    priority = 8

    action {
      block {}
    }

    statement {
      and_statement {
        statement {
          byte_match_statement {
            search_string = "/"
            field_to_match {
              uri_path {}
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
            positional_constraint = "EXACTLY"
          }
        }
        statement {
          size_constraint_statement {
            comparison_operator = "GT"
            size                = var.landing_page_max_query_string_bytes
            field_to_match {
              query_string {}
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
          }
        }
      }
    }

    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "LandingPageQueryLimit"
    }
  }

  # Runs after the Common Rule Set, whose label it reads. Labels are case-sensitive, and AWS spells this one
  # SizeRestrictions_Body although the rule is SizeRestrictions_BODY:
  # https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-baseline.html
  rule {
    name     = "BodySizeOutsideApi"
    priority = 10
    action {
      block {}
    }
    statement {
      and_statement {
        statement {
          label_match_statement {
            scope = "LABEL"
            key   = "awswaf:managed:aws:core-rule-set:SizeRestrictions_Body"
          }
        }
        statement {
          not_statement {
            statement {
              byte_match_statement {
                search_string = local.api_path_prefix
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "NONE"
                }
                positional_constraint = "STARTS_WITH"
              }
            }
          }
        }
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "BodySizeOutsideApi"
    }
  }
  # Above one principal's app limit over the same window, so a single API caller meets the app's 429 first.
  rule {
    name     = "ApiRateLimit"
    priority = 11
    action {
      block {}
    }
    statement {
      rate_based_statement {
        limit              = var.waf_api_rate_limit_per_address
        aggregate_key_type = "IP"
        scope_down_statement {
          and_statement {
            statement {
              byte_match_statement {
                search_string = local.api_path_prefix
                field_to_match {
                  uri_path {}
                }
                text_transformation {
                  priority = 0
                  type     = "NONE"
                }
                positional_constraint = "STARTS_WITH"
              }
            }
            statement {
              not_statement {
                statement {
                  byte_match_statement {
                    search_string = local.api_webhook_path_prefix
                    field_to_match {
                      uri_path {}
                    }
                    text_transformation {
                      priority = 0
                      type     = "NONE"
                    }
                    positional_constraint = "STARTS_WITH"
                  }
                }
              }
            }
          }
        }
      }
    }
    visibility_config {
      sampled_requests_enabled   = true
      cloudwatch_metrics_enabled = true
      metric_name                = "ApiRateLimit"
    }
  }
  # Labels webhook requests so the logging filter below leaves them out: their path holds the URL token
  # (decisions/security.md, Edge). It must stay the last rule: a request another rule blocks never reaches it,
  # so the label marks allowed requests only. Counts only. Sampling is off so this rule keeps no URI itself.
  rule {
    name     = "WebhookPathLabel"
    priority = 100

    action {
      count {}
    }

    rule_label {
      name = local.waf_webhook_path_label
    }

    statement {
      or_statement {
        dynamic "statement" {
          for_each = local.webhook_path_prefixes
          content {
            byte_match_statement {
              search_string = statement.value
              field_to_match {
                uri_path {}
              }
              text_transformation {
                priority = 0
                type     = "NORMALIZE_PATH"
              }
              positional_constraint = "STARTS_WITH"
            }
          }
        }
      }
    }

    visibility_config {
      sampled_requests_enabled   = false
      cloudwatch_metrics_enabled = true
      metric_name                = "WebhookPathLabel"
    }
  }
  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "sre-bot"
    sampled_requests_enabled   = true
  }
  tags = {
    Name = "sre-bot"
  }
}


resource "aws_wafv2_ip_set" "blocked_ips" {
  name        = "sre-bot-blocked-ips"
  provider    = aws.core_services
  description = "List of IP addresses for the SRE bot that are blocked due to attacks"
  scope       = "REGIONAL"

  ip_address_version = "IPV4"

  addresses = [
    "222.180.82.37/32",
    "180.158.42.112/32",
    "103.121.39.54/32",
    "144.126.228.231/32"
  ]

}

resource "aws_wafv2_web_acl_association" "sre-bot" {
  resource_arn = aws_lb.sre_bot.arn
  web_acl_arn  = aws_wafv2_web_acl.sre-bot.arn
  provider     = aws.core_services
}
resource "aws_cloudwatch_log_group" "sre_bot_waf_log_group" {
  name              = "aws-waf-logs-sre-bot"
  provider          = aws.core_services
  retention_in_days = 30
}
resource "aws_wafv2_web_acl_logging_configuration" "sre-bot" {
  resource_arn            = aws_wafv2_web_acl.sre-bot.arn
  log_destination_configs = [aws_cloudwatch_log_group.sre_bot_waf_log_group.arn]
  provider                = aws.core_services

  # Drops the requests WebhookPathLabel marked, which the app's access line records by route. No action condition:
  # AWS does not document ALLOW as matching a request that only the default action allowed. The condition needs
  # the label's fully qualified name.
  logging_filter {
    default_behavior = "KEEP"

    filter {
      behavior    = "DROP"
      requirement = "MEETS_ALL"

      condition {
        label_name_condition {
          label_name = "awswaf:${data.aws_caller_identity.current.account_id}:webacl:${aws_wafv2_web_acl.sre-bot.name}:${local.waf_webhook_path_label}"
        }
      }
    }
  }
}
