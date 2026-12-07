packer {
  required_plugins {
    amazon = {
      source  = "github.com/hashicorp/amazon"
      version = "= 1.8.4"
    }
  }
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "subnet_id" {
  type = string
}

variable "source_ami" {
  type = string
}

variable "source_revision" {
  type = string
}

source "amazon-ebs" "backend" {
  region                                    = var.aws_region
  subnet_id                                 = var.subnet_id
  source_ami                                = var.source_ami
  instance_type                             = "t3.small"
  ssh_username                              = "ec2-user"
  ssh_timeout                               = "10m"
  associate_public_ip_address               = true
  temporary_security_group_source_public_ip = true
  ami_name                                  = "odontologia-dev-${substr(var.source_revision, 0, 12)}-${formatdate("YYYYMMDDhhmmss", timestamp())}"

  launch_block_device_mappings {
    device_name           = "/dev/xvda"
    volume_size           = 12
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true
  }

  tags = {
    Project     = "sistema-odontologico"
    Environment = "dev"
    Revision    = var.source_revision
  }
}

build {
  sources = ["source.amazon-ebs.backend"]

  provisioner "shell" {
    script           = "${path.root}/preparar-backend.sh"
    environment_vars = ["ODONTO_REVISION=${var.source_revision}"]
  }
}
