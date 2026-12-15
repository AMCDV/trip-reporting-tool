"""All database code. The database is one SQLite file.

Each report is one row. The answers are stored together as JSON text,
so a new question does not need a database change.
"""

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from flask import current_app

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    status       TEXT NOT NULL DEFAULT 'draft',   -- 'draft' or 'submitted'
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    submitted_at TEXT,
    data         TEXT NOT NULL DEFAULT '{}'       -- the answers, as JSON
);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _run(sql, values=()):
    """Run one SQL statement. Return (rows, id of the new row, number of rows changed)."""
    with closing(sqlite3.connect(current_app.config["DATABASE"], timeout=10)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:  # saves the change, or undoes it after an error
            cursor = connection.execute(sql, values)
            return cursor.fetchall(), cursor.lastrowid, cursor.rowcount


def init():
    _run(SCHEMA)


def _to_report(row):
    report = dict(row)
    report["data"] = json.loads(report["data"])
    year = report["created_at"][:4]
    report["record_id"] = f"REC-{year}-{report['id']:06d}"
    return report


def create_draft(data):
    now = _now()
    _, new_id, _ = _run(
        "INSERT INTO reports (created_at, updated_at, data) VALUES (?, ?, ?)",
        (now, now, json.dumps(data)),
    )
    return new_id


def get(report_id):
    rows, _, _ = _run("SELECT * FROM reports WHERE id = ?", (report_id,))
    return _to_report(rows[0]) if rows else None


def save_draft(report_id, data):
    """Save answers to a draft. A submitted report does not change."""
    _run(
        "UPDATE reports SET data = ?, updated_at = ? WHERE id = ? AND status = 'draft'",
        (json.dumps(data), _now(), report_id),
    )


def submit(report_id, data):
    """Mark a draft as submitted. Return False if it was already submitted."""
    now = _now()
    _, _, changed = _run(
        "UPDATE reports SET data = ?, status = 'submitted', updated_at = ?, submitted_at = ? "
        "WHERE id = ? AND status = 'draft'",
        (json.dumps(data), now, now, report_id),
    )
    return changed == 1


def submitted_reports():
    rows, _, _ = _run("SELECT * FROM reports WHERE status = 'submitted' ORDER BY id DESC")
    return [_to_report(row) for row in rows]


def backup(destination):
    """Copy the database safely, even while the app runs."""
    with closing(sqlite3.connect(current_app.config["DATABASE"])) as source:
        with closing(sqlite3.connect(destination)) as copy:
            source.backup(copy)
