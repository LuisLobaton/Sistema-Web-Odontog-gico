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
  description = "Red existente. Omítela para crear una VPC dedicada sin NAT."
  type = object({
    vpc_id              = string
    public_subnet_ids   = list(string)
    app_subnet_ids      = list(string)
    database_subnet_ids = list(string)
  })
  default = null

  validation {
    condition = var.network == null ? true : alltrue([
      length(distinct(var.network.public_subnet_ids)) >= 2,
      length(distinct(var.network.app_subnet_ids)) >= 2,
      length(distinct(var.network.database_subnet_ids)) >= 2,
    ])
    error_message = "Indica al menos dos subredes distintas para cada capa."
  }
}

variable "availability_zones" {
  description = "Dos zonas disponibles en la cuenta cuando el módulo crea la VPC."
  type        = list(string)
  default     = []
}

variable "runtime_vpc_cidr" {
  description = "Bloque IPv4 para la VPC dedicada."
  type        = string
  default     = "10.44.0.0/16"

  validation {
    condition     = can(cidrnetmask(var.runtime_vpc_cidr)) && can(cidrsubnet(var.runtime_vpc_cidr, 8, 21))
    error_message = "Indica un bloque IPv4 que permita crear las seis subredes."
  }
}

variable "database_instance_class" {
  description = "Tamaño de la instancia de PostgreSQL."
  type        = string
  default     = "db.t4g.micro"
}

variable "protect_resources" {
  description = "Mantener la protección contra eliminación del ALB y de RDS."
  type        = bool
  default     = true
}

variable "retain_final_snapshot" {
  description = "Conservar la copia final de RDS al retirar el entorno."
  type        = bool
  default     = true
}

variable "enable_compute" {
  description = "Iniciar EC2 después de configurar el secreto de aplicación."
  type        = bool
  default     = false
}

variable "enable_session_manager" {
  description = "Habilitar administración autorizada de EC2 sin abrir SSH."
  type        = bool
  default     = false
}

variable "bootstrap_database" {
  description = "Conservar EC2 durante la configuración inicial de la base en DEV."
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

variable "use_gateway_endpoint" {
  description = "Publicar HTTPS por la URL de AWS y dejar el balanceador privado."
  type        = bool
  default     = false
}

variable "api_certificate_arn" {
  description = "ARN del certificado ACM cuando la entrada HTTPS se configura en el ALB."
  type        = string
  default     = null
}

variable "allowed_ipv4_cidr" {
  description = "Rango IPv4 autorizado para la demostración por HTTPS."
  type        = string

  validation {
    condition     = can(cidrnetmask(var.allowed_ipv4_cidr)) && !endswith(var.allowed_ipv4_cidr, "/0")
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
