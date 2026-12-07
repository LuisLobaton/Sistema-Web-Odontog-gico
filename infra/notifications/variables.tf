variable "aws_region" {
  description = "Región AWS que también contiene la identidad verificada en SES."
  type        = string
}

variable "environment" {
  description = "Entorno de esta integración."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "qa", "prod"], var.environment)
    error_message = "El entorno debe ser dev, qa o prod."
  }
}

variable "ses_identity_arn" {
  description = "ARN de la identidad SES verificada previamente en la misma región."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^arn:[a-z0-9-]+:ses:[a-z0-9-]+:[0-9]{12}:identity/[^*?]+$", var.ses_identity_arn))
    error_message = "Ingresa el ARN de una identidad concreta de SES."
  }
}

variable "ses_sender" {
  description = "Correo remitente cubierto por la identidad verificada."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[^ @]+@[^ @]+\\.[^ @]+$", var.ses_sender))
    error_message = "Ingresa un correo remitente válido."
  }
}

variable "max_concurrency" {
  description = "Tope de ejecuciones paralelas que puede iniciar la cola SQS."
  type        = number
  default     = 2

  validation {
    condition     = contains([2, 3, 4, 5, 6, 7, 8, 9, 10], var.max_concurrency)
    error_message = "Ingresa un entero entre 2 y 10."
  }
}
