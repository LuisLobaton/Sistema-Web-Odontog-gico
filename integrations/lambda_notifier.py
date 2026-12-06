"""Consumidor de SQS para enviar notificaciones de citas por SES."""

import json
import os
import re
from datetime import datetime, timedelta, timezone

SUBJECTS = {
    "confirmation": "Cita odontológica confirmada",
    "reminder": "Recordatorio de cita odontológica",
    "rescheduled": "Cita odontológica reprogramada",
    "cancelled": "Cita odontológica cancelada",
}

PERU_TIME = timezone(timedelta(hours=-5))


def send_notification(body, ses, sender):
    recipient = body["email"]
    if not isinstance(recipient, str) or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", recipient):
        raise ValueError("Correo inválido.")
    appointment_id = body["appointment_id"]
    if type(appointment_id) is not int or appointment_id < 1:
        raise ValueError("Identificador inválido.")
    subject = SUBJECTS[body["event"]]
    appointment_time = datetime.fromisoformat(body["starts_at"])
    if appointment_time.tzinfo is None:
        raise ValueError("Fecha sin zona horaria.")
    if body["event"] == "reminder" and appointment_time <= datetime.now(timezone.utc):
        return
    start = appointment_time.astimezone(PERU_TIME).strftime("%d/%m/%Y %H:%M")
    message = f"{subject}. Cita n.º {appointment_id}, {start} (hora de Perú)."
    ses.send_email(
        Source=sender,
        Destination={"ToAddresses": [recipient]},
        Message={
            "Subject": {"Data": subject, "Charset": "UTF-8"},
            "Body": {"Text": {"Data": message, "Charset": "UTF-8"}},
        },
    )


def lambda_handler(event, context):
    import boto3

    ses = boto3.client("ses")
    sender = os.environ["SES_SENDER"]
    try:
        # Terraform entrega un mensaje por invocación para mantener el orden por cita.
        for record in event["Records"]:
            send_notification(json.loads(record["body"]), ses, sender)
    except Exception:
        raise RuntimeError("No se pudo procesar la notificación.") from None
