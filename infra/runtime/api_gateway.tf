resource "aws_security_group" "gateway_link" {
  count       = var.use_gateway_endpoint ? 1 : 0
  vpc_id      = local.runtime_network.vpc_id
  name        = "${local.prefix}-gateway-link"
  description = "Conecta API Gateway exclusivamente al ALB privado"
}

resource "aws_vpc_security_group_egress_rule" "gateway_to_alb" {
  count                        = var.use_gateway_endpoint ? 1 : 0
  security_group_id            = aws_security_group.gateway_link[0].id
  referenced_security_group_id = aws_security_group.edge.id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
  description                  = "Unico destino de la integracion privada"
}

resource "aws_vpc_security_group_ingress_rule" "edge_from_gateway" {
  count                        = var.use_gateway_endpoint ? 1 : 0
  security_group_id            = aws_security_group.edge.id
  referenced_security_group_id = aws_security_group.gateway_link[0].id
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
  description                  = "HTTP privado desde el VPC Link"
}

resource "aws_apigatewayv2_vpc_link" "api" {
  count              = var.use_gateway_endpoint ? 1 : 0
  name               = "${local.prefix}-api-link"
  subnet_ids         = local.runtime_network.app_subnet_ids
  security_group_ids = [aws_security_group.gateway_link[0].id]
}

resource "aws_api_gateway_rest_api" "api" {
  count       = var.use_gateway_endpoint ? 1 : 0
  name        = "${local.prefix}-api"
  description = "Entrada HTTPS de la API para la validación académica en DEV"

  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

resource "aws_api_gateway_rest_api_policy" "api" {
  count       = var.use_gateway_endpoint ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.api[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
      },
      {
        Effect    = "Deny"
        Principal = "*"
        Action    = "execute-api:Invoke"
        Resource  = "execute-api:/*"
        Condition = { NotIpAddress = { "aws:SourceIp" = var.allowed_ipv4_cidr } }
      }
    ]
  })
}

resource "aws_api_gateway_resource" "paths" {
  count       = var.use_gateway_endpoint ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.api[0].id
  parent_id   = aws_api_gateway_rest_api.api[0].root_resource_id
  path_part   = "{proxy+}"
}

resource "aws_api_gateway_method" "paths" {
  count         = var.use_gateway_endpoint ? 1 : 0
  rest_api_id   = aws_api_gateway_rest_api.api[0].id
  resource_id   = aws_api_gateway_resource.paths[0].id
  http_method   = "ANY"
  authorization = "NONE"
  request_parameters = {
    "method.request.path.proxy" = true
  }
}

resource "aws_api_gateway_integration" "alb" {
  count                   = var.use_gateway_endpoint ? 1 : 0
  rest_api_id             = aws_api_gateway_rest_api.api[0].id
  resource_id             = aws_api_gateway_resource.paths[0].id
  http_method             = aws_api_gateway_method.paths[0].http_method
  integration_http_method = "ANY"
  type                    = "HTTP_PROXY"
  connection_type         = "VPC_LINK"
  connection_id           = aws_apigatewayv2_vpc_link.api[0].id
  integration_target      = aws_lb.api.arn
  uri                     = "http://${aws_lb.api.dns_name}:80/{proxy}"

  request_parameters = {
    "integration.request.path.proxy" = "method.request.path.proxy"
  }

  depends_on = [aws_lb_listener.api_https]
}

resource "aws_api_gateway_deployment" "api" {
  count       = var.use_gateway_endpoint ? 1 : 0
  rest_api_id = aws_api_gateway_rest_api.api[0].id
  triggers = {
    configuration = sha1(jsonencode({
      policy  = aws_api_gateway_rest_api_policy.api[0].policy
      method  = aws_api_gateway_method.paths[0]
      backend = aws_api_gateway_integration.alb[0]
    }))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "dev" {
  count         = var.use_gateway_endpoint ? 1 : 0
  rest_api_id   = aws_api_gateway_rest_api.api[0].id
  deployment_id = aws_api_gateway_deployment.api[0].id
  stage_name    = var.environment
}
