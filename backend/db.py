"""Persistencia local del sistema de citas."""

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
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('patient', 'admin'))
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
CREATE TABLE IF NOT EXISTS dentists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS slots (
    id INTEGER PRIMARY KEY,
    dentist_id INTEGER NOT NULL REFERENCES dentists(id),
    starts_at INTEGER NOT NULL,
    ends_at INTEGER NOT NULL CHECK (ends_at > starts_at)
);
CREATE INDEX IF NOT EXISTS slots_schedule ON slots(dentist_id, starts_at);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY,
    patient_id INTEGER NOT NULL REFERENCES users(id),
    slot_id INTEGER NOT NULL REFERENCES slots(id),
    status TEXT NOT NULL CHECK (status IN ('booked', 'cancelled')),
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS one_booking_per_slot
    ON appointments(slot_id) WHERE status = 'booked';
CREATE INDEX IF NOT EXISTS appointments_patient ON appointments(patient_id);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
    revision INTEGER NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('confirmation', 'reminder', 'rescheduled', 'cancelled')),
    state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'done', 'failed', 'superseded')),
    available_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    UNIQUE (appointment_id, revision, event)
);
CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(state, available_at, id);
CREATE TABLE IF NOT EXISTS deliveries (
    job_id INTEGER PRIMARY KEY REFERENCES jobs(id),
    starts_at INTEGER NOT NULL,
    delivered_at INTEGER NOT NULL
);
"""


def database_path():
    return Path(os.environ.get("ODONTO_DB", ".local/odontologia.sqlite3")).resolve()


@contextmanager
def connection(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


@contextmanager
def transaction(path):
    with connection(path) as db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with connection(path) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(SCHEMA)
        db.execute(
            "INSERT INTO installations (singleton, id) VALUES (1, ?) ON CONFLICT(singleton) DO NOTHING",
            (uuid.uuid4().hex,),
        )
