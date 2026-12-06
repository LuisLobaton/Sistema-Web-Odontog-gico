"""Disponibilidad y ciclo de vida de las citas."""

import time
from datetime import datetime, timezone
from http import HTTPStatus

from .db import transaction
from .queue import enqueue_appointment


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def positive_id(value):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise ValueError("El identificador debe ser un entero positivo.")
    return value


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Indica una fecha ISO 8601 con zona horaria.")
    date = datetime.fromisoformat(value)
    if date.tzinfo is None or not 1970 <= date.year <= 9998:
        raise ValueError("Indica una fecha ISO 8601 con zona horaria.")
    return int(date.timestamp())


def iso_date(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def serialize(row):
    result = dict(row)
    for field in ("starts_at", "ends_at", "delivered_at", "available_at"):
        if field in result:
            result[field] = iso_date(result[field])
    return result


def add_dentist(path, name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        raise ValueError("El nombre debe tener entre 1 y 100 caracteres.")
    with transaction(path) as db:
        dentist = db.execute(
            "INSERT INTO dentists (name) VALUES (?) RETURNING id", (name.strip(),),
        ).fetchone()
        dentist_id = dentist["id"]
    return {"id": dentist_id, "name": name.strip()}


def add_slot(path, body):
    dentist = positive_id(body.get("dentist_id"))
    start = timestamp(body.get("starts_at"))
    end = timestamp(body.get("ends_at"))
    with transaction(path) as db:
        if start <= time.time() or end <= start:
            raise ValueError("El horario debe comenzar en el futuro y terminar después del inicio.")
        if not db.execute("SELECT 1 FROM dentists WHERE id = ?", (dentist,)).fetchone():
            raise RequestError(HTTPStatus.NOT_FOUND, "Odontólogo no encontrado.")
        overlaps = db.execute(
            "SELECT 1 FROM slots WHERE dentist_id = ? AND starts_at < ? AND ends_at > ?",
            (dentist, end, start),
        ).fetchone()
        if overlaps:
            raise RequestError(HTTPStatus.CONFLICT, "El odontólogo ya tiene un horario que se cruza.")
        slot = db.execute(
            "INSERT INTO slots (dentist_id, starts_at, ends_at) VALUES (?, ?, ?) RETURNING id",
            (dentist, start, end),
        ).fetchone()
        slot_id = slot["id"]
    return serialize({"id": slot_id, "dentist_id": dentist, "starts_at": start, "ends_at": end})


APPOINTMENT_VIEW = """
    SELECT a.id, a.patient_id, a.slot_id, a.status, a.revision,
           s.dentist_id, s.starts_at, s.ends_at
    FROM appointments a JOIN slots s ON s.id = a.slot_id
"""


def available_slot(db, slot_id, patient_id, now, appointment_id=0):
    slot = db.execute("SELECT * FROM slots WHERE id = ?", (positive_id(slot_id),)).fetchone()
    if slot is None:
        raise RequestError(HTTPStatus.NOT_FOUND, "Horario no encontrado.")
    if slot["starts_at"] <= now:
        raise RequestError(HTTPStatus.CONFLICT, "El horario ya comenzó.")
    conflict = db.execute(
        """
        SELECT 1 FROM appointments a JOIN slots s ON s.id = a.slot_id
        WHERE a.status = 'booked' AND a.id <> ? AND
            (a.slot_id = ? OR (a.patient_id = ? AND s.starts_at < ? AND s.ends_at > ?))
        """,
        (appointment_id, slot_id, patient_id, slot["ends_at"], slot["starts_at"]),
    ).fetchone()
    if conflict:
        raise RequestError(HTTPStatus.CONFLICT, "El horario no está disponible para esta cita.")
    return slot


def book(path, user, slot_id):
    with transaction(path) as db:
        now = int(time.time())
        slot = available_slot(db, slot_id, user["id"], now)
        appointment = db.execute(
            "INSERT INTO appointments (patient_id, slot_id, status) VALUES (?, ?, 'booked') RETURNING id",
            (user["id"], slot_id),
        ).fetchone()
        appointment_id = appointment["id"]
        enqueue_appointment(db, appointment_id, 1, "confirmation", slot["starts_at"], now)
        return serialize(db.execute(APPOINTMENT_VIEW + " WHERE a.id = ?", (appointment_id,)).fetchone())


def change(path, user, appointment_id, action, slot_id=None):
    with transaction(path) as db:
        now = int(time.time())
        appointment = db.execute(APPOINTMENT_VIEW + " WHERE a.id = ?", (appointment_id,)).fetchone()
        if appointment is None or (user["role"] != "admin" and appointment["patient_id"] != user["id"]):
            raise RequestError(HTTPStatus.NOT_FOUND, "Cita no encontrada.")
        if action == "cancel" and appointment["status"] == "cancelled":
            return serialize(appointment)
        if appointment["status"] != "booked" or appointment["starts_at"] <= now:
            raise RequestError(HTTPStatus.CONFLICT, "La cita ya no admite cambios.")
        revision = appointment["revision"] + 1
        if action == "cancel":
            slot_id = appointment["slot_id"]
            start = appointment["starts_at"]
            status, event = "cancelled", "cancelled"
        else:
            positive_id(slot_id)
            if slot_id == appointment["slot_id"]:
                return serialize(appointment)
            slot = available_slot(db, slot_id, appointment["patient_id"], now, appointment_id)
            start = slot["starts_at"]
            status, event = "booked", "rescheduled"

        db.execute(
            "UPDATE appointments SET slot_id = ?, status = ?, revision = ? WHERE id = ?",
            (slot_id, status, revision, appointment_id),
        )
        enqueue_appointment(db, appointment_id, revision, event, start, now)
        return serialize(db.execute(APPOINTMENT_VIEW + " WHERE a.id = ?", (appointment_id,)).fetchone())
