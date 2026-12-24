# Runs the app's container on Fargate, so there is no server to look after.

data "aws_region" "current" {}

resource "aws_ecr_repository" "app" {
  name         = "note-chat"
  force_delete = true # so "terraform destroy" also removes the images
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the last 3 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 3 }
      action       = { type = "expire" }
    }]
  })
}

# Terraform makes the empty box. You put the key in with the AWS CLI, so it never touches Git or state.
resource "aws_secretsmanager_secret" "anthropic" {
  name                    = "note-chat/anthropic-api-key"
  recovery_window_in_days = 0
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/note-chat"
  retention_in_days = 7
}

data "aws_iam_policy_document" "ecs_can_use" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# Used by AWS to start the container: pull the image, write logs and read these two secrets.
# The app's own code gets no AWS permissions, because it doesn't call AWS.
resource "aws_iam_role" "start_app" {
  name               = "note-chat-start-app"
  assume_role_policy = data.aws_iam_policy_document.ecs_can_use.json
}

resource "aws_iam_role_policy_attachment" "start_app" {
  role       = aws_iam_role.start_app.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "read_secrets" {
  name = "read-secrets"
  role = aws_iam_role.start_app.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = "secretsmanager:GetSecretValue"
      Resource = [
        aws_secretsmanager_secret.anthropic.arn,
        aws_db_instance.postgres.master_user_secret[0].secret_arn,
      ]
    }]
  })
}

resource "aws_ecs_cluster" "main" {
  name = "note-chat"
}

resource "aws_ecs_task_definition" "app" {
  family                   = "note-chat"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 2048 # the smallest AWS allows with 1 CPU
  execution_role_arn       = aws_iam_role.start_app.arn

  container_definitions = jsonencode([{
    name         = "app"
    image        = "${aws_ecr_repository.app.repository_url}:latest"
    essential    = true
    portMappings = [{ containerPort = 8000 }]
    environment = [
      { name = "DATABASE_URL", value = "postgresql+asyncpg://postgres@${aws_db_instance.postgres.endpoint}/notechat" },
      { name = "REDIS_URL", value = "rediss://${aws_elasticache_replication_group.redis.primary_endpoint_address}:6379" },
      # Believe the caller's address only when it comes from our own load balancer.
      { name = "FORWARDED_ALLOW_IPS", value = aws_vpc.main.cidr_block },
    ]
    secrets = [
      { name = "ANTHROPIC_API_KEY", valueFrom = aws_secretsmanager_secret.anthropic.arn },
      { name = "DATABASE_PASSWORD", valueFrom = "${aws_db_instance.postgres.master_user_secret[0].secret_arn}:password::" },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app.name
        awslogs-region        = data.aws_region.current.region
        awslogs-stream-prefix = "app"
      }
    }
  }])
}

resource "aws_ecs_service" "app" {
  name            = "note-chat"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  health_check_grace_period_seconds = 120

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.app.id]
    assign_public_ip = true # cheaper than a NAT gateway, and the firewall still blocks visitors
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "app"
    container_port   = 8000
  }

  depends_on = [aws_lb_listener.http, aws_iam_role_policy.read_secrets]
}

resource "aws_lb" "main" {
  name               = "note-chat"
  load_balancer_type = "application"
  subnets            = aws_subnet.public[*].id
  security_groups    = [aws_security_group.load_balancer.id]
  idle_timeout       = 180 # one question can take several Claude calls
}

resource "aws_lb_target_group" "app" {
  name                 = "note-chat"
  vpc_id               = aws_vpc.main.id
  target_type          = "ip"
  protocol             = "HTTP"
  port                 = 8000
  deregistration_delay = 30
  health_check {
    path = "/health"
  }
}

# Plain HTTP, so use sample data only. HTTPS needs a domain name and a certificate.
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
