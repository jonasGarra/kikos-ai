"""Autenticación segura para Kikos AI.

- Hashing de contraseñas con `hashlib.scrypt` (librería estándar, resistente a GPU/ASIC y sin
  dependencias frágiles como `passlib` en Python 3.13/3.14).
- Sin credenciales por defecto hardcodeadas: si no existen usuarios ni `KIKOS_ADMIN_PASS`,
  activa el flujo de configuración inicial segura (`/api/auth/setup`).
- JWT HS256 firmado con la clave criptográfica gestionada por `Settings`.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import jwt

ALGORITHM = "HS256"
TOKEN_TTL_HOURS = 24
MIN_PASSWORD_LEN = 8
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_password(plain_password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(
        plain_password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(dk).decode("ascii"),
    )


def verify_password(plain_password: str, stored_hash: str) -> bool:
    if not plain_password or not stored_hash:
        return False
    if stored_hash.startswith("scrypt$"):
        try:
            _, n_s, r_s, p_s, salt_b64, dk_b64 = stored_hash.split("$", 5)
            salt = base64.b64decode(salt_b64)
            expected = base64.b64decode(dk_b64)
            actual = hashlib.scrypt(
                plain_password.encode("utf-8"),
                salt=salt,
                n=int(n_s),
                r=int(r_s),
                p=int(p_s),
                dklen=len(expected),
            )
            return hmac.compare_digest(actual, expected)
        except Exception:
            return False
    return False


class AuthManager:
    def __init__(
        self,
        secret_key: str,
        db_path: Path | str = "data/kikos_users.db",
        bootstrap_user: str = "",
        bootstrap_pass: str = "",
    ):
        if not secret_key or len(secret_key) < 16:
            raise ValueError("secret_key debe tener al menos 16 caracteres.")
        self.secret_key = secret_key
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db(bootstrap_user, bootstrap_pass)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def _init_db(self, bootstrap_user: str, bootstrap_pass: str) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count == 0 and bootstrap_user and bootstrap_pass:
                if len(bootstrap_pass) < MIN_PASSWORD_LEN:
                    raise ValueError(
                        f"KIKOS_ADMIN_PASS debe tener al menos {MIN_PASSWORD_LEN} caracteres."
                    )
                now = datetime.now(timezone.utc).isoformat()
                conn.execute(
                    "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                    (bootstrap_user.strip(), hash_password(bootstrap_pass), now),
                )
            conn.commit()
        finally:
            conn.close()
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass

    def needs_setup(self) -> bool:
        conn = self._connect()
        try:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        finally:
            conn.close()

    def create_initial_admin(self, username: str, password: str) -> str:
        username = (username or "").strip()
        if not username or len(username) < 3 or len(username) > 40:
            raise ValueError("El usuario debe tener entre 3 y 40 caracteres.")
        if not password or len(password) < MIN_PASSWORD_LEN:
            raise ValueError(f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres.")
        conn = self._connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count > 0:
                raise PermissionError("La cuenta de administrador ya está configurada.")
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, hash_password(password), now),
            )
            conn.commit()
        finally:
            conn.close()
        return username

    def authenticate_user(self, username: str, password: str) -> bool:
        username = (username or "").strip()
        if not username or not password:
            return False
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT password_hash FROM users WHERE username = ?", (username,)
            ).fetchone()
        finally:
            conn.close()
        if not row:
            # Operación dummy para mitigar enumeración de usuarios por tiempo de respuesta
            verify_password(password, hash_password("dummy-timing-guard"))
            return False
        return verify_password(password, row[0])

    def change_password(self, username: str, current_password: str, new_password: str) -> None:
        if len(new_password or "") < MIN_PASSWORD_LEN:
            raise ValueError(f"La nueva contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres.")
        if not self.authenticate_user(username, current_password):
            raise PermissionError("La contraseña actual es incorrecta.")
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE username = ?",
                (hash_password(new_password), username),
            )
            conn.commit()
        finally:
            conn.close()

    def create_token(self, username: str, ttl_hours: int = TOKEN_TTL_HOURS) -> str:
        now = datetime.now(timezone.utc)
        expire = now + timedelta(hours=ttl_hours)
        payload = {
            "sub": username,
            "iat": int(now.timestamp()),
            "exp": int(expire.timestamp()),
            "jti": secrets.token_hex(8),
        }
        return jwt.encode(payload, self.secret_key, algorithm=ALGORITHM)

    def verify_token(self, token: str) -> Optional[str]:
        if not token:
            return None
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[ALGORITHM])
            sub = payload.get("sub")
            return sub if isinstance(sub, str) and sub else None
        except jwt.PyJWTError:
            return None
