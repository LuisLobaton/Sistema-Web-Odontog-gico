resource "aws_security_group" "edge" {
  vpc_id      = local.runtime_network.vpc_id
  name        = "${local.prefix}-api-alb"
  description = "Entrada restringida del balanceador de la API"
}

resource "aws_security_group" "api" {
  vpc_id      = local.runtime_network.vpc_id
  name        = "${local.prefix}-api-ec2"
  description = "Servidores privados de la API"
}

resource "aws_security_group" "endpoints" {
  vpc_id      = local.runtime_network.vpc_id
  name        = "${local.prefix}-api-endpoints"
  description = "Endpoints privados para la API"
}

resource "aws_vpc_security_group_ingress_rule" "edge_https" {
  count = var.use_gateway_endpoint ? 0 : 1

  security_group_id = aws_security_group.edge.id
  cidr_ipv4         = var.allowed_ipv4_cidr
  description       = "HTTPS desde la ubicacion de la demostracion"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

moved {
  from = aws_vpc_security_group_ingress_rule.edge_https
  to   = aws_vpc_security_group_ingress_rule.edge_https[0]
}

resource "aws_vpc_security_group_egress_rule" "edge_to_api" {
  security_group_id            = aws_security_group.edge.id
  referenced_security_group_id = aws_security_group.api.id
  description                  = "Solicitudes y health checks hacia la API"
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_ingress_rule" "api_from_edge" {
  security_group_id            = aws_security_group.api.id
  referenced_security_group_id = aws_security_group.edge.id
  description                  = "Trafico proveniente solo del ALB"
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_egress_rule" "api_to_postgres" {
  security_group_id            = aws_security_group.api.id
  referenced_security_group_id = aws_security_group.database.id
  description                  = "Conexion PostgreSQL cifrada"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "postgres_from_api" {
  security_group_id            = aws_security_group.database.id
  referenced_security_group_id = aws_security_group.api.id
  description                  = "Conexion desde el grupo de seguridad de la aplicacion"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_egress_rule" "api_to_endpoints" {
  security_group_id            = aws_security_group.api.id
  referenced_security_group_id = aws_security_group.endpoints.id
  description                  = "HTTPS a los servicios privados de AWS"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_from_api" {
  security_group_id            = aws_security_group.endpoints.id
  referenced_security_group_id = aws_security_group.api.id
  description                  = "HTTPS desde EC2"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_endpoint" "api" {
  for_each = toset(concat(["logs", "secretsmanager", "sqs"], var.enable_session_manager ? ["ssm", "ssmmessages"] : []))

  vpc_id              = local.runtime_network.vpc_id
  service_name        = "com.amazonaws.${var.aws_region}.${each.key}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = local.runtime_network.app_subnet_ids
  security_group_ids  = [aws_security_group.endpoints.id]
}
