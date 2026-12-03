"""PostgreSQL storage for a small, single-tutor bot."""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from .models import Student
from .snapshot import validate


class PostgresRecords:
    def __init__(self, dsn: str, snapshot: Path, fresh: bool, defaults: list[dict]):
        self.dsn = dsn
        with self.connect() as conn:
            # Serialises first deployment, including schema creation, across overlapping starts.
            conn.execute("SELECT pg_advisory_xact_lock(788431910211)")
            conn.execute("CREATE TABLE IF NOT EXISTS hwbot_documents (name text PRIMARY KEY, value jsonb NOT NULL)")
            conn.execute("""CREATE TABLE IF NOT EXISTS hwbot_usage (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, entry jsonb NOT NULL
            )""")
            conn.execute("""CREATE INDEX IF NOT EXISTS hwbot_usage_month
                            ON hwbot_usage (left(entry->>'ts', 7))""")
            if conn.execute("SELECT 1 FROM hwbot_documents WHERE name = 'students'").fetchone():
                return
            if snapshot.is_file():
                state = json.loads(snapshot.read_text(encoding="utf-8-sig"))
                validate(state)
                for student in state["students"]:
                    Student.model_validate(student)
            elif fresh:
                state = {"students": defaults, "history": [], "prefs": {}, "usage": []}
            else:
                raise RuntimeError(f"New database: mount the private homework snapshot at {snapshot}. "
                                   "To start with example students and no lesson history, set HWBOT_START_FRESH=1.")
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO hwbot_documents (name,value) VALUES (%s,%s)",
                                [(key, Jsonb(state[key])) for key in ("students", "history", "prefs")])
                cur.executemany("INSERT INTO hwbot_usage (entry) VALUES (%s)", [(Jsonb(r),) for r in state["usage"]])

    def connect(self):
        return psycopg.connect(self.dsn, connect_timeout=8)

    def read(self, name):
        with self.connect() as conn:
            return conn.execute("SELECT value FROM hwbot_documents WHERE name=%s", (name,)).fetchone()[0]

    @contextmanager
    def edit(self, name):
        with self.connect() as conn:
            value = conn.execute("SELECT value FROM hwbot_documents WHERE name=%s FOR UPDATE", (name,)).fetchone()[0]
            yield value
            conn.execute("UPDATE hwbot_documents SET value=%s WHERE name=%s", (Jsonb(value), name))

    def append_usage(self, entry):
        with self.connect() as conn:
            conn.execute("INSERT INTO hwbot_usage (entry) VALUES (%s)", (Jsonb(entry),))

    def usage(self, month):
        with self.connect() as conn:
            rows = conn.execute("SELECT entry FROM hwbot_usage WHERE left(entry->>'ts', 7)=%s ORDER BY id", (month,))
            return [row[0] for row in rows]
