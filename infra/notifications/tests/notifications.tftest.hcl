mock_provider "aws" {
  override_during = plan

  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:us-east-2:123456789012:odontologia-dev-notificaciones.fifo"
      url = "https://sqs.us-east-2.amazonaws.com/123456789012/odontologia-dev-notificaciones.fifo"
    }
  }
  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/odontologia-dev-notificaciones-lambda"
    }
  }
  mock_resource "aws_lambda_function" {
    defaults = {
      arn = "arn:aws:lambda:us-east-2:123456789012:function:odontologia-dev-notificaciones"
    }
  }
}

override_resource {
  target          = aws_sqs_queue.dead_letters
  override_during = plan
  values = {
    arn = "arn:aws:sqs:us-east-2:123456789012:odontologia-dev-notificaciones-dlq.fifo"
    url = "https://sqs.us-east-2.amazonaws.com/123456789012/odontologia-dev-notificaciones-dlq.fifo"
  }
}

variables {
  aws_region       = "us-east-2"
  ses_identity_arn = "arn:aws:ses:us-east-2:123456789012:identity/example.test"
  ses_sender       = "sender@example.test"
}

run "notification_infrastructure" {
  command = plan

  assert {
    condition     = aws_sqs_queue.notifications.fifo_queue && aws_sqs_queue.dead_letters.fifo_queue
    error_message = "Ambas colas deben ser FIFO."
  }

  assert {
    condition     = jsondecode(aws_sqs_queue.notifications.redrive_policy).deadLetterTargetArn == aws_sqs_queue.dead_letters.arn
    error_message = "La cola principal debe redirigir fallos a la DLQ dedicada."
  }

  assert {
    condition     = aws_sqs_queue.notifications.sqs_managed_sse_enabled && aws_sqs_queue.dead_letters.sqs_managed_sse_enabled
    error_message = "Ambas colas deben tener cifrado en reposo."
  }

  assert {
    condition     = aws_sqs_queue.notifications.visibility_timeout_seconds >= 6 * aws_lambda_function.notifier.timeout
    error_message = "La visibilidad debe cubrir al menos seis veces el tiempo de la función."
  }

  assert {
    condition     = aws_lambda_event_source_mapping.notifications.batch_size == 1
    error_message = "El consumidor debe recibir un solo mensaje por invocación."
  }

  assert {
    condition = (
      aws_lambda_function.notifier.reserved_concurrent_executions == var.max_concurrency &&
      one(aws_lambda_event_source_mapping.notifications.scaling_config).maximum_concurrency == var.max_concurrency
    )
    error_message = "El consumidor SQS debe respetar la concurrencia reservada de Lambda."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.dead_letters.dimensions.QueueName == aws_sqs_queue.dead_letters.name
    error_message = "La alarma debe supervisar la cola de fallos."
  }
}
