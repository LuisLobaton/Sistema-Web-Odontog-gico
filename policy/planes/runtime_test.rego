package runtime

import rego.v1

plan_resource(kind, config) := {
    "address": sprintf("%s.control", [kind]),
    "mode": "managed",
    "type": kind,
    "change": {"after": config},
}

test_acepta_configuracion_del_entorno if {
    config := {
        "resource_changes": [
            plan_resource("aws_db_instance", {
                "publicly_accessible": false, "storage_encrypted": true, "backup_retention_period": 7,
            }),
            plan_resource("aws_lb_listener", {"protocol": "HTTPS"}),
            plan_resource("aws_launch_template", {"metadata_options": [{"http_tokens": "required"}]}),
            plan_resource("aws_sqs_queue", {"sqs_managed_sse_enabled": true}),
            plan_resource("aws_vpc_security_group_ingress_rule", {
                "cidr_ipv4": "203.0.113.24/32", "ip_protocol": "tcp", "from_port": 443, "to_port": 443,
            }),
        ],
    }
    violations := deny with input as config
    count(violations) == 0
}

test_rechaza_configuracion_insegura if {
    config := {
        "resource_changes": [
            plan_resource("aws_db_instance", {
                "publicly_accessible": true, "storage_encrypted": false, "backup_retention_period": 0,
            }),
            plan_resource("aws_lb_listener", {"protocol": "HTTP"}),
            plan_resource("aws_launch_template", {"metadata_options": [{"http_tokens": "optional"}]}),
            plan_resource("aws_sqs_queue", {"sqs_managed_sse_enabled": false}),
            plan_resource("aws_vpc_security_group_ingress_rule", {
                "cidr_ipv6": "::/0", "ip_protocol": "tcp", "from_port": 5432, "to_port": 5432,
            }),
        ],
    }
    violations := deny with input as config
    count(violations) == 5
}
