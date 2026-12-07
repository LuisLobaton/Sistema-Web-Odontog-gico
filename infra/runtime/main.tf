terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "sistema-odontologico"
      Environment = var.environment
    }
  }
}

locals {
  prefix   = "odonto-${var.environment}"
  capacity = var.enable_compute ? var.desired_capacity : 0
}

resource "aws_security_group" "database" {
  vpc_id      = local.runtime_network.vpc_id
  name        = "${local.prefix}-postgres"
  description = "RDS PostgreSQL accesible desde la aplicacion privada"
}

resource "aws_db_subnet_group" "postgres" {
  name       = "${local.prefix}-postgres"
  subnet_ids = local.runtime_network.database_subnet_ids
}

resource "aws_db_instance" "postgres" {
  identifier                      = "${local.prefix}-postgres"
  engine                          = "postgres"
  engine_version                  = "16"
  instance_class                  = var.database_instance_class
  allocated_storage               = 20
  storage_type                    = "gp3"
  storage_encrypted               = true
  publicly_accessible             = false
  port                            = 5432
  db_name                         = "odontologia"
  username                        = "odontologia_admin"
  manage_master_user_password     = true
  multi_az                        = var.environment == "prod"
  backup_retention_period         = 7
  auto_minor_version_upgrade      = true
  enabled_cloudwatch_logs_exports = ["postgresql", "upgrade"]
  copy_tags_to_snapshot           = true
  deletion_protection             = var.protect_resources
  skip_final_snapshot             = !var.retain_final_snapshot
  final_snapshot_identifier       = var.retain_final_snapshot ? "${local.prefix}-postgres-final" : null
  db_subnet_group_name            = aws_db_subnet_group.postgres.name
  vpc_security_group_ids          = [aws_security_group.database.id]
}

resource "aws_secretsmanager_secret" "application" {
  name                    = "${local.prefix}/api/postgres"
  description             = "Conexion PostgreSQL del rol de la aplicacion"
  recovery_window_in_days = 30
}
