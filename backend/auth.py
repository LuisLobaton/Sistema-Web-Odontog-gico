"""Identidades y sesiones para la demostración local."""

import hashlib
import hmac
import re
import secrets
import time

from .db import transaction


def normalize_email(value):
    if not isinstance(value, str):
        raise ValueError("Ingresa un correo válido.")
    email = value.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Ingresa un correo válido.")
    return email


def valid_password(password):
    return isinstance(password, str) and 12 <= len(password) <= 128


def password_hash(password, salt=None):
    salt = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2)
    return f"{salt.hex()}:{digest.hex()}"


DUMMY_HASH = password_hash("unused-local-password")


class DuplicateEmailError(ValueError):
    """Ya existe un usuario con este correo."""


def add_user(path, email, password, role):
    email = normalize_email(email)
    if not valid_password(password):
        raise ValueError("La contraseña debe tener entre 12 y 128 caracteres.")
    digest = password_hash(password)
    with transaction(path) as db:
        user = db.execute(
            """INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)
               ON CONFLICT(email) DO NOTHING RETURNING id""",
            (email, digest, role),
        ).fetchone()
        if user is None:
            raise DuplicateEmailError("El correo ya está registrado.")
    return {"id": user["id"], "email": email, "role": role}


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(path, user, password):
    if not valid_password(password):
        return None
    saved = user["password_hash"] if user else DUMMY_HASH
    salt = bytes.fromhex(saved.split(":")[0])
    matches = hmac.compare_digest(password_hash(password, salt), saved)
    if not matches or user is None:
        return None
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with transaction(path) as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        db.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_hash(token), user["id"], now + 8 * 3600),
        )
    return token
