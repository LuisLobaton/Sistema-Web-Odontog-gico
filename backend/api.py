"""Rutas de la API y adaptadores HTTP para desarrollo y WSGI."""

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


MAX_JSON_BYTES = 8192


def json_response(data):
    payload = json.dumps(data, ensure_ascii=False).encode()
    return payload, [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(payload))),
        ("Cache-Control", "no-store"),
    ]


class ApiRequest:
    def __init__(self, database, method, path, headers, body_stream):
        self.database = database
        self.method = method
        self.path = path
        self.headers = headers
        self.body_stream = body_stream

    def read_json(self):
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise RequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Usa application/json.")
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_JSON_BYTES:
            raise RequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "El cuerpo supera 8 KiB.")
        if length <= 0:
            raise ValueError("Envía un objeto JSON.")
        body = json.loads(self.body_stream.read(length))
        if not isinstance(body, dict):
            raise ValueError("Envía un objeto JSON.")
        return body

    def identity(self):
        header = self.headers.get("Authorization", "")
        match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", header, re.IGNORECASE)
        if match:
            with connection(self.database) as db:
                user = db.execute(
                    """SELECT users.id, users.role FROM sessions
                       JOIN users ON users.id = sessions.user_id
                       WHERE token_hash = ? AND expires_at > ?""",
                    (token_hash(match[1]), int(time.time())),
                ).fetchone()
            if user:
                return user
        raise RequestError(HTTPStatus.UNAUTHORIZED, "Inicia sesión primero.")

    def handle(self):
        if self.method not in {"GET", "POST"}:
            return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Método no permitido."}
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
        return status, data

    def dispatch(self):
        path = self.path
        method = self.method
        db_path = self.database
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
        with connection(self.database) as db:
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

    def handle_api(self):
        request = ApiRequest(self.server.db_path, self.command, urlsplit(self.path).path, self.headers, self.rfile)
        status, data = request.handle()
        payload, headers = json_response(data)
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    do_GET = handle_api
    do_POST = handle_api


def wsgi_api(database):
    def application(environ, start_response):
        headers = {
            "Content-Type": environ.get("CONTENT_TYPE", ""),
            "Content-Length": environ.get("CONTENT_LENGTH") or "0",
            "Authorization": environ.get("HTTP_AUTHORIZATION", ""),
        }
        method = environ["REQUEST_METHOD"]
        request = ApiRequest(database, method, environ["PATH_INFO"], headers, environ["wsgi.input"])
        status, data = request.handle()
        logging.info("HTTP %s %s", method, status.value)
        payload, response_headers = json_response(data)
        start_response(f"{status.value} {status.phrase}", response_headers)
        return [payload]

    return application
