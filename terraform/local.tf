locals {
  # The WAF AuthorizedEndpoints allow-list; app/tests/unit/server/test_server_edge_allow_list_routes.py
  # checks it against every route the app mounts (decisions/security.md).
  authorized_endpoints = jsondecode(file("${path.module}/authorized_endpoints.json"))

  # Path prefixes the WAF's body and rate rules match on: the versioned API, and the webhook ingress under it.
  api_path_prefix         = "/api/v1/"
  api_webhook_path_prefix = "/api/v1/hook/"

  # Webhook ingress mounts, whose next path segment is the URL token, and the WAF label their requests get.
  webhook_path_prefixes  = ["/hook/", local.api_webhook_path_prefix]
  waf_webhook_path_label = "webhook-path"

  api_cloudwatch_log_group = "/ecs/sre-bot-app"
  error_logged             = "SREBotErrorLogged"
  error_namespace          = "SREBot"
  warning_logged           = "SREBotWarningLogged"

  # Case-insensitive regex for error-worthy log lines.
  # CloudWatch metric filter matching for plain text terms is case-sensitive,
  # so each letter is expanded with a character class.
  error_logged_regex_filter = "[eE][rR][rR][oO][rR]|[eE][xX][cC][eE][pP][tT][iI][oO][nN]"
  # Regex matched against the raw log line to exclude known false positives
  # from the error metric. Extend to silence new ones.
  # Non-5xx uvicorn access lines are skipped because the client controls the
  # request line: a query string such as ?error=1 would otherwise raise the alarm.
  error_logged_skip_regex_filter = "level.{0,6}warning|level.{0,6}info|HTTP/1.[01]. [1-4][0-9][0-9] "
  error_logged_pattern           = "[w=%${local.error_logged_regex_filter}% && w!=%${local.error_logged_skip_regex_filter}%]"

  # Plain-text terms that indicate a warning-level log line
  warning_logged_filters = [
    "WARNING",
  ]
  # Regexes matched against the raw log line to detect a structured warning-level log line
  warning_logged_regex_filters = [
    "level.{0,6}warning", # structlog JSON renders {"level": "warning", ...} with a space after the colon; \S excludes that space
  ]
  warning_logged_pattern = "[w=\"*${join("*\" || w=\"*", local.warning_logged_filters)}*\" || ${join(" || ", [for term in local.warning_logged_regex_filters : "w=%${term}%"])}]"
}
