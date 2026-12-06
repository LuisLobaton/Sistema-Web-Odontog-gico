"""Comandos de arranque para VS Code y terminal."""

import argparse
import getpass
import logging
import os
import time

from .api import ApiServer, MAX_JSON_BYTES, wsgi_api
from .auth import add_user
from .cloud_queue import sqs_handlers
from .db import DatabaseError, DatabaseUnavailable, configured_database, initialize
from .queue import process_one


def run_worker(path, once, handlers=None):
    while True:
        try:
            result = process_one(path, handlers=handlers)
        except DatabaseUnavailable:
            logging.warning("Cola temporalmente no disponible.")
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


def run_api(args, database):
    if args.server == "waitress":
        from waitress import serve

        serve(
            wsgi_api(database), host=args.host, port=args.port,
            threads=8, channel_timeout=30,
            max_request_body_size=MAX_JSON_BYTES * 2,
            max_request_header_size=16384, expose_tracebacks=False,
        )
    else:
        with ApiServer((args.host, args.port), database) as server:
            logging.info("API en http://%s:%s", server.server_name, server.server_port)
            server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", default=8000, type=int)
    serve.add_argument("--host", default="127.0.0.1", help="Interfaz de escucha de la API.")
    serve.add_argument("--server", choices=("local", "waitress"), default="local")
    worker = commands.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    worker.add_argument("--sqs", action="store_true", help="Publica mediante una cola AWS configurada.")
    admin = commands.add_parser("create-admin")
    admin.add_argument("email")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = configured_database()
    try:
        initialize(path)
        if args.command == "create-admin":
            password = getpass.getpass("Contraseña del administrador: ")
            if password != getpass.getpass("Confirma la contraseña: "):
                parser.error("Las contraseñas no coinciden.")
            try:
                add_user(path, args.email, password, "admin")
            except ValueError as exc:
                parser.error(str(exc))
            print("Administrador creado.")
        elif args.command == "serve":
            try:
                run_api(args, path)
            except ImportError as exc:
                if exc.name != "waitress":
                    raise
                parser.exit(1, "Instala requirements-runtime.txt para usar Waitress.\n")
        else:
            handlers = None
            if args.sqs:
                url = os.environ.get("ODONTO_QUEUE_URL")
                if not url:
                    parser.error("Configura ODONTO_QUEUE_URL para usar --sqs.")
                try:
                    import boto3
                    from botocore.config import Config
                except ImportError:
                    parser.error("Instala boto3 para usar --sqs.")
                client = boto3.client(
                    "sqs", config=Config(connect_timeout=2, read_timeout=2, retries={"total_max_attempts": 1})
                )
                handlers = sqs_handlers(client, url)
            run_worker(path, args.once, handlers)
    except DatabaseError as exc:
        parser.exit(1, f"{exc}\n")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
