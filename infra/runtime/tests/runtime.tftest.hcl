mock_provider "aws" {}

variables {
  aws_region          = "us-east-2"
  api_ami_id          = format("ami-%08d", 1)
  allowed_ipv4_cidr   = "203.0.113.42/32"
  api_certificate_arn = "arn:aws:acm:us-east-2:123456789012:certificate/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"

  network = {
    vpc_id              = "vpc-12345678"
    public_subnet_ids   = ["subnet-11111111", "subnet-22222222"]
    app_subnet_ids      = ["subnet-33333333", "subnet-44444444"]
    database_subnet_ids = ["subnet-55555555", "subnet-66666666"]
  }

  queue = {
    arn = "arn:aws:sqs:us-east-2:123456789012:odontologia-dev-notificaciones.fifo"
    url = "https://sqs.us-east-2.amazonaws.com/123456789012/odontologia-dev-notificaciones.fifo"
  }
}

run "preparar_base_antes_de_arrancar_la_api" {
  command = plan

  assert {
    condition = (
      aws_db_instance.postgres.engine == "postgres" &&
      aws_db_instance.postgres.storage_encrypted &&
      !aws_db_instance.postgres.publicly_accessible &&
      aws_db_instance.postgres.manage_master_user_password &&
      aws_db_instance.postgres.backup_retention_period == 7
    )
    error_message = "RDS debe ser PostgreSQL privado, cifrado y con respaldo habilitado."
  }

  assert {
    condition     = aws_autoscaling_group.api.desired_capacity == 0
    error_message = "La primera fase debe permitir configurar el secreto antes de arrancar EC2."
  }

  assert {
    condition     = aws_lb_listener.api_https.port == 443 && aws_lb_listener.api_https.protocol == "HTTPS"
    error_message = "La entrada de la API debe ser HTTPS."
  }
}

run "iniciar_ec2_en_subredes_privadas" {
  command = plan

  variables {
    enable_compute   = true
    desired_capacity = 2
  }

  assert {
    condition = (
      aws_autoscaling_group.api.desired_capacity == 2 &&
      aws_autoscaling_group.api.vpc_zone_identifier == toset(var.network.app_subnet_ids) &&
      !one(aws_launch_template.api.network_interfaces).associate_public_ip_address &&
      one(aws_launch_template.api.metadata_options).http_tokens == "required"
    )
    error_message = "La fase de ejecución debe iniciar dos instancias privadas con IMDSv2."
  }

  assert {
    condition     = one(aws_lb_target_group.api.health_check).path == "/health"
    error_message = "El target group debe comprobar la disponibilidad de la API."
  }
}

run "vpc_dedicada_sin_frontend" {
  command = plan

  variables {
    network            = null
    availability_zones = ["us-east-2a", "us-east-2b"]
  }

  assert {
    condition = (
      length(aws_vpc.runtime) == 1 &&
      length(aws_subnet.public) == 2 &&
      length(aws_subnet.app) == 2 &&
      length(aws_subnet.database) == 2 &&
      length(aws_route_table_association.public) == 2
    )
    error_message = "Se requieren dos zonas con subredes de acceso, aplicación y base de datos."
  }
}

run "demo_https_sin_dominio" {
  command = plan

  variables {
    use_gateway_endpoint = true
    api_certificate_arn  = null
  }

  assert {
    condition = (
      aws_lb.api.internal &&
      aws_lb_listener.api_https.protocol == "HTTP" &&
      aws_lb_listener.api_https.port == 80 &&
      length(aws_vpc_security_group_ingress_rule.edge_https) == 0
    )
    error_message = "Gateway debe ser la única entrada pública y el ALB debe quedar privado."
  }

  assert {
    condition = (
      contains(one(aws_api_gateway_rest_api.api[0].endpoint_configuration).types, "REGIONAL") &&
      aws_api_gateway_integration.alb[0].connection_type == "VPC_LINK" &&
      aws_api_gateway_resource.paths[0].path_part == "{proxy+}" &&
      jsondecode(aws_api_gateway_rest_api_policy.api[0].policy).Statement[1].Condition.NotIpAddress["aws:SourceIp"] == var.allowed_ipv4_cidr
    )
    error_message = "La URL de AWS debe reenviar las rutas al ALB privado y restringir la IP de la demo."
  }
}

run "acceder_a_ec2_sin_ssh_publico" {
  command = plan

  variables {
    enable_compute         = true
    enable_session_manager = true
    bootstrap_database     = true
    desired_capacity       = 1
  }

  assert {
    condition = (
      aws_autoscaling_group.api.health_check_type == "EC2" &&
      aws_autoscaling_group.api.desired_capacity == 1 &&
      contains(keys(aws_vpc_endpoint.api), "ssm") &&
      contains(keys(aws_vpc_endpoint.api), "ssmmessages") &&
      length(aws_iam_role_policy_attachment.session_manager) == 1
    )
    error_message = "El host de preparación debe conservarse y ser accesible por Session Manager."
  }
}
