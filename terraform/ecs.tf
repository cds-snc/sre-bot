resource "aws_ecs_cluster" "sre-bot" {
  name = "sre-bot-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_ecs_task_definition" "sre-bot" {
  family                   = "sre-bot-task"
  execution_role_arn       = aws_iam_role.sre-bot.arn
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.fargate_cpu
  memory                   = var.fargate_memory
  task_role_arn            = aws_iam_role.sre-bot.arn

  # The deploy workflow registers the revisions the service runs (decisions/deployment.md).
  # Keep every revision ACTIVE so a rollback target is never deregistered; track_latest
  # stays false so the workflow's revisions are not drift. The :latest image below is only
  # the render base: the workflow replaces it with the build's image digest.
  skip_destroy = true

  container_definitions = templatefile("${path.module}/templates/sre-bot.json.tpl", {
    awslogs-group         = aws_cloudwatch_log_group.sre-bot_group.name
    awslogs-region        = "ca-central-1"
    awslogs-stream-prefix = "ecs-sre-bot"
    image                 = "${aws_ecr_repository.sre-bot.repository_url}:latest"
    forwarded_allow_ips   = join(",", module.vpc.public_subnet_cidr_blocks)
    secrets = jsonencode([
      for name in sort(local.sre_bot_secret_names) :
      { name = name, valueFrom = aws_ssm_parameter.sre_bot_secret[name].arn }
    ])
  })

  # Registered only once the execution role can read every secret above: a revision that names a
  # parameter the role cannot read yet fails every task launch (decisions/deployment.md).
  depends_on = [
    aws_iam_policy.sre-bot_secrets_manager,
    aws_iam_role_policy_attachment.secrets_manager,
  ]
}

resource "aws_ecs_service" "main" {
  name             = "sre-bot-service"
  cluster          = aws_ecs_cluster.sre-bot.id
  task_definition  = aws_ecs_task_definition.sre-bot.arn
  desired_count    = 2
  launch_type      = "FARGATE"
  platform_version = "1.4.0"
  propagate_tags   = "SERVICE"

  network_configuration {
    security_groups  = [aws_security_group.ecs_tasks.id]
    subnets          = module.vpc.private_subnet_ids
    assign_public_ip = false
  }

  depends_on = [
    aws_lb_listener.sre_bot_listener,
    aws_iam_role_policy_attachment.ecs_task_execution
  ]

  load_balancer {
    target_group_arn = aws_lb_target_group.sre_bot.arn
    container_name   = "sre-bot"
    container_port   = 8000
  }

  # Ignore unhealthy load balancer and container checks while a task boots.
  health_check_grace_period_seconds = 60

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  # Enable deployment alarms
  alarms {
    enable      = true
    rollback    = true
    alarm_names = [aws_cloudwatch_metric_alarm.sre_bot_high_cpu.alarm_name, aws_cloudwatch_metric_alarm.sre_bot_high_memory.alarm_name]
  }

  tags = {
    "CostCentre" = var.billing_code
  }

  # The deploy workflow owns which revision runs (decisions/deployment.md).
  lifecycle {
    ignore_changes = [task_definition]
  }
}

resource "aws_cloudwatch_log_group" "sre-bot_group" {
  name              = "/ecs/sre-bot-app"
  provider          = aws.core_services
  retention_in_days = 30

  tags = {
    Name = "sre-bot-log-group"
  }
}

resource "aws_cloudwatch_log_stream" "sre-bot_stream" {
  name           = "sre-bot-log-stream"
  provider       = aws.core_services
  log_group_name = aws_cloudwatch_log_group.sre-bot_group.name
}
