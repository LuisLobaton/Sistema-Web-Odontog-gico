output "launch_template_id" {
  description = "ID del Launch Template para el backend"
  value       = aws_launch_template.app_template.id
}

output "autoscaling_group_name" {
  description = "Nombre del Auto Scaling Group"
  value       = aws_autoscaling_group.app_asg.name
}
output "api_network" {
  description = "IDs de red para el módulo de ejecución de la API."
  value = {
    vpc_id              = aws_vpc.main.id
    public_subnet_ids   = aws_subnet.public[*].id
    app_subnet_ids      = aws_subnet.private_app[*].id
    database_subnet_ids = aws_subnet.private_db[*].id
  }
}
