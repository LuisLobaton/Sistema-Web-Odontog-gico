"""Mide una ráfaga de consultas contra una API local con datos temporales."""

import argparse
import math
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.api import ApiServer
from backend.appointments import add_dentist, add_slot, iso_date
from backend.auth import add_user, start_session
from backend.db import connection, initialize


def prepare_database(path):
    initialize(path)
    password = "sample-local-load-password"
    patient = add_user(path, "carga@example.test", password, "patient")
    dentist = add_dentist(path, "Odontólogo de prueba")
    starts = int(time.time()) + 86400
    add_slot(
        path, {"dentist_id": dentist["id"], "starts_at": iso_date(starts), "ends_at": iso_date(starts + 1800)},
    )
    with connection(path) as db:
        user = db.execute("SELECT * FROM users WHERE id = ?", (patient["id"],)).fetchone()
    return start_session(path, user, password)


def query(request):
    start = time.perf_counter()
    try:
        with urlopen(request, timeout=10) as response:
            response.read()
            status = response.status
    except HTTPError as exc:
        with exc:
            status = exc.code
    except (URLError, TimeoutError, OSError):
        status = 0
    return status, (time.perf_counter() - start) * 1000


def burst(path, token, clients):
    with ApiServer(("127.0.0.1", 0), path) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with ThreadPoolExecutor(max_workers=clients) as executor:
                requests = (
                    Request(base + "/slots", headers={"Authorization": f"Bearer {token}"})
                    for _ in range(clients)
                )
                return list(executor.map(query, requests))
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrencia", type=int, default=150)
    args = parser.parse_args()
    if not 1 <= args.concurrencia <= 300:
        parser.error("usa entre 1 y 300 consultas")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "carga.sqlite3"
        results = burst(path, prepare_database(path), args.concurrencia)

    times = sorted(latency for _, latency in results)
    p95 = times[math.ceil(len(times) * 0.95) - 1]
    errors = sum(status != 200 for status, _ in results)
    print(f"{len(times)} consultas locales GET /slots, p95 {p95:.1f} ms, {errors} errores.")
    if errors / len(times) > 0.05 or p95 > 2000:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
