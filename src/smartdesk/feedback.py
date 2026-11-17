"""Private local feedback storage; never forwards comments or conversation text externally."""

import sqlite3
from contextlib import closing
from pathlib import Path


class FeedbackStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS ratings (
                    session TEXT NOT NULL, owner TEXT NOT NULL, turn INTEGER NOT NULL,
                    response_hash TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating IN (-1,1)),
                    updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(session,owner,turn));
                CREATE TABLE IF NOT EXISTS comments (
                    session TEXT NOT NULL, owner TEXT NOT NULL, comment TEXT NOT NULL,
                    updated TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(session,owner));
            """)

    def rating(self, session: str, owner: str, turn: int, response_hash: str) -> int | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT rating FROM ratings WHERE session=? AND owner=? "
                "AND turn=? AND response_hash=?",
                (session, owner, turn, response_hash),
            ).fetchone()
        return row[0] if row else None

    def rate(self, session: str, owner: str, turn: int, response_hash: str, rating: int) -> None:
        if rating not in (-1, 1):
            raise ValueError("Choose like or dislike.")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO ratings(session,owner,turn,response_hash,rating) VALUES(?,?,?,?,?) "
                "ON CONFLICT(session,owner,turn) DO UPDATE "
                "SET response_hash=excluded.response_hash, "
                "rating=excluded.rating, updated=CURRENT_TIMESTAMP",
                (session, owner, turn, response_hash, rating),
            )

    def comment(self, session: str, owner: str) -> str:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT comment FROM comments WHERE session=? AND owner=?", (session, owner)
            ).fetchone()
        return row[0] if row else ""

    def save_comment(self, session: str, owner: str, comment: str) -> None:
        comment = comment.strip()
        if not comment or len(comment) > 2000:
            raise ValueError("Enter a comment of 1-2000 characters.")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO comments(session,owner,comment) VALUES(?,?,?) "
                "ON CONFLICT(session,owner) DO UPDATE SET comment=excluded.comment, "
                "updated=CURRENT_TIMESTAMP",
                (session, owner, comment),
            )
