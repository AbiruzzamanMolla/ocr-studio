"""Persistent job queue in SQLite (survives app restarts)."""
from __future__ import annotations

import json
import shutil
import sqlite3
import time

from app.config import CACHE, DB_PATH

QUEUED, RUNNING, DONE, ERROR, CANCELLED, PAUSED = "queued", "running", "done", "error", "cancelled", "paused"


class JobStore:
    def __init__(self, path=DB_PATH):
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT NOT NULL,
                options TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                position REAL NOT NULL,
                pages_total INTEGER DEFAULT 0,
                pages_done INTEGER DEFAULT 0,
                outputs TEXT DEFAULT '[]',
                error TEXT DEFAULT '',
                created REAL NOT NULL
            )"""
        )
        # a crash while running leaves 'running' rows: they resume as paused
        self.db.execute("UPDATE jobs SET status=? WHERE status=?", (PAUSED, RUNNING))
        self.db.commit()

    def add(self, path: str, options: dict) -> int:
        pos = self.db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM jobs").fetchone()[0]
        cur = self.db.execute(
            "INSERT INTO jobs (path, options, position, created) VALUES (?, ?, ?, ?)",
            (path, json.dumps(options), pos, time.time()),
        )
        self.db.commit()
        return cur.lastrowid

    def all(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM jobs ORDER BY position").fetchall()
        return [self._row(r) for r in rows]

    def get(self, job_id: int) -> dict | None:
        r = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._row(r) if r else None

    def next_queued(self) -> dict | None:
        r = self.db.execute(
            "SELECT * FROM jobs WHERE status IN (?, ?) ORDER BY position LIMIT 1", (QUEUED, PAUSED)
        ).fetchone()
        return self._row(r) if r else None

    def update(self, job_id: int, **fields) -> None:
        if "options" in fields:
            fields["options"] = json.dumps(fields["options"])
        if "outputs" in fields:
            fields["outputs"] = json.dumps(fields["outputs"])
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id))
        self.db.commit()

    def remove(self, job_id: int) -> None:
        self.db.execute("DELETE FROM jobs WHERE id=?", (job_id,))
        self.db.commit()
        self.clear_cache(job_id)

    def clear_cache(self, job_id: int) -> None:
        shutil.rmtree(CACHE / str(job_id), ignore_errors=True)

    def move(self, job_id: int, direction: int) -> None:
        jobs = self.all()
        idx = next((i for i, j in enumerate(jobs) if j["id"] == job_id), None)
        if idx is None:
            return
        other = idx + direction
        if not 0 <= other < len(jobs):
            return
        a, b = jobs[idx], jobs[other]
        self.update(a["id"], position=b["position"])
        self.update(b["id"], position=a["position"])

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["options"] = json.loads(d["options"])
        d["outputs"] = json.loads(d["outputs"] or "[]")
        return d
