"""Verifica respaldo y restauración con dos bases temporales y datos ficticios."""

import os
import subprocess
import tempfile
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from backend.appointments import add_dentist, add_slot, book, iso_date
from backend.auth import add_user
from backend.db import connection, initialize
from backend.queue import process_one


def temporary_database(admin, role, cleanup):
    name = f"odonto_restore_{role}_{uuid.uuid4().hex}"
    identifier = sql.Identifier(name)
    admin.execute(sql.SQL("CREATE DATABASE {}").format(identifier))
    cleanup.callback(admin.execute, sql.SQL("DROP DATABASE {}").format(identifier))
    return name


def run_tools(dsn, source, restored, backup):
    options = conninfo_to_dict(dsn)
    env = os.environ.copy()
    for parameter, variable in {
        "host": "PGHOST",
        "hostaddr": "PGHOSTADDR",
        "port": "PGPORT",
        "user": "PGUSER",
        "password": "PGPASSWORD",
        "sslmode": "PGSSLMODE",
        "sslrootcert": "PGSSLROOTCERT",
    }.items():
        if parameter in options:
            env[variable] = options[parameter]
    subprocess.run(
        ["pg_dump", "--no-password", "--format=custom", "--file", str(backup), "--dbname", source],
        env=env, check=True, timeout=90,
    )
    subprocess.run(
        ["pg_restore", "--no-password", "--no-owner", "--no-privileges", "--exit-on-error",
         "--dbname", restored, str(backup)],
        env=env, check=True, timeout=90,
    )


def populate(dsn):
    initialize(dsn)
    patient = add_user(dsn, "respaldo@example.test", "sample-restore-password", "patient")
    dentist = add_dentist(dsn, "Odontólogo de prueba")
    start = int(time.time()) + 3 * 86400
    slot = add_slot(
        dsn, {"dentist_id": dentist["id"], "starts_at": iso_date(start), "ends_at": iso_date(start + 1800)},
    )
    return book(dsn, patient, slot["id"])["id"]


def verify_restore(dsn, appointment_id):
    with connection(dsn) as db:
        appointment = db.execute(
            "SELECT status FROM appointments WHERE id = ?", (appointment_id,),
        ).fetchone()
        jobs = db.execute(
            "SELECT event, state FROM jobs WHERE appointment_id = ? ORDER BY id", (appointment_id,),
        ).fetchall()
    if not appointment or appointment["status"] != "booked":
        raise RuntimeError("El respaldo no recuperó la cita.")
    if [(job["event"], job["state"]) for job in jobs] != [
        ("confirmation", "pending"), ("reminder", "pending"),
    ]:
        raise RuntimeError("El respaldo no recuperó la cola.")
    result = process_one(dsn)
    if result is None or result[1] != "done":
        raise RuntimeError("El trabajador no pudo consumir la cola restaurada.")


def main():
    dsn = os.environ.get("ODONTO_TEST_POSTGRES")
    if not dsn:
        raise SystemExit("Configura ODONTO_TEST_POSTGRES con una instancia de pruebas.")
    with psycopg.connect(dsn, autocommit=True) as admin, ExitStack() as cleanup:
        source = temporary_database(admin, "source", cleanup)
        restored = temporary_database(admin, "target", cleanup)
        appointment_id = populate(make_conninfo(dsn, dbname=source))
        with tempfile.TemporaryDirectory() as directory:
            run_tools(dsn, source, restored, Path(directory) / "agenda.dump")
        verify_restore(make_conninfo(dsn, dbname=restored), appointment_id)
    print("Restauración verificada: cita y cola recuperadas.")


if __name__ == "__main__":
    main()
