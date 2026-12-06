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
  name           = "odontologia-${var.environment}-notificaciones"
  zip_path       = "${path.module}/../../.local/lambda_notifier.zip"
  lambda_timeout = 20
}

resource "aws_sqs_queue" "dead_letters" {
  name                      = "${local.name}-dlq.fifo"
  fifo_queue                = true
  message_retention_seconds = 345600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "notifications" {
  name                       = "${local.name}.fifo"
  fifo_queue                 = true
  sqs_managed_sse_enabled    = true
  message_retention_seconds  = 86400
  visibility_timeout_seconds = 6 * local.lambda_timeout

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead_letters.arn
    maxReceiveCount     = 5
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "dead_letters" {
  queue_url = aws_sqs_queue.dead_letters.url

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.notifications.arn]
  })
}

resource "aws_cloudwatch_log_group" "notifier" {
  name              = "/aws/lambda/${local.name}"
  retention_in_days = 14
}

resource "aws_iam_role" "notifier" {
  name = "${local.name}-lambda"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "notifier" {
  name = "${local.name}-ejecucion"
  role = aws_iam_role.notifier.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
        Resource = aws_sqs_queue.notifications.arn
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.notifier.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = "ses:SendEmail"
        Resource = var.ses_identity_arn
        Condition = {
          StringEquals = { "ses:FromAddress" = var.ses_sender }
        }
      },
    ]
  })
}

resource "aws_lambda_function" "notifier" {
  function_name                  = local.name
  role                           = aws_iam_role.notifier.arn
  runtime                        = "python3.12"
  handler                        = "lambda_notifier.lambda_handler"
  filename                       = local.zip_path
  source_code_hash               = fileexists(local.zip_path) ? filebase64sha256(local.zip_path) : null
  timeout                        = local.lambda_timeout
  reserved_concurrent_executions = var.max_concurrency

  environment {
    variables = { SES_SENDER = var.ses_sender }
  }

  lifecycle {
    precondition {
      condition     = fileexists(local.zip_path)
      error_message = "Empaqueta integrations/lambda_notifier.py antes de generar el plan."
    }
  }

  depends_on = [aws_iam_role_policy.notifier]
}

resource "aws_lambda_event_source_mapping" "notifications" {
  event_source_arn = aws_sqs_queue.notifications.arn
  function_name    = aws_lambda_function.notifier.arn
  batch_size       = 1

  scaling_config {
    maximum_concurrency = var.max_concurrency
  }
}

resource "aws_cloudwatch_metric_alarm" "dead_letters" {
  alarm_name          = "${local.name}-mensajes-fallidos"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = 1
  treat_missing_data  = "notBreaching"
  dimensions          = { QueueName = aws_sqs_queue.dead_letters.name }
}
