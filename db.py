"""Durable storage: Postgres when DATABASE_URL is set, otherwise a SQLite file in NOTEWISE_DATA_DIR."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

# Each entry is one migration. Never edit a released one; append the next.
MIGRATIONS = [[
    """CREATE TABLE users (id TEXT PRIMARY KEY, key_hash TEXT NOT NULL UNIQUE, settings TEXT NOT NULL,
       created_at TEXT NOT NULL)""",
    """CREATE TABLE documents (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
       name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL, hash TEXT NOT NULL, pages INTEGER NOT NULL,
       characters INTEGER NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE INDEX documents_user ON documents (user_id, created_at)",
    """CREATE TABLE files (document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
       data BLOB NOT NULL)""",
    """CREATE TABLE chunks (document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
       position INTEGER NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, embedding BLOB,
       PRIMARY KEY (document_id, position))""",
    """CREATE TABLE question_sets (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
       kind TEXT NOT NULL, title TEXT NOT NULL, difficulty TEXT NOT NULL, topics TEXT NOT NULL,
       duration INTEGER NOT NULL, total_marks REAL NOT NULL, meta TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE questions (id TEXT PRIMARY KEY, set_id TEXT NOT NULL REFERENCES question_sets(id) ON DELETE CASCADE,
       position INTEGER NOT NULL, type TEXT NOT NULL, marks REAL NOT NULL, source_document_id TEXT,
       body TEXT NOT NULL, context TEXT NOT NULL)""",
    "CREATE INDEX questions_set ON questions (set_id, position)",
    """CREATE TABLE attempts (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
       set_id TEXT NOT NULL REFERENCES question_sets(id) ON DELETE CASCADE, created_at TEXT NOT NULL,
       time_taken INTEGER NOT NULL, total_questions INTEGER NOT NULL, correct INTEGER NOT NULL,
       partial INTEGER NOT NULL, incorrect INTEGER NOT NULL, unattempted INTEGER NOT NULL,
       total_marks REAL NOT NULL, score REAL NOT NULL)""",
    "CREATE INDEX attempts_user ON attempts (user_id, created_at)",
    """CREATE TABLE answers (attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
       question_id TEXT NOT NULL REFERENCES questions(id) ON DELETE CASCADE, choice INTEGER,
       final TEXT NOT NULL, text TEXT NOT NULL, awarded REAL NOT NULL, status TEXT NOT NULL, feedback TEXT NOT NULL,
       PRIMARY KEY (attempt_id, question_id))""",
], [
    # How many times a document has started processing, so a file that keeps crashing the server stops retrying.
    "ALTER TABLE documents ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0",
]]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, url: str | None = None):
        self.url = url if url is not None else os.getenv("DATABASE_URL", "")
        self.postgres = self.url.startswith(("postgres://", "postgresql://"))
        if not self.postgres:
            folder = Path(os.getenv("NOTEWISE_DATA_DIR") or Path(__file__).parent / "data")
            folder.mkdir(parents=True, exist_ok=True)
            self.path = folder / "notewise.db"
        self.lock = RLock()
        self.connection = None
        self.used = 0.0
        self._migrate()

    def _connect(self):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row
            # prepare_threshold=None keeps pooled connections (such as Neon's) working.
            return psycopg.connect(self.url, row_factory=dict_row, autocommit=True, prepare_threshold=None,
                                   connect_timeout=15)
        connection = sqlite3.connect(self.path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA secure_delete = ON")
        return connection

    def _live(self):
        if self.connection is not None and self.postgres and time.monotonic() - self.used > 20:
            try:  # Hosted databases drop idle connections.
                self.connection.execute("SELECT 1")
            except Exception:
                self.connection.close()
                self.connection = None
        if self.connection is None:
            self.connection = self._connect()
        return self.connection

    @contextmanager
    def tx(self):
        """Yield run(sql, params) -> list of dict rows. Everything inside commits or rolls back together."""
        with self.lock:
            connection = self._live()

            def run(sql: str, params=()):
                cursor = connection.execute(sql.replace("?", "%s") if self.postgres else sql, tuple(params))
                return [dict(row) for row in cursor.fetchall()] if cursor.description else []

            def many(sql: str, rows):
                if self.postgres:  # executemany is sent as one batch over the network.
                    with connection.cursor() as cursor:
                        cursor.executemany(sql.replace("?", "%s"), rows)
                else:
                    connection.executemany(sql, rows)

            run.many = many
            try:
                with (connection.transaction() if self.postgres else connection):
                    yield run
                self.used = time.monotonic()
            except Exception:
                self.used = 0.0  # Check the connection before using it again.
                raise

    def query(self, sql: str, params=()):
        with self.tx() as run:
            return run(sql, params)

    def _migrate(self):
        with self.tx() as run:
            run("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
            row = run("SELECT max(version) AS version FROM schema_version")[0]
            for number, statements in enumerate(MIGRATIONS, 1):
                if number <= (row["version"] or 0):
                    continue
                for statement in statements:
                    if self.postgres:
                        statement = statement.replace(" BLOB", " BYTEA").replace(" REAL", " DOUBLE PRECISION")
                    run(statement)
                run("INSERT INTO schema_version VALUES (?)", (number,))

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None
