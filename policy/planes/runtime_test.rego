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

gateway_plan(internal) := {
    "resource_changes": [
        object.union(plan_resource("aws_lb_listener", {"protocol": "HTTP", "port": 80}), {
            "address": "aws_lb_listener.api_https",
        }),
        object.union(plan_resource("aws_lb", {"internal": internal}), {"address": "aws_lb.api"}),
        object.union(plan_resource("aws_api_gateway_integration", {"connection_type": "VPC_LINK"}), {
            "address": "aws_api_gateway_integration.alb[0]",
        }),
        object.union(plan_resource("aws_vpc_security_group_ingress_rule", {
            "ip_protocol": "tcp", "from_port": 80, "to_port": 80, "referenced_security_group_id": "sg-demo",
        }), {"address": "aws_vpc_security_group_ingress_rule.edge_from_gateway[0]"}),
    ],
}

test_acepta_http_interno_detras_de_gateway if {
    violations := deny with input as gateway_plan(true)
    count(violations) == 0
}

test_rechaza_http_en_balanceador_publico_detras_de_gateway if {
    violations := deny with input as gateway_plan(false)
    count(violations) == 1
}
