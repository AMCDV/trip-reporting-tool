"""All database code. The database is one SQLite file.

Each report is one row. The answers are stored together as JSON text,
so a new question does not need a database change.
The table layout comes from the numbered SQL files in migrations/.
"""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from flask import current_app
from werkzeug.security import check_password_hash, generate_password_hash

MIGRATIONS = Path(__file__).parent / "migrations"
MIN_PASSWORD_LENGTH = 12


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _connect(timeout=5):
    """Open the database. Every connection must turn on foreign keys. SQLite starts with them off."""
    connection = sqlite3.connect(current_app.config["DATABASE"], timeout=timeout)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _run(sql, values=()):
    """Run one SQL statement. Return (rows, id of the new row, number of rows changed)."""
    with closing(_connect(timeout=10)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:  # saves the change, or undoes it after an error
            cursor = connection.execute(sql, values)
            return cursor.fetchall(), cursor.lastrowid, cursor.rowcount


def init():
    """Run each file in migrations/ that has not run yet, in number order.

    The database remembers the last number it ran (SQLite "user_version").
    To change the database, add a new file such as 002_name.sql. Never edit an old file.
    """
    with closing(_connect()) as connection:
        done = connection.execute("PRAGMA user_version").fetchone()[0]
        for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql")):
            number = int(path.name[:3])
            if number > done:
                connection.executescript(path.read_text())
                connection.execute(f"PRAGMA user_version = {number}")
                connection.commit()


# ---- Users ----


def _check_password_length(password):
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must have {MIN_PASSWORD_LENGTH} characters or more.")


def count_users():
    rows, _, _ = _run("SELECT count(*) AS total FROM users")
    return rows[0]["total"]


def create_user(email, name, password, role="leader"):
    """Add an account. Return its id. Raise ValueError if the password is too short."""
    _check_password_length(password)
    _, new_id, _ = _run(
        "INSERT INTO users (email, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
        (email.strip(), name.strip(), role, generate_password_hash(password), _now()),
    )
    return new_id


def get_user(user_id):
    rows, _, _ = _run("SELECT * FROM users WHERE id = ?", (user_id,))
    return dict(rows[0]) if rows else None


def get_user_by_email(email):
    """Find an account by email. Upper and lower case letters do not matter."""
    rows, _, _ = _run("SELECT * FROM users WHERE email = ?", (email.strip(),))
    return dict(rows[0]) if rows else None


def list_users():
    rows, _, _ = _run(
        "SELECT id, email, name, role, active, created_at FROM users ORDER BY active DESC, name COLLATE NOCASE"
    )
    return [dict(row) for row in rows]


def check_password(user, password):
    return check_password_hash(user["password_hash"], password)


def set_password(user_id, password):
    """Save a new password. Raise ValueError if it is too short."""
    _check_password_length(password)
    _run("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(password), user_id))


def set_active(user_id, active):
    """Turn an account on or off. A disabled account keeps its reports."""
    _run("UPDATE users SET active = ? WHERE id = ?", (1 if active else 0, user_id))


# ---- Reports ----


def _to_report(row):
    report = dict(row)
    report["data"] = json.loads(report["data"])
    year = report["created_at"][:4]
    report["record_id"] = f"REC-{year}-{report['id']:06d}"
    return report


def create_draft(user_id, data):
    """Start a new report for a leader. Return the id of the report."""
    now = _now()
    _, new_id, _ = _run(
        "INSERT INTO reports (user_id, created_at, updated_at, data) VALUES (?, ?, ?, ?)",
        (user_id, now, now, json.dumps(data)),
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


def reports_for_user(user_id):
    """Return the drafts and submitted reports of one account, last changed first."""
    rows, _, _ = _run(
        "SELECT * FROM reports WHERE user_id = ? ORDER BY updated_at DESC, id DESC", (user_id,)
    )
    return [_to_report(row) for row in rows]


def delete_draft(report_id, user_id):
    """Delete a draft of this account. A submitted report is never deleted. Return True if one was deleted."""
    _, _, changed = _run(
        "DELETE FROM reports WHERE id = ? AND user_id = ? AND status = 'draft'", (report_id, user_id)
    )
    return changed == 1


def submitted_reports():
    """Return all submitted reports, newest first. Each has the email of the account that made it."""
    rows, _, _ = _run(
        "SELECT reports.*, users.email AS account_email FROM reports "
        "JOIN users ON users.id = reports.user_id "
        "WHERE reports.status = 'submitted' ORDER BY reports.id DESC"
    )
    return [_to_report(row) for row in rows]


def backup(destination):
    """Copy the database safely, even while the app runs."""
    with (
        closing(_connect()) as source,
        closing(sqlite3.connect(destination)) as copy,
    ):
        source.backup(copy)
