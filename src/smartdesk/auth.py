"""Local accounts, salted scrypt hashes, expiring sessions and bounded login attempts."""

import hashlib
import hmac
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from smartdesk.drafting.emails import is_valid_email


@dataclass(frozen=True)
class Identity:
    email: str


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024 * 1024)


class AccountStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    email TEXT PRIMARY KEY, salt BLOB NOT NULL, password_hash BLOB NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, email TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS attempts (
                    email TEXT PRIMARY KEY, failures INTEGER NOT NULL, until REAL NOT NULL);
            """)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def create_user(self, email: str, password: str) -> None:
        email = email.strip().lower()
        if not is_valid_email(email):
            raise ValueError("Enter a valid employee email.")
        if not 10 <= len(password) <= 16:
            raise ValueError("Use a password between 10 and 16 characters.")
        salt = secrets.token_bytes(16)
        password_hash = _hash(password, salt)
        with closing(self._connect()) as db, db:
            try:
                db.execute("INSERT INTO users VALUES (?, ?, ?, 1)", (email, salt, password_hash))
            except sqlite3.IntegrityError:
                raise ValueError("This account already exists.") from None

    def has_users(self) -> bool:
        with closing(self._connect()) as db:
            return db.execute("SELECT 1 FROM users WHERE active=1 LIMIT 1").fetchone() is not None

    def login(self, email: str, password: str) -> str | None:
        email = email.strip().lower()
        if len(email) > 254 or len(password) > 1024:
            return None
        now = time.time()
        with closing(self._connect()) as db, db:
            # Serialize attempt checks so parallel requests cannot evade the limit.
            db.execute("BEGIN IMMEDIATE")
            attempt = db.execute(
                "SELECT failures, until FROM attempts WHERE email=?", (email,)
            ).fetchone()
            if attempt and attempt[0] >= 5 and attempt[1] > now:
                return None
            user = db.execute(
                "SELECT salt, password_hash, active FROM users WHERE email=?", (email,)
            ).fetchone()
            # Unknown accounts still perform the same expensive derivation.
            actual = _hash(password, user[0] if user else b"unknown-account!")
            valid = hmac.compare_digest(actual, user[1] if user else bytes(len(actual)))
            if not user or not valid or not user[2]:
                failures = attempt[0] + 1 if attempt and attempt[1] > now else 1
                db.execute(
                    "INSERT OR REPLACE INTO attempts VALUES (?, ?, ?)", (email, failures, now + 300)
                )
                return None
            db.execute("DELETE FROM attempts WHERE email=?", (email,))
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO sessions VALUES (?, ?, ?)",
                (self._token_hash(token), email, now + 8 * 60 * 60),
            )
            return token

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def resolve(self, token: str) -> Identity | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT s.email FROM sessions s JOIN users u ON u.email=s.email "
                "WHERE s.token_hash=? AND s.expires>? AND u.active=1",
                (self._token_hash(token), time.time()),
            ).fetchone()
        return Identity(row[0]) if row else None

    def logout(self, token: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (self._token_hash(token),))
