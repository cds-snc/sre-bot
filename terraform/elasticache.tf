#
# Rate-limit store: the shared counters behind the app's RateLimiter contract (decisions/security.md,
# Rate limiting). ElastiCache Serverless for Valkey, reachable only from the ECS tasks, with IAM
# authentication for the task role: the user group holds one IAM user and no password user.
# The usage caps bound the cost; the ElastiCache budget (budgets.tf) alerts on it (decisions/deployment.md).
#
resource "aws_elasticache_serverless_cache" "rate_limit" {
  name                 = "sre-bot-rate-limit"
  provider             = aws.core_services
  description          = "SRE Bot rate-limit counters"
  engine               = "valkey"
  major_engine_version = "8"

  subnet_ids         = module.vpc.private_subnet_ids
  security_group_ids = [aws_security_group.rate_limit_store.id]
  user_group_id      = aws_elasticache_user_group.rate_limit.user_group_id

  # Counters are disposable: a lost window only resets the limits.
  snapshot_retention_limit = 0

  cache_usage_limits {
    data_storage {
      maximum = var.rate_limit_store_max_data_storage_gb
      unit    = "GB"
    }
    ecpu_per_second {
      maximum = var.rate_limit_store_max_ecpu_per_second
    }
  }

  tags = {
    CostCentre = var.billing_code
    Terraform  = true
  }
}

# IAM authentication: the user id and name are equal, as ElastiCache requires for IAM users, and the
# task role is granted elasticache:Connect on this user and the cache (iam.tf). The access string confines
# the user to the limiter's key prefix and denies the dangerous commands (FLUSHALL, KEYS, CONFIG, ...).
resource "aws_elasticache_user" "rate_limit" {
  user_id       = "sre-bot-rate-limit"
  user_name     = "sre-bot-rate-limit"
  provider      = aws.core_services
  engine        = "valkey"
  access_string = "on ~sre-bot-rl:* +@all -@dangerous"

  authentication_mode {
    type = "iam"
  }

  tags = {
    CostCentre = var.billing_code
    Terraform  = true
  }
}

# A Valkey user group has no default-user requirement, so the IAM user is its only member.
resource "aws_elasticache_user_group" "rate_limit" {
  user_group_id = "sre-bot-rate-limit"
  provider      = aws.core_services
  engine        = "valkey"
  user_ids      = [aws_elasticache_user.rate_limit.user_id]

  tags = {
    CostCentre = var.billing_code
    Terraform  = true
  }
}

# The endpoint the app's [rate_limit_store] uri names in production.toml.
output "rate_limit_store_endpoint" {
  description = "Address and port of the rate-limit store's primary endpoint"
  value       = "${aws_elasticache_serverless_cache.rate_limit.endpoint[0].address}:${aws_elasticache_serverless_cache.rate_limit.endpoint[0].port}"
}
