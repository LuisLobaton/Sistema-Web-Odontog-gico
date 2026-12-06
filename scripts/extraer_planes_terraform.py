"""Extrae las propuestas de recursos de terraform test -json -verbose."""

import argparse
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("events", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)

    plan_names = set()
    with args.events.open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if event.get("type") != "test_plan":
                continue
            name = event["@testrun"]
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or name in plan_names:
                parser.error("El informe contiene un nombre de prueba inválido o repetido.")
            changes = event["test_plan"]["resource_changes"]
            if not isinstance(changes, list) or not changes:
                parser.error(f"El plan {name} no contiene recursos.")
            output = args.destination / f"{name}.json"
            output.write_text(json.dumps({"resource_changes": changes}), encoding="utf-8")
            plan_names.add(name)
    if not plan_names:
        parser.error("Terraform no produjo planes simulados.")
    print(f"{len(plan_names)} planes simulados preparados para probar las políticas.")


if __name__ == "__main__":
    main()
