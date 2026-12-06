variable "aws_region" {
  description = "Región de la red, la AMI, el certificado y la cola de notificaciones."
  type        = string
}

variable "environment" {
  description = "Nombre del entorno de la API."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "qa", "prod"], var.environment)
    error_message = "El entorno debe ser dev, qa o prod."
  }
}

variable "network" {
  description = "Red existente y subredes en al menos dos zonas de disponibilidad."
  type = object({
    vpc_id              = string
    public_subnet_ids   = list(string)
    app_subnet_ids      = list(string)
    database_subnet_ids = list(string)
  })

  validation {
    condition = alltrue([
      length(distinct(var.network.public_subnet_ids)) >= 2,
      length(distinct(var.network.app_subnet_ids)) >= 2,
      length(distinct(var.network.database_subnet_ids)) >= 2,
    ])
    error_message = "Indica al menos dos subredes distintas para cada capa."
  }
}

variable "database_instance_class" {
  description = "Tamaño de la instancia de PostgreSQL."
  type        = string
  default     = "db.t4g.micro"
}

variable "enable_compute" {
  description = "Iniciar EC2 después de configurar el secreto de aplicación."
  type        = bool
  default     = false
}

variable "desired_capacity" {
  description = "Cantidad de servidores de aplicación en el Auto Scaling Group."
  type        = number
  default     = 2

  validation {
    condition     = contains([1, 2, 3, 4], var.desired_capacity)
    error_message = "La capacidad debe estar entre 1 y 4."
  }
}

variable "api_ami_id" {
  description = "AMI con Docker, AWS CLI, la imagen odontologia-backend:release y el certificado CA de RDS."
  type        = string

  validation {
    condition     = can(regex("^ami-([0-9a-f]{8}|[0-9a-f]{17})$", var.api_ami_id))
    error_message = "Ingresa el ID de una AMI preparada para la aplicación."
  }
}

variable "api_certificate_arn" {
  description = "ARN de un certificado ACM validado para el dominio de la API."
  type        = string
}

variable "allowed_ipv4_cidr" {
  description = "Rango IPv4 autorizado para la demostración por HTTPS."
  type        = string

  validation {
    condition     = can(cidrnetmask(var.allowed_ipv4_cidr)) && var.allowed_ipv4_cidr != "0.0.0.0/0"
    error_message = "Usa un rango IPv4 concreto para el acceso a la API."
  }
}

variable "queue" {
  description = "ARN y URL de la cola creada por infra/notifications en la misma región."
  type = object({
    arn = string
    url = string
  })
  sensitive = true
}
