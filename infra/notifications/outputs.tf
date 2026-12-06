output "queue_url" {
  description = "URL para configurar ODONTO_QUEUE_URL en el trabajador."
  value       = aws_sqs_queue.notifications.url
  sensitive   = true
}

output "queue_arn" {
  description = "ARN que se usa para limitar el permiso sqs:SendMessage del productor."
  value       = aws_sqs_queue.notifications.arn
  sensitive   = true
}
