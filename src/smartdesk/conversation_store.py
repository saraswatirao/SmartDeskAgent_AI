"""Owner-scoped, local conversation snapshots. No model calls or action replay."""

import sqlite3
from contextlib import closing
from pathlib import Path


class ConversationStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                kind TEXT NOT NULL, payload BLOB NOT NULL)""")

    def save(self, session: str, owner: str, title: str, kind: str, payload: bytes) -> None:
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute(
                """INSERT INTO conversations(id,owner,title,kind,payload) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET title=excluded.title, kind=excluded.kind,
                payload=excluded.payload, updated=CURRENT_TIMESTAMP
                WHERE conversations.owner=excluded.owner""",
                (session, owner, title, kind, payload),
            )

    def load(self, session: str, owner: str) -> tuple[str, bytes]:
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            row = db.execute(
                "SELECT kind,payload FROM conversations WHERE id=? AND owner=?", (session, owner)
            ).fetchone()
        if row is None:
            raise PermissionError("This conversation is not available to this account.")
        return row[0], row[1]

    def list_for(self, owner: str) -> list[tuple[str, str, str]]:
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            return db.execute(
                "SELECT id,title,updated FROM conversations WHERE owner=? ORDER BY updated DESC,id",
                (owner,),
            ).fetchall()
