resource "aws_iam_role" "api" {
  name = "${local.prefix}-api-ec2"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "api" {
  name = "${local.prefix}-api-integraciones"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = aws_secretsmanager_secret.application.arn
      },
      {
        Effect   = "Allow"
        Action   = "sqs:SendMessage"
        Resource = var.queue.arn
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.api.arn}:*"
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "session_manager" {
  count      = var.enable_session_manager ? 1 : 0
  role       = aws_iam_role.api.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "api" {
  name = "${local.prefix}-api"
  role = aws_iam_role.api.name
}

resource "aws_lb" "api" {
  name                       = "${local.prefix}-api"
  internal                   = var.use_gateway_endpoint
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.edge.id]
  subnets                    = var.use_gateway_endpoint ? local.runtime_network.app_subnet_ids : local.runtime_network.public_subnet_ids
  drop_invalid_header_fields = true
  enable_deletion_protection = var.protect_resources
}

resource "aws_lb_target_group" "api" {
  name     = "${local.prefix}-api"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = local.runtime_network.vpc_id

  health_check {
    path                = "/health"
    matcher             = "200"
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "api_https" {
  load_balancer_arn = aws_lb.api.arn
  port              = var.use_gateway_endpoint ? 80 : 443
  protocol          = var.use_gateway_endpoint ? "HTTP" : "HTTPS"
  certificate_arn   = var.use_gateway_endpoint ? null : var.api_certificate_arn
  ssl_policy        = var.use_gateway_endpoint ? null : "ELBSecurityPolicy-TLS13-1-2-2021-06"

  lifecycle {
    precondition {
      condition     = var.use_gateway_endpoint ? var.environment == "dev" : var.api_certificate_arn != null
      error_message = "Usa la URL de API Gateway solo en DEV o proporciona un certificado ACM para el ALB."
    }
  }

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }
}

resource "aws_launch_template" "api" {
  name_prefix   = "${local.prefix}-api-"
  image_id      = var.api_ami_id
  instance_type = "t3.micro"

  iam_instance_profile {
    name = aws_iam_instance_profile.api.name
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  network_interfaces {
    associate_public_ip_address = false
    security_groups             = [aws_security_group.api.id]
  }

  tag_specifications {
    resource_type = "instance"
    tags = {
      Project     = "sistema-odontologico"
      Environment = var.environment
    }
  }

  user_data = base64encode(templatefile("${path.module}/bootstrap.sh.tftpl", {
    region_b64        = base64encode(var.aws_region)
    queue_b64         = base64encode(var.queue.url)
    logs_b64          = base64encode(aws_cloudwatch_log_group.api.name)
    secret_b64        = base64encode(aws_secretsmanager_secret.application.arn)
    database_host_b64 = base64encode(aws_db_instance.postgres.address)
  }))
}

resource "aws_autoscaling_group" "api" {
  name                      = "${local.prefix}-api"
  min_size                  = local.capacity
  max_size                  = 4
  desired_capacity          = local.capacity
  health_check_type         = var.bootstrap_database ? "EC2" : "ELB"
  health_check_grace_period = 180
  target_group_arns         = [aws_lb_target_group.api.arn]
  vpc_zone_identifier       = local.runtime_network.app_subnet_ids

  launch_template {
    id      = aws_launch_template.api.id
    version = aws_launch_template.api.latest_version
  }

  instance_refresh {
    strategy = "Rolling"
  }

  lifecycle {
    precondition {
      condition = !var.bootstrap_database || (
        var.environment == "dev" && var.enable_compute && var.enable_session_manager
      )
      error_message = "El arranque inicial requiere DEV, EC2 y Session Manager habilitados."
    }
  }

  tag {
    key                 = "Project"
    value               = "sistema-odontologico"
    propagate_at_launch = true
  }

  depends_on = [
    aws_iam_role_policy.api,
    aws_iam_role_policy_attachment.session_manager,
    aws_lb_listener.api_https,
    aws_vpc_endpoint.api,
  ]
}
