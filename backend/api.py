"""API HTTP para ejecutar en loopback durante el desarrollo."""

import json
import logging
import re
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .appointments import (
    APPOINTMENT_VIEW, RequestError, add_dentist, add_slot, book, change, positive_id, serialize,
)
from .auth import DuplicateEmailError, add_user, normalize_email, start_session, token_hash
from .db import DatabaseError, connection


class ApiServer(ThreadingHTTPServer):
    request_queue_size = 512

    def __init__(self, address, path):
        self.db_path = path
        super().__init__(address, ApiHandler)


class ApiHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_request(self, code="-", size="-"):
        logging.info("HTTP %s %s", self.command, code)

    def send_json(self, status, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Usa application/json.")
        length = int(self.headers.get("Content-Length", "0"))
        if length > 8192:
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "El cuerpo supera 8 KiB.")
        if length <= 0:
            raise ValueError("Envía un objeto JSON.")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Envía un objeto JSON.")
        return body

    def identity(self):
        header = self.headers.get("Authorization", "")
        match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", header, re.IGNORECASE)
        if match:
            with connection(self.server.db_path) as db:
                user = db.execute(
                    """SELECT users.id, users.role FROM sessions
                       JOIN users ON users.id = sessions.user_id
                       WHERE token_hash = ? AND expires_at > ?""",
                    (token_hash(match[1]), int(time.time())),
                ).fetchone()
            if user:
                return user
        raise RequestError(HTTPStatus.UNAUTHORIZED, "Inicia sesión primero.")

    def handle_api(self):
        try:
            status, data = self.dispatch()
        except RequestError as exc:
            status, data = exc.status, {"error": str(exc)}
        except (UnicodeError, json.JSONDecodeError):
            status, data = HTTPStatus.BAD_REQUEST, {"error": "JSON inválido."}
        except ValueError as exc:
            status, data = HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        except DatabaseError as exc:
            logging.error("Falló una operación de base de datos (%s).", type(exc).__name__)
            status, data = HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Base de datos no disponible."}
        self.send_json(status, data)

    do_GET = handle_api
    do_POST = handle_api

    def dispatch(self):
        path = urlsplit(self.path).path
        method = self.command
        db_path = self.server.db_path
        if method == "GET" and path == "/health":
            with connection(db_path) as db:
                db.execute("SELECT 1 FROM jobs LIMIT 1").fetchone()
            return HTTPStatus.OK, {"status": "ok"}
        if method == "POST" and path == "/patients":
            body = self.read_json()
            try:
                user = add_user(db_path, body.get("email"), body.get("password"), "patient")
            except DuplicateEmailError as exc:
                raise RequestError(HTTPStatus.CONFLICT, "El correo ya está registrado.") from exc
            return HTTPStatus.CREATED, user
        if method == "POST" and path == "/sessions":
            body = self.read_json()
            email = normalize_email(body.get("email"))
            with connection(db_path) as db:
                user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            token = start_session(db_path, user, body.get("password"))
            if not token:
                raise RequestError(HTTPStatus.UNAUTHORIZED, "Credenciales inválidas.")
            return HTTPStatus.OK, {"token": token, "role": user["role"]}

        user = self.identity()
        if method == "GET":
            return self.read_resource(path, user)
        if path in ("/dentists", "/slots"):
            if user["role"] != "admin":
                raise RequestError(HTTPStatus.FORBIDDEN, "Se requiere el rol administrativo.")
            body = self.read_json()
            resource = add_dentist(db_path, body.get("name")) if path == "/dentists" else add_slot(db_path, body)
            return HTTPStatus.CREATED, resource
        if path == "/appointments":
            if user["role"] != "patient":
                raise RequestError(HTTPStatus.FORBIDDEN, "La reserva la realiza un paciente.")
            return HTTPStatus.CREATED, book(db_path, user, self.read_json().get("slot_id"))
        match = re.fullmatch(r"/appointments/([0-9]{1,19})/(cancel|reschedule)", path)
        if match:
            appointment_id = positive_id(int(match[1]))
            slot_id = self.read_json().get("slot_id") if match[2] == "reschedule" else None
            return HTTPStatus.OK, change(db_path, user, appointment_id, match[2], slot_id)
        raise RequestError(HTTPStatus.NOT_FOUND, "Ruta no encontrada.")

    def read_resource(self, path, user):
        with connection(self.server.db_path) as db:
            if path == "/dentists":
                rows = db.execute("SELECT id, name FROM dentists ORDER BY id")
            elif path == "/slots":
                rows = db.execute(
                    """SELECT s.* FROM slots s WHERE s.starts_at > ? AND NOT EXISTS (
                        SELECT 1 FROM appointments a WHERE a.slot_id = s.id AND a.status = 'booked'
                    ) ORDER BY s.starts_at, s.id""",
                    (int(time.time()),),
                )
            elif path == "/appointments":
                if user["role"] == "admin":
                    rows = db.execute(APPOINTMENT_VIEW + " ORDER BY s.starts_at, a.id")
                else:
                    rows = db.execute(APPOINTMENT_VIEW + " WHERE patient_id = ? ORDER BY s.starts_at", (user["id"],))
            elif path == "/notifications":
                rows = db.execute(
                    """
                    SELECT j.appointment_id, j.event, d.starts_at, d.delivered_at
                    FROM deliveries d JOIN jobs j ON j.id = d.job_id
                    JOIN appointments a ON a.id = j.appointment_id
                    WHERE a.patient_id = ? ORDER BY d.delivered_at, d.job_id
                    """,
                    (user["id"],),
                )
            elif path == "/queue" and user["role"] == "admin":
                rows = db.execute(
                    "SELECT id, appointment_id, event, state, attempts, available_at, last_error FROM jobs ORDER BY id"
                )
            else:
                raise RequestError(HTTPStatus.NOT_FOUND, "Ruta no encontrada.")
            return HTTPStatus.OK, [serialize(row) for row in rows]
