import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api import ApiServer, wsgi_api
from backend.auth import add_user
from backend.cloud_queue import sqs_handlers
from backend.db import connection, initialize
from backend.queue import deliver_notification, process_one
from integrations.lambda_notifier import lambda_handler


class BackendTest(unittest.TestCase):
    def setUp(self):
        self.path = self.temporary_database()
        initialize(self.path)
        self.base = f"http://127.0.0.1:{self.start_http_server()}"
        self.password = "sample-password-for-tests"
        add_user(self.path, "admin@example.test", self.password, "admin")
        self.admin = self.login("admin@example.test")
        self.patient = self.create_patient("patient@example.test")
        self.other_patient = self.create_patient("other@example.test")
        self.start = int(time.time()) + 3 * 86400
        self.dentist = self.request("/dentists", {"name": "Dentista ficticio"}, self.admin)[1]["id"]

    def temporary_database(self):
        dsn = os.environ.get("ODONTO_TEST_POSTGRES")
        if not dsn:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            return Path(directory.name) / "test.sqlite3"

        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo

        name = f"test_odonto_{uuid.uuid4().hex}"
        schema = sql.Identifier(name)
        with psycopg.connect(dsn) as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))

        def drop_schema():
            with psycopg.connect(dsn) as db:
                db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

        self.addCleanup(drop_schema)
        return make_conninfo(dsn, options=f"-csearch_path={name}")

    def start_http_server(self):
        if os.environ.get("ODONTO_TEST_HTTP") == "waitress":
            from waitress import create_server

            server = create_server(wsgi_api(self.path), host="127.0.0.1", port=0, asyncore_loop_timeout=0.1)
            thread = Thread(target=server.run, daemon=True)
            thread.start()

            def stop_waitress():
                server.close()
                thread.join(timeout=3)
                server.task_dispatcher.shutdown()

            self.addCleanup(stop_waitress)
            return server.effective_port

        server = ApiServer(("127.0.0.1", 0), self.path)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop_local():
            server.shutdown()
            server.server_close()
            thread.join()

        self.addCleanup(stop_local)
        return server.server_port

    def request(self, path, body=None, token=None, method=None):
        headers = {"Content-Type": "application/json"} if body is not None else {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = json.dumps(body).encode() if body is not None else None
        request = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=10) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    def login(self, email):
        status, body = self.request("/sessions", {"email": email, "password": self.password})
        self.assertEqual(status, 200)
        return body["token"]

    def create_patient(self, email):
        status, _ = self.request("/patients", {"email": email, "password": self.password, "role": "admin"})
        self.assertEqual(status, 201)
        return self.login(email)

    def create_slot(self, offset=0):
        starts = datetime.fromtimestamp(self.start + offset, timezone.utc).isoformat()
        ends = datetime.fromtimestamp(self.start + offset + 1800, timezone.utc).isoformat()
        status, body = self.request(
            "/slots", {"dentist_id": self.dentist, "starts_at": starts, "ends_at": ends}, self.admin
        )
        self.assertEqual(status, 201)
        return body["id"]

    def book(self, slot):
        status, body = self.request("/appointments", {"slot_id": slot}, self.patient)
        self.assertEqual(status, 201)
        return body["id"]

    def test_permissions_conflicts_and_lifecycle(self):
        self.assertEqual(self.request("/health")[0], 200)
        self.assertEqual(self.request("/appointments")[0], 401)
        self.assertEqual(self.request("/dentists", {"name": "Otro"}, self.patient)[0], 403)
        first, second = self.create_slot(), self.create_slot(3600)
        appointment = self.book(first)
        self.assertEqual(self.request("/appointments", {"slot_id": first}, self.other_patient)[0], 409)
        self.assertEqual(self.request("/appointments", token=self.other_patient), (200, []))
        self.assertEqual(
            self.request(f"/appointments/{appointment}/cancel", token=self.other_patient, method="POST")[0],
            404,
        )
        self.assertEqual(process_one(self.path)[1], "done")
        status, body = self.request(f"/appointments/{appointment}/reschedule", {"slot_id": second}, self.patient)
        self.assertEqual((status, body["slot_id"]), (200, second))
        self.assertEqual(process_one(self.path)[1], "done")
        status, body = self.request(f"/appointments/{appointment}/cancel", token=self.patient, method="POST")
        self.assertEqual((status, body["status"]), (200, "cancelled"))
        self.assertEqual(process_one(self.path)[1], "done")
        self.assertIsNone(process_one(self.path, now=self.start))
        _, deliveries = self.request("/notifications", token=self.patient)
        self.assertEqual([item["event"] for item in deliveries], ["confirmation", "rescheduled", "cancelled"])
        self.assertNotEqual(deliveries[0]["starts_at"], deliveries[1]["starts_at"])
        self.assertEqual(self.request("/notifications", token=self.other_patient), (200, []))
        _, slots = self.request("/slots", token=self.patient)
        self.assertEqual([slot["id"] for slot in slots], [first, second])

    def test_duplicate_patient_returns_conflict(self):
        status, _ = self.request(
            "/patients", {"email": "PATIENT@example.test", "password": self.password}
        )
        self.assertEqual(status, 409)

    def test_concurrent_booking_has_one_winner(self):
        slot = self.create_slot()
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = executor.map(
                lambda token: self.request("/appointments", {"slot_id": slot}, token)[0],
                [self.patient, self.other_patient],
            )
            self.assertEqual(sorted(responses), [201, 409])
        with connection(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) AS total FROM appointments").fetchone()["total"], 1)
            self.assertEqual(db.execute("SELECT count(*) AS total FROM jobs").fetchone()["total"], 2)

    def test_queue_failure_rolls_back_delivery_and_keeps_booking(self):
        appointment = self.book(self.create_slot())
        now = int(time.time())

        def fail_after_insert(db, job, timestamp):
            deliver_notification(db, job, timestamp)
            raise RuntimeError("Fallo de prueba.")

        handlers = {"confirmation": fail_after_insert}
        self.assertEqual(process_one(self.path, now, handlers)[1], "pending")
        self.assertIsNone(process_one(self.path, now + 14, handlers))
        self.assertEqual(process_one(self.path, now + 15, handlers)[1], "pending")
        self.assertEqual(process_one(self.path, now + 45, handlers)[1], "failed")
        self.assertEqual(self.request("/notifications", token=self.patient), (200, []))
        _, appointments = self.request("/appointments", token=self.patient)
        self.assertEqual((appointments[0]["id"], appointments[0]["status"]), (appointment, "booked"))

    def test_reminder_is_available_only_at_its_scheduled_time(self):
        self.book(self.create_slot())
        self.assertEqual(process_one(self.path)[1], "done")
        scheduled = self.start - 86400
        self.assertIsNone(process_one(self.path, now=scheduled - 1))
        self.assertEqual(process_one(self.path, now=scheduled)[1], "done")
        _, deliveries = self.request("/notifications", token=self.patient)
        self.assertEqual([item["event"] for item in deliveries], ["confirmation", "reminder"])

    def test_worker_command_uses_local_database(self):
        self.book(self.create_slot())
        env = os.environ.copy()
        env.pop("ODONTO_DATABASE_URL", None)
        if isinstance(self.path, Path):
            env["ODONTO_DB"] = str(self.path)
        else:
            env["ODONTO_DATABASE_URL"] = self.path
        subprocess.run(
            [sys.executable, "-m", "backend", "worker", "--once"],
            env=env,
            capture_output=True,
            check=True,
            timeout=10,
        )
        _, deliveries = self.request("/notifications", token=self.patient)
        self.assertEqual([item["event"] for item in deliveries], ["confirmation"])

    def test_sqs_and_ses_contract(self):
        appointment = self.book(self.create_slot())
        sqs = FakeAws()
        ses = FakeAws()
        handlers = sqs_handlers(sqs, "https://example.test/queue.fifo")
        self.assertEqual(process_one(self.path, handlers=handlers)[1], "done")
        self.assertIsNone(process_one(self.path, handlers=handlers))
        message = sqs.messages[0]
        self.assertTrue(message["MessageGroupId"].endswith(f":{appointment}"))
        body = json.loads(message["MessageBody"])
        self.assertEqual(set(body), {"appointment_id", "email", "event", "starts_at"})
        event = {"Records": [{"body": message["MessageBody"]}]}
        sdk = SimpleNamespace(client=lambda service: ses)
        with patch.dict(sys.modules, {"boto3": sdk}):
            with patch.dict(os.environ, {"SES_SENDER": "sender@example.test"}):
                lambda_handler(event, None)
                with self.assertRaisesRegex(RuntimeError, "No se pudo procesar"):
                    lambda_handler({"Records": [{"body": "{}"}]}, None)
        self.assertEqual(ses.messages[0]["Destination"], {"ToAddresses": ["patient@example.test"]})


class FakeAws:
    def __init__(self):
        self.messages = []

    def send_message(self, **kwargs):
        self.messages.append(kwargs)

    def send_email(self, **kwargs):
        self.messages.append(kwargs)
