resource "aws_security_group" "sre_bot_load_balancer" {
  name        = "SRE Bot load balancer"
  provider    = aws.core_services
  description = "Ingress - SRE Bot Load Balancer"
  vpc_id      = module.vpc.vpc_id

  ingress {
    protocol    = "tcp"
    from_port   = 443
    to_port     = 443
    cidr_blocks = ["0.0.0.0/0"] #tfsec:ignore:AWS008
  }

  egress {
    protocol    = "tcp"
    from_port   = 8000
    to_port     = 8000
    cidr_blocks = ["${module.vpc.cidr_block}"] #tfsec:ignore:AWS008
  }

  tags = {
    "CostCentre" = var.billing_code
  }

}

resource "aws_security_group" "ecs_tasks" {
  name        = "sre-bot-security-group"
  provider    = aws.core_services
  description = "Allow inbound and outbout traffic for SRE Bot"
  vpc_id      = module.vpc.vpc_id

  ingress {
    protocol    = "tcp"
    from_port   = 8000
    to_port     = 8000
    cidr_blocks = ["${module.vpc.cidr_block}"]
  }

  egress {
    protocol    = "-1"
    from_port   = 0
    to_port     = 0
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    "CostCentre" = var.billing_code
  }
}

# The rate-limit store (elasticache.tf) accepts the ECS tasks only, on the primary (6379) and reader (6380)
# ports. No egress block: terraform removes the default allow-all egress rule.
resource "aws_security_group" "rate_limit_store" {
  name        = "sre-bot-rate-limit-store"
  provider    = aws.core_services
  description = "Ingress - SRE Bot rate-limit store from the ECS tasks"
  vpc_id      = module.vpc.vpc_id

  ingress {
    description     = "Valkey from the SRE Bot ECS tasks"
    protocol        = "tcp"
    from_port       = 6379
    to_port         = 6380
    security_groups = [aws_security_group.ecs_tasks.id]
  }

  tags = {
    "CostCentre" = var.billing_code
  }
}
