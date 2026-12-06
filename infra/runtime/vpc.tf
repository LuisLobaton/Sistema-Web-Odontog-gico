locals {
  managed_zones = var.network == null ? var.availability_zones : []
  runtime_network = var.network != null ? var.network : {
    vpc_id              = aws_vpc.runtime[0].id
    public_subnet_ids   = aws_subnet.public[*].id
    app_subnet_ids      = aws_subnet.app[*].id
    database_subnet_ids = aws_subnet.database[*].id
  }
}

resource "aws_vpc" "runtime" {
  count                = var.network == null ? 1 : 0
  cidr_block           = var.runtime_vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  lifecycle {
    precondition {
      condition     = length(distinct(var.availability_zones)) == 2
      error_message = "Para crear una VPC indica dos zonas de disponibilidad distintas."
    }
  }
}

resource "aws_default_security_group" "runtime" {
  count  = length(aws_vpc.runtime)
  vpc_id = aws_vpc.runtime[count.index].id

  ingress = []
  egress  = []
}

resource "aws_internet_gateway" "runtime" {
  count  = length(aws_vpc.runtime)
  vpc_id = aws_vpc.runtime[count.index].id
}

resource "aws_subnet" "public" {
  count                   = length(local.managed_zones)
  vpc_id                  = aws_vpc.runtime[0].id
  availability_zone       = local.managed_zones[count.index]
  cidr_block              = cidrsubnet(var.runtime_vpc_cidr, 8, count.index)
  map_public_ip_on_launch = false
}

resource "aws_subnet" "app" {
  count                   = length(local.managed_zones)
  vpc_id                  = aws_vpc.runtime[0].id
  availability_zone       = local.managed_zones[count.index]
  cidr_block              = cidrsubnet(var.runtime_vpc_cidr, 8, 10 + count.index)
  map_public_ip_on_launch = false
}

resource "aws_subnet" "database" {
  count                   = length(local.managed_zones)
  vpc_id                  = aws_vpc.runtime[0].id
  availability_zone       = local.managed_zones[count.index]
  cidr_block              = cidrsubnet(var.runtime_vpc_cidr, 8, 20 + count.index)
  map_public_ip_on_launch = false
}

resource "aws_route_table" "public" {
  count  = length(aws_vpc.runtime)
  vpc_id = aws_vpc.runtime[count.index].id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.runtime[count.index].id
  }
}

resource "aws_route_table_association" "public" {
  count          = length(aws_subnet.public)
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public[0].id
}
