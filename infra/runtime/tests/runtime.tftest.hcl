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
