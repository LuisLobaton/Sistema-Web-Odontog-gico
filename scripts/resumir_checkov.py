"""Comprueba el XML de Checkov y presenta el estado de sus controles."""

import argparse
from pathlib import Path
from xml.etree import ElementTree


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    root = ElementTree.parse(args.report).getroot()
    tests = list(root.iter("testcase"))
    if not tests:
        parser.error("Checkov no produjo controles.")
    failed = sum(test.find("failure") is not None for test in tests)
    skipped = sum(test.find("skipped") is not None for test in tests)
    errors = sum(test.find("error") is not None for test in tests)
    print("### Checkov · Terraform")
    print(f"{len(tests)} controles, {len(tests) - failed - skipped - errors} aprobados, "
          f"{failed} hallazgos, {skipped} omitidos y {errors} errores.")
    if failed:
        print("Los hallazgos se registraron en el artefacto JUnit para revisión.")
    if errors:
        parser.exit(1, "El escaneo reportó errores de ejecución.\n")


if __name__ == "__main__":
    main()
