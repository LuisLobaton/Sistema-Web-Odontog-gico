"""Adaptador opcional para publicar los eventos del trabajador en SQS FIFO."""

import json

from .appointments import iso_date
from .queue import HANDLERS


def sqs_handlers(client, queue_url):
    def publish(db, job, now):
        identity = db.execute("SELECT id FROM installations").fetchone()["id"]
        patient = db.execute(
            """
            SELECT u.email FROM appointments a JOIN users u ON u.id = a.patient_id
            WHERE a.id = ?
            """,
            (job["appointment_id"],),
        ).fetchone()
        client.send_message(
            QueueUrl=queue_url,
            MessageGroupId=f"{identity}:{job['appointment_id']}",
            MessageDeduplicationId=f"{identity}:{job['id']}",
            MessageBody=json.dumps(
                {
                    "appointment_id": job["appointment_id"],
                    "event": job["event"],
                    "starts_at": iso_date(job["starts_at"]),
                    "email": patient["email"],
                }
            ),
        )

    return dict.fromkeys(HANDLERS, publish)
