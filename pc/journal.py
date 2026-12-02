"""Durable execution journal; interrupted jobs must not be blindly replayed."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, spec TEXT NOT NULL,
                state TEXT NOT NULL, metrics TEXT
            )""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def rows(self):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("SELECT * FROM runs")]

    def reserve(self, execution, spec):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM runs WHERE id=?", (execution,)).fetchone()
            if row is not None:
                if row["spec"] != spec:
                    raise ValueError("Conflicting job specification")
                return False
            if db.execute("SELECT 1 FROM runs WHERE state='running'").fetchone():
                raise RuntimeError("Unresolved or active execution")
            db.execute("INSERT INTO runs VALUES (?, ?, 'running', NULL)", (execution, spec))
            return True

    def finish(self, execution, state, metrics=None):
        if state not in {"completed", "failed"}:
            raise ValueError("Invalid terminal state")
        payload = json.dumps(metrics, allow_nan=False) if metrics is not None else None
        with closing(self.connect()) as db, db:
            result = db.execute(
                "UPDATE runs SET state=?, metrics=? WHERE id=? AND state='running'",
                (state, payload, execution),
            )
            if result.rowcount != 1:
                raise RuntimeError("Execution is not active")
