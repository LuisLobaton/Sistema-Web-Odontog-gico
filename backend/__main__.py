"""Comandos de arranque para VS Code y terminal."""

import argparse
import getpass
import logging
import sqlite3
import time

from .api import ApiServer
from .auth import add_user
from .db import database_path, initialize
from .queue import process_one


def run_worker(path, once):
    while True:
        try:
            result = process_one(path)
        except sqlite3.OperationalError:
            logging.exception("Cola temporalmente no disponible.")
            if once:
                raise
            time.sleep(1)
            continue
        if result:
            logging.info("Trabajo %s: %s", *result)
        if once:
            return
        if result is None:
            time.sleep(1)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", default=8000, type=int)
    worker = commands.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    admin = commands.add_parser("create-admin")
    admin.add_argument("email")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = database_path()
    initialize(path)
    try:
        if args.command == "create-admin":
            password = getpass.getpass("Contraseña del administrador: ")
            if password != getpass.getpass("Confirma la contraseña: "):
                parser.error("Las contraseñas no coinciden.")
            try:
                add_user(path, args.email, password, "admin")
            except ValueError as exc:
                parser.error(str(exc))
            except sqlite3.IntegrityError:
                parser.error("El correo ya está registrado.")
            print("Administrador creado.")
        elif args.command == "serve":
            with ApiServer(("127.0.0.1", args.port), path) as server:
                logging.info("API local en http://127.0.0.1:%s", server.server_port)
                server.serve_forever()
        else:
            run_worker(path, args.once)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
