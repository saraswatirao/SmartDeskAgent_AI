"""The persistent Creation-Request Ledger (ticket 08, ADR-0004, D-24).

SQLite in a git-ignored location (`var/` by default). It stores only the SmartDesk Reference,
draft ID and version, a content hash, the state, the Jira key and link, the error kind and
timestamps: never an email, description or conversation content.

Safeguards:
- **At most one live attempt per draft**, enforced by the database itself (a unique partial
  index), so even concurrent submissions from two processes can't dispatch twice. Only a
  `failed` attempt (certainly nothing created) frees the draft for another confirmation.
- **Claims are atomic** (`BEGIN IMMEDIATE`).
- **Restart recovery:** attempts a previous process left `recorded` or `dispatched` may or may
  not have reached Jira, so on startup they become `uncertain` and eligible for
  reconciliation; they are never resubmitted automatically.
"""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import fields
from datetime import UTC, datetime
from pathlib import Path

from smartdesk.drafting.gate import CreationAttempt

_COLUMNS = [f.name for f in fields(CreationAttempt)]
_SCHEMA = """
CREATE TABLE IF NOT EXISTS creation_attempts (
    reference TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    state TEXT NOT NULL
        CHECK (state IN ('recorded', 'dispatched', 'created', 'failed', 'uncertain')),
    key TEXT,
    url TEXT,
    error_kind TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_attempt_per_draft
    ON creation_attempts (draft_id) WHERE state != 'failed';
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _attempt(row: sqlite3.Row) -> CreationAttempt:
    values = dict(row)
    for name in ("created_at", "updated_at"):
        values[name] = datetime.fromisoformat(values[name]) if values[name] else None
    return CreationAttempt(**values)


class SqliteLedger:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()  # serialises this process; the index guards others
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    def claim(self, attempt: CreationAttempt) -> CreationAttempt | None:
        now = _now()
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT * FROM creation_attempts WHERE draft_id = ? AND state != 'failed'",
                    (attempt.draft_id,),
                ).fetchone()
                if row is not None:
                    db.execute("ROLLBACK")
                    return _attempt(row)
                db.execute(
                    "INSERT INTO creation_attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        attempt.reference,
                        attempt.draft_id,
                        attempt.version,
                        attempt.content_hash,
                        "recorded",
                        None,
                        None,
                        None,
                        now,
                        now,
                    ),
                )
                db.execute("COMMIT")
                return None
            except BaseException:  # including a reference collision: nothing is claimed
                db.execute("ROLLBACK")
                raise

    def update(self, reference: str, **changes: object) -> CreationAttempt:
        unknown = set(changes) - set(_COLUMNS)
        if unknown:
            raise ValueError(f"unknown ledger columns: {sorted(unknown)}")
        assignments = ", ".join(f"{name} = ?" for name in changes)
        with self._lock, self._connect() as db:
            db.execute(
                f"UPDATE creation_attempts SET {assignments}, updated_at = ? WHERE reference = ?",
                (*changes.values(), _now(), reference),
            )
            row = db.execute(
                "SELECT * FROM creation_attempts WHERE reference = ?", (reference,)
            ).fetchone()
        if row is None:
            raise KeyError(reference)
        return _attempt(row)

    def get(self, reference: str) -> CreationAttempt | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM creation_attempts WHERE reference = ?", (reference,)
            ).fetchone()
        return _attempt(row) if row is not None else None

    def attempts(self) -> list[CreationAttempt]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM creation_attempts ORDER BY created_at").fetchall()
        return [_attempt(r) for r in rows]

    def uncertain(self) -> list[CreationAttempt]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM creation_attempts WHERE state = 'uncertain' ORDER BY created_at"
            ).fetchall()
        return [_attempt(r) for r in rows]

    def recover_after_restart(self) -> int:
        """Attempts left in flight by a previous process become uncertain (AC-G7)."""
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "UPDATE creation_attempts SET state = 'uncertain', error_kind = 'uncertain', "
                "updated_at = ? WHERE state IN ('recorded', 'dispatched')",
                (_now(),),
            )
            return cursor.rowcount
