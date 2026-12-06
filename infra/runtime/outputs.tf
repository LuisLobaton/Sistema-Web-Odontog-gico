output "database_address" {
  description = "Endpoint privado de PostgreSQL."
  value       = aws_db_instance.postgres.address
}

output "database_master_secret_arn" {
  description = "Secreto administrado por RDS para aprovisionar el rol de la API."
  value       = try(one(aws_db_instance.postgres.master_user_secret).secret_arn, null)
  sensitive   = true
}

output "application_secret_arn" {
  description = "Secreto de configuración que recibe la URL de la aplicación."
  value       = aws_secretsmanager_secret.application.arn
  sensitive   = true
}

output "api_load_balancer_dns" {
  description = "Destino DNS para el dominio que corresponde al certificado."
  value       = aws_lb.api.dns_name
}

output "api_security_group_id" {
  description = "Grupo de aplicación autorizado a conectar a PostgreSQL."
  value       = aws_security_group.api.id
}
