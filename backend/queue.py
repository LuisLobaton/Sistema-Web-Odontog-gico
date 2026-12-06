"""Cola transaccional y funciones activadas por eventos de cita."""

import time

from .db import transaction

MAX_ATTEMPTS = 3
REMINDER_LEAD = 24 * 3600


def enqueue_appointment(db, appointment_id, revision, event, starts_at, now):
    db.execute(
        "UPDATE jobs SET state = 'superseded' WHERE appointment_id = ? AND state = 'pending'",
        (appointment_id,),
    )
    jobs = [(appointment_id, revision, event, now)]
    if event != "cancelled" and starts_at - REMINDER_LEAD > now:
        jobs.append((appointment_id, revision, "reminder", starts_at - REMINDER_LEAD))
    db.executemany(
        "INSERT INTO jobs (appointment_id, revision, event, available_at) VALUES (?, ?, ?, ?)",
        jobs,
    )


def deliver_notification(db, job, now):
    """Registra una notificación en el buzón local."""
    db.execute(
        """INSERT INTO deliveries (job_id, starts_at, delivered_at) VALUES (?, ?, ?)
           ON CONFLICT(job_id) DO NOTHING""",
        (job["id"], job["starts_at"], now),
    )


HANDLERS = {
    "confirmation": deliver_notification,
    "reminder": deliver_notification,
    "rescheduled": deliver_notification,
    "cancelled": deliver_notification,
}


def process_one(path, now=None, handlers=None):
    """Procesa un evento listo. Devuelve su ID y estado, o None si la cola está vacía."""
    now = int(time.time()) if now is None else now
    handlers = HANDLERS if handlers is None else handlers
    with transaction(path) as db:
        job = db.execute(
            """
            SELECT jobs.*, slots.starts_at
            FROM jobs
            JOIN appointments ON appointments.id = jobs.appointment_id
            JOIN slots ON slots.id = appointments.slot_id
            WHERE jobs.state = 'pending' AND jobs.available_at <= ?
            ORDER BY jobs.available_at, jobs.id LIMIT 1
            """,
            (now,),
        ).fetchone()
        if job is None:
            return None

        if job["event"] == "reminder" and job["starts_at"] <= now:
            db.execute("UPDATE jobs SET state = 'superseded' WHERE id = ?", (job["id"],))
            return job["id"], "superseded"

        attempts = job["attempts"] + 1
        db.execute("SAVEPOINT delivery")
        try:
            handlers[job["event"]](db, job, now)
        except Exception as exc:
            db.execute("ROLLBACK TO delivery")
            state = "failed" if attempts >= MAX_ATTEMPTS else "pending"
            db.execute(
                """UPDATE jobs SET state = ?, attempts = ?, last_error = ?, available_at = ?
                   WHERE id = ?""",
                (state, attempts, type(exc).__name__, now + 15 * 2 ** (attempts - 1), job["id"]),
            )
        else:
            state = "done"
            db.execute(
                "UPDATE jobs SET state = ?, attempts = ?, last_error = NULL WHERE id = ?",
                (state, attempts, job["id"]),
            )
        finally:
            db.execute("RELEASE delivery")
        return job["id"], state
