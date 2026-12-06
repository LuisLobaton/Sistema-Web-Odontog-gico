"""Persistencia SQLite y PostgreSQL para el sistema de citas."""

import os
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS installations (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id {identity},
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('patient', 'admin'))
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    expires_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
CREATE TABLE IF NOT EXISTS dentists (
    id {identity},
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS slots (
    id {identity},
    dentist_id BIGINT NOT NULL REFERENCES dentists(id),
    starts_at BIGINT NOT NULL,
    ends_at BIGINT NOT NULL CHECK (ends_at > starts_at)
);
CREATE INDEX IF NOT EXISTS slots_schedule ON slots(dentist_id, starts_at);
CREATE TABLE IF NOT EXISTS appointments (
    id {identity},
    patient_id BIGINT NOT NULL REFERENCES users(id),
    slot_id BIGINT NOT NULL REFERENCES slots(id),
    status TEXT NOT NULL CHECK (status IN ('booked', 'cancelled')),
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS one_booking_per_slot
    ON appointments(slot_id) WHERE status = 'booked';
CREATE INDEX IF NOT EXISTS appointments_patient ON appointments(patient_id);
CREATE TABLE IF NOT EXISTS jobs (
    id {identity},
    appointment_id BIGINT NOT NULL REFERENCES appointments(id),
    revision INTEGER NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('confirmation', 'reminder', 'rescheduled', 'cancelled')),
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'done', 'failed', 'superseded')),
    available_at BIGINT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    UNIQUE (appointment_id, revision, event)
);
CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(state, available_at, id);
CREATE TABLE IF NOT EXISTS deliveries (
    job_id {primary_key} REFERENCES jobs(id),
    starts_at BIGINT NOT NULL,
    delivered_at BIGINT NOT NULL
);
"""


class DatabaseError(Exception):
    """Falló una operación de almacenamiento."""


class DatabaseUnavailable(DatabaseError):
    """No se pudo abrir una conexión o adquirir un bloqueo."""


class PostgresConnection:
    """Adapta los marcadores de las consultas SQL internas al driver de PostgreSQL."""

    def __init__(self, db):
        self.db = db

    def execute(self, query, params=()):
        return self.db.execute(query.replace("?", "%s"), params or None)

    def executemany(self, query, params):
        with self.db.cursor() as cursor:
            cursor.executemany(query.replace("?", "%s"), params)


def configured_database():
    url = os.environ.get("ODONTO_DATABASE_URL")
    if url:
        return url
    return Path(os.environ.get("ODONTO_DB", ".local/odontologia.sqlite3")).resolve()


@contextmanager
def sqlite_connection(path):
    try:
        db = sqlite3.connect(path, timeout=5)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()
    except sqlite3.OperationalError as exc:
        raise DatabaseUnavailable("SQLite no está disponible.") from exc
    except sqlite3.Error as exc:
        raise DatabaseError("Falló una operación de SQLite.") from exc


@contextmanager
def postgres_connection(dsn):
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise DatabaseUnavailable("Instala requirements-postgres.txt para usar PostgreSQL.") from exc

    try:
        with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as db:
            yield PostgresConnection(db)
    except psycopg.OperationalError as exc:
        raise DatabaseUnavailable("PostgreSQL no está disponible.") from exc
    except psycopg.Error as exc:
        raise DatabaseError("Falló una operación de PostgreSQL.") from exc


def connection(target):
    if isinstance(target, Path):
        return sqlite_connection(target)
    return postgres_connection(target)


@contextmanager
def transaction(target):
    with connection(target) as db:
        if isinstance(target, Path):
            db.execute("BEGIN IMMEDIATE")
        else:
            db.execute("SET LOCAL lock_timeout = '5s'")
            # Equivalente transaccional a BEGIN IMMEDIATE entre API y trabajadores.
            db.execute("SELECT pg_advisory_xact_lock(?)", (841614337,))
        yield db


def register_installation(db):
    db.execute(
        "INSERT INTO installations (singleton, id) VALUES (1, ?) ON CONFLICT(singleton) DO NOTHING",
        (uuid.uuid4().hex,),
    )


def initialize(target):
    if isinstance(target, Path):
        target.parent.mkdir(parents=True, exist_ok=True)
        with sqlite_connection(target) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA.format(identity="INTEGER PRIMARY KEY", primary_key="INTEGER PRIMARY KEY"))
            register_installation(db)
    else:
        with transaction(target) as db:
            schema = SCHEMA.format(identity="BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
                                   primary_key="BIGINT PRIMARY KEY")
            db.execute(schema)
            register_installation(db)
