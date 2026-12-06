package runtime

import rego.v1

resources contains resource if {
    some resource in input.resource_changes
    resource.mode == "managed"
    resource.change.after != null
}

deny contains msg if {
    some resource in resources
    resource.type == "aws_db_instance"
    database := resource.change.after
    not valid_database(database)
    msg := sprintf("RDS debe ser privado, cifrado y tener al menos siete días de respaldo: %s", [resource.address])
}

valid_database(database) if {
    database.publicly_accessible == false
    database.storage_encrypted == true
    database.backup_retention_period >= 7
}

deny contains msg if {
    some resource in resources
    resource.type == "aws_lb_listener"
    object.get(resource.change.after, "protocol", "") != "HTTPS"
    msg := sprintf("El listener debe recibir HTTPS: %s", [resource.address])
}

deny contains msg if {
    some resource in resources
    resource.type == "aws_launch_template"
    not valid_metadata(resource.change.after)
    msg := sprintf("La plantilla de EC2 debe exigir IMDSv2: %s", [resource.address])
}

valid_metadata(launch_template) if {
    count(launch_template.metadata_options) == 1
    launch_template.metadata_options[0].http_tokens == "required"
}

deny contains msg if {
    some resource in resources
    resource.type == "aws_vpc_security_group_ingress_rule"
    rule := resource.change.after
    public_ingress(rule)
    protected_port_exposed(rule)
    msg := sprintf("La regla abre SSH, PostgreSQL o todo TCP a Internet: %s", [resource.address])
}

public_ingress(rule) if rule.cidr_ipv4 == "0.0.0.0/0"
public_ingress(rule) if rule.cidr_ipv6 == "::/0"

protected_port_exposed(rule) if rule.ip_protocol == "-1"

protected_port_exposed(rule) if {
    rule.ip_protocol in {"tcp", "6"}
    some port in {22, 5432}
    rule.from_port <= port
    rule.to_port >= port
}

deny contains msg if {
    some resource in resources
    resource.type == "aws_sqs_queue"
    not queue_encrypted(resource.change.after)
    msg := sprintf("La cola SQS debe cifrar los mensajes almacenados: %s", [resource.address])
}

queue_encrypted(queue) if queue.sqs_managed_sse_enabled == true
queue_encrypted(queue) if {
    key_id := object.get(queue, "kms_master_key_id", "")
    is_string(key_id)
    key_id != ""
}
