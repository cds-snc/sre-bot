variable "billing_code" {
  description = "The billing code to tag our resources with"
  type        = string
}

variable "fargate_cpu" {
  type    = number
  default = 1024
}

variable "fargate_memory" {
  type    = number
  default = 2048
}

variable "error_threshold" {
  description = "CloudWatch alarm threshold for the SRE Bot ERROR logs"
  type        = string
  default     = "1"
}

variable "warning_threshold" {
  description = "CloudWatch alarm threshold for the SRE Bot WARNING logs"
  type        = string
  default     = "10"
}

variable "landing_page_max_query_string_bytes" {
  description = "Largest query string, in bytes, the WAF allows on the landing page before blocking the request"
  type        = number
  default     = 256
}

variable "waf_rate_limit_per_address" {
  description = "Requests one address may make in 5 minutes outside the authenticated API (/api/v1/ except /api/v1/hook/) before the WAF blocks it"
  type        = number
  default     = 1000
  validation {
    condition     = var.waf_rate_limit_per_address >= 10
    error_message = "AWS WAF rate-based rules need a limit of at least 10."
  }
}

variable "waf_api_rate_limit_per_address" {
  description = "Requests one address may make in 5 minutes to the authenticated API (/api/v1/ except /api/v1/hook/) before the WAF blocks it; kept above one principal's app limit over the same window"
  type        = number
  default     = 6000
  validation {
    condition     = var.waf_api_rate_limit_per_address >= 10
    error_message = "AWS WAF rate-based rules need a limit of at least 10."
  }
}

variable "slack_webhook_url" {
  description = "The URL of the Slack webhook."
  type        = string
  sensitive   = true
}


# On-demand DynamoDB tables are capped at these request rates (decisions/deployment.md Tables),
# a cost ceiling against unbounded traffic: past it, requests throttle instead of scaling.
variable "dynamodb_max_read_request_units" {
  description = "Highest read request units per second an on-demand DynamoDB table may serve"
  type        = number
  default     = 1000

  validation {
    condition     = var.dynamodb_max_read_request_units > 0
    error_message = "dynamodb_max_read_request_units must be positive."
  }
}

variable "dynamodb_max_write_request_units" {
  description = "Highest write request units per second an on-demand DynamoDB table may serve"
  type        = number
  default     = 1000

  validation {
    condition     = var.dynamodb_max_write_request_units > 0
    error_message = "dynamodb_max_write_request_units must be positive."
  }
}

# A monthly AWS Budgets cost budget on DynamoDB bounds the spend (decisions/deployment.md Tables):
# the ceilings above bound the request rate, this alerts the warning topic on the bill.
variable "dynamodb_monthly_budget_usd" {
  description = "Monthly DynamoDB cost, in USD, that the budget alerts against"
  type        = number
  default     = 10

  validation {
    condition     = var.dynamodb_monthly_budget_usd > 0
    error_message = "dynamodb_monthly_budget_usd must be positive."
  }
}

variable "dynamodb_budget_actual_alert_percentages" {
  description = "Percentages of the monthly DynamoDB budget at which actual cost alerts the warning topic"
  type        = list(number)
  default     = [80, 100]

  validation {
    condition     = length(var.dynamodb_budget_actual_alert_percentages) > 0
    error_message = "At least one actual alert percentage is required: an empty list leaves the budget without actual alerts."
  }

  validation {
    condition     = alltrue([for p in var.dynamodb_budget_actual_alert_percentages : p > 0 && p <= 1000])
    error_message = "Each actual alert percentage must be above 0 and at most 1000."
  }
}

variable "dynamodb_budget_forecast_alert_percentages" {
  description = "Percentages of the monthly DynamoDB budget at which forecast cost alerts the warning topic"
  type        = list(number)
  default     = [100]

  validation {
    condition     = length(var.dynamodb_budget_forecast_alert_percentages) > 0
    error_message = "At least one forecast alert percentage is required: an empty list leaves the budget without forecast alerts."
  }

  validation {
    condition     = alltrue([for p in var.dynamodb_budget_forecast_alert_percentages : p > 0 && p <= 1000])
    error_message = "Each forecast alert percentage must be above 0 and at most 1000."
  }
}

# The rate-limit store's usage caps bound its cost (decisions/deployment.md, Rate-limit store). The provider
# accepts 1 to 5,000 GB and 1,000 to 15,000,000 ECPUs per second; the counters are a few KB.
variable "rate_limit_store_max_data_storage_gb" {
  description = "Maximum data storage, in GB, the rate-limit store may bill"
  type        = number
  default     = 1

  validation {
    condition     = var.rate_limit_store_max_data_storage_gb >= 1 && var.rate_limit_store_max_data_storage_gb <= 5000
    error_message = "rate_limit_store_max_data_storage_gb must be between 1 and 5000."
  }
}

variable "rate_limit_store_max_ecpu_per_second" {
  description = "Maximum ElastiCache Processing Units per second the rate-limit store may use"
  type        = number
  default     = 1000

  validation {
    condition     = var.rate_limit_store_max_ecpu_per_second >= 1000 && var.rate_limit_store_max_ecpu_per_second <= 15000000
    error_message = "rate_limit_store_max_ecpu_per_second must be between 1000 and 15000000."
  }
}

# A monthly AWS Budgets cost budget on ElastiCache bounds the rate-limit store's spend, at the DynamoDB
# budget's alert percentages. The default is about twice the expected month (the 100 MB storage minimum,
# about 6.72 USD in ca-central-1, plus requests).
variable "elasticache_monthly_budget_usd" {
  description = "Monthly ElastiCache cost, in USD, that the budget alerts against"
  type        = number
  default     = 15

  validation {
    condition     = var.elasticache_monthly_budget_usd > 0
    error_message = "elasticache_monthly_budget_usd must be positive."
  }
}

# Work queue (sqs.tf). A message moves to the DLQ after this many receives without a delete:
# with the 120 s visibility timeout a stuck message reaches the DLQ in about ten minutes.
variable "work_queue_max_receive_count" {
  description = "Receives of one work-queue message before SQS moves it to the DLQ"
  type        = number
  default     = 5

  validation {
    condition     = floor(var.work_queue_max_receive_count) == var.work_queue_max_receive_count && var.work_queue_max_receive_count >= 1 && var.work_queue_max_receive_count <= 1000
    error_message = "work_queue_max_receive_count must be a whole number between 1 and 1000."
  }
}

# The queue's default visibility timeout, sized to the slowest handler; the app also sets one per
# receive from its [queue] settings.
variable "work_queue_visibility_timeout_seconds" {
  description = "Default visibility timeout of the work queue, in seconds"
  type        = number
  default     = 120

  validation {
    condition     = floor(var.work_queue_visibility_timeout_seconds) == var.work_queue_visibility_timeout_seconds && var.work_queue_visibility_timeout_seconds >= 0 && var.work_queue_visibility_timeout_seconds <= 43200
    error_message = "work_queue_visibility_timeout_seconds must be a whole number between 0 and 43200."
  }
}

# Retention: the DLQ keeps a message longer than the work queue, since a Standard DLQ counts from
# the original enqueue time. The app's dedup record outlives the DLQ retention ([queue] settings).
variable "work_queue_retention_seconds" {
  description = "Message retention of the work queue, in seconds (4 days)"
  type        = number
  default     = 345600

  validation {
    condition     = floor(var.work_queue_retention_seconds) == var.work_queue_retention_seconds && var.work_queue_retention_seconds >= 60 && var.work_queue_retention_seconds <= 1209600
    error_message = "work_queue_retention_seconds must be a whole number between 60 and 1209600."
  }
}

variable "work_queue_dlq_retention_seconds" {
  description = "Message retention of the work queue's DLQ, in seconds (14 days, the SQS maximum)"
  type        = number
  default     = 1209600

  validation {
    condition     = floor(var.work_queue_dlq_retention_seconds) == var.work_queue_dlq_retention_seconds && var.work_queue_dlq_retention_seconds >= 60 && var.work_queue_dlq_retention_seconds <= 1209600
    error_message = "work_queue_dlq_retention_seconds must be a whole number between 60 and 1209600."
  }
}

# The age alarm (alarms.tf) fires when the oldest work-queue message stays older than this for five
# minutes: by then a stuck message has used its receives (visibility timeout times receive count).
variable "work_queue_oldest_message_alarm_seconds" {
  description = "Age in seconds of the oldest work-queue message above which the age alarm fires"
  type        = number
  default     = 600

  validation {
    condition     = floor(var.work_queue_oldest_message_alarm_seconds) == var.work_queue_oldest_message_alarm_seconds && var.work_queue_oldest_message_alarm_seconds > 0
    error_message = "work_queue_oldest_message_alarm_seconds must be a positive whole number."
  }
}
