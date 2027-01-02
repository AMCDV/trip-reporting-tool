"""All database code. The database is one SQLite file.

Each report is one row. The answers are stored together as JSON text,
so a new question does not need a database change.
The table layout comes from the numbered SQL files in migrations/.
"""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from flask import current_app
from werkzeug.security import check_password_hash, generate_password_hash

MIGRATIONS = Path(__file__).parent / "migrations"
MIN_PASSWORD_LENGTH = 12


def _now():
    return _ago()


def _ago(**time):
    """Return a time in the past, for example _ago(days=3), in the form that the database keeps."""
    return (datetime.now(UTC) - timedelta(**time)).isoformat(timespec="seconds")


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


@contextmanager
def _change():
    """Open the database for a change of more than one step. This saves all steps, or none."""
    with closing(_connect(timeout=10)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN IMMEDIATE")  # nobody else can change a row between the steps
        yield connection


def _log(connection, action, by, target=None, report_id=None, **details):
    """Add an event to the audit log, in the same change as the event. Never put a password or a link in details.

    by is the id of the account that did it, or None for a command on the server.
    """
    connection.execute(
        "INSERT INTO audit_log (at, user_id, action, target_user_id, report_id, details) VALUES (?, ?, ?, ?, ?, ?)",
        (_now(), by, action, target, report_id, json.dumps(details)),
    )


def init():
    """Run each file in migrations/ that did not run before, in number order.

    The database remembers the last number it ran (SQLite "user_version").
    To change the database, add a new file such as 002_name.sql. Never edit an old file.
    Raise RuntimeError if a newer version of the app changed the database. Old code could damage the data.
    """
    with closing(_connect()) as connection:
        done = connection.execute("PRAGMA user_version").fetchone()[0]
        files = {int(path.name[:3]): path for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql"))}
        newest = max(files)
        if done > newest:
            raise RuntimeError(
                f"The database is newer than the app. The database has migration {done}. The app has {newest}. "
                'Install the newer version, or restore an older backup. See "Go back to an old version" in README.md.'
            )
        for number, path in files.items():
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


def create_user(email, name, password, role="leader", by=None):
    """Add an account. Return its id. Raise ValueError if the password is too short."""
    _check_password_length(password)
    password_hash = generate_password_hash(password)
    with _change() as connection:
        new_id = connection.execute(
            "INSERT INTO users (email, name, role, password_hash, created_at, inactive_from) VALUES (?, ?, ?, ?, ?, ?)",
            (email.strip(), name.strip(), role, password_hash, _now(), _now()),
        ).lastrowid
        _log(connection, "user_added", by, new_id, role=role)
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
        "SELECT id, email, name, role, active, created_at, last_sign_in_at, last_seen_at FROM users ORDER BY name COLLATE NOCASE, id"
    )
    return [dict(row) for row in rows]


def check_password(user, password):
    return check_password_hash(user["password_hash"], password)


def set_password(user_id, password, by=None):
    """Reset the password of an account. Raise ValueError if it is too short."""
    _check_password_length(password)
    password_hash = generate_password_hash(password)
    with _change() as connection:
        connection.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))
        _log(connection, "password_reset", by, user_id)


def replace_password(user, password):
    """Save a new password only if the password did not change after the app loaded this user.

    Return the new password hash, or None if it did not save the password. The check and the save are one SQL statement,
    so two requests at the same moment cannot both succeed.
    """
    _check_password_length(password)
    new_hash = generate_password_hash(password)
    with _change() as connection:
        changed = connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ? AND active = 1",
            (new_hash, user["id"], user["password_hash"]),
        ).rowcount
        if changed == 1:
            _log(connection, "password_changed", user["id"], user["id"])
    return new_hash if changed == 1 else None


def set_active(user_id, active, by=None):
    """Turn an account on or off. A disabled account keeps its reports."""
    value = 1 if active else 0
    with _change() as connection:
        # An enabled account gets the full number of days again. See disable_inactive.
        if connection.execute("UPDATE users SET active = ?, inactive_from = ? WHERE id = ? AND active != ?",
                              (value, _now(), user_id, value)).rowcount:
            _log(connection, "user_enabled" if active else "user_disabled", by, user_id)


def record_sign_in(user_id):
    _run("UPDATE users SET last_sign_in_at = ?, last_seen_at = ? WHERE id = ?", (_now(), _now(), user_id))


def record_visit(user):
    """Keep the time of this visit. Save it at most one time each hour, so that most pages do not write to the database."""
    if (user["last_seen_at"] or "") < _ago(hours=1):
        _run("UPDATE users SET last_seen_at = ? WHERE id = ?", (_now(), user["id"]))


def disable_inactive(days):
    """Disable the accounts with no activity for this number of days. Never disable an admin, so that one can always sign in."""
    limit = _ago(days=days)
    with _change() as connection:
        # Accounts from the "seed" command have no start time. Their days count from now.
        connection.execute("UPDATE users SET inactive_from = ? WHERE inactive_from IS NULL", (_now(),))
        rows = connection.execute(
            "SELECT id FROM users WHERE active = 1 AND role != 'admin' "
            "AND inactive_from < ? AND coalesce(last_seen_at, '') < ?", (limit, limit)
        ).fetchall()
        for row in rows:
            connection.execute("UPDATE users SET active = 0 WHERE id = ?", (row["id"],))
            _log(connection, "user_expired", None, row["id"], days=days)


def set_role(user_id, role, by=None):
    with _change() as connection:
        row = connection.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
        if row and row["role"] != role:
            connection.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
            _log(connection, "role_changed", by, user_id, old=row["role"], new=role)


# ---- Reports ----


def _record_id(row):
    return f"REC-{row['submitted_at'][:4]}-{row['number']:04d}"


def _to_report(row):
    report = dict(row)
    report["data"] = json.loads(report["data"])
    # The numbers start at 1 each year. The database gives the number at submit, so a draft has no record ID.
    submitted = report["status"] == "submitted"
    report["record_id"] = _record_id(report) if submitted else None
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
    """Mark a draft as submitted. Return False if the leader submitted it before."""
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
    """Delete a draft of this account. This never deletes a submitted report. Return True if it deleted a draft."""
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


def correct_reports(user_id, change, report_id=None):
    """Change submitted reports, and keep the old text in report_edits. Return the number of reports changed.

    change(data) gets the answers of one report. It returns all answers of the corrected report.
    Without report_id, this looks at all submitted reports. This saves all changes together, or none.
    The "updated_at" time does not change. It is the time of the leader's last change.
    """
    count = 0
    with closing(_connect(timeout=10)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")  # nobody else can change a report between the read and the save
        rows = connection.execute(
            "SELECT id, data FROM reports WHERE status = 'submitted' AND id = coalesce(?, id)", (report_id,)
        ).fetchall()
        for row_id, text in rows:
            data = json.loads(text)
            new = change(data)
            names = [name for name in {**data, **new} if (data.get(name) or "") != (new.get(name) or "")]
            if not names:
                continue
            changes = {name: [data.get(name) or "", new.get(name) or ""] for name in names}
            connection.execute("UPDATE reports SET data = ? WHERE id = ?", (json.dumps(new), row_id))
            connection.execute(
                "INSERT INTO report_edits (report_id, edited_by, edited_at, changes) VALUES (?, ?, ?, ?)",
                (row_id, user_id, _now(), json.dumps(changes)),
            )
            count += 1
    return count


def last_edit(report_id):
    """Return the newest correction of a report, or None."""
    rows, _, _ = _run(
        "SELECT report_edits.*, users.name AS editor_name FROM report_edits JOIN users ON users.id = edited_by "
        "WHERE report_id = ? ORDER BY report_edits.id DESC LIMIT 1",
        (report_id,),
    )
    return dict(rows[0]) | {"changes": json.loads(rows[0]["changes"])} if rows else None


# ---- Waivers ----

# One waiver row is one upload. It has one or more files. The app sends it as one email.
_WAIVER_SQL = (
    "SELECT waivers.*, users.name AS uploader_name, users.email AS uploader_email "
    "FROM waivers JOIN users ON users.id = uploaded_by "
)


def add_waiver(report_id, user_id, files):
    """Save one upload. files is a list of (name, type, content). Return the id. This does not send it."""
    with closing(_connect(timeout=10)) as connection, connection:  # saves the upload and all files, or nothing
        waiver_id = connection.execute(
            "INSERT INTO waivers (report_id, uploaded_by, uploaded_at) VALUES (?, ?, ?)",
            (report_id, user_id, _now()),
        ).lastrowid
        connection.executemany(
            "INSERT INTO waiver_files (waiver_id, file_name, media_type, content) VALUES (?, ?, ?, ?)",
            [(waiver_id, *file) for file in files],
        )
    return waiver_id


def get_waiver(waiver_id):
    """Return one upload. Its "files" have the content."""
    rows, _, _ = _run(_WAIVER_SQL + "WHERE waivers.id = ?", (waiver_id,))
    if not rows:
        return None
    files, _, _ = _run(
        "SELECT file_name, media_type, content FROM waiver_files WHERE waiver_id = ? ORDER BY id", (waiver_id,)
    )
    return dict(rows[0]) | {"files": [dict(file) for file in files]}


def list_waivers(report_id):
    """Return the uploads of one report, oldest first. "file_names" is a list. The content is not included."""
    rows, _, _ = _run(_WAIVER_SQL + "WHERE report_id = ? ORDER BY waivers.id", (report_id,))
    files, _, _ = _run(
        "SELECT waiver_id, file_name FROM waiver_files JOIN waivers ON waivers.id = waiver_id "
        "WHERE report_id = ? ORDER BY waiver_files.id",
        (report_id,),
    )
    return [
        dict(row) | {"file_names": [file["file_name"] for file in files if file["waiver_id"] == row["id"]]}
        for row in rows
    ]


def delete_waiver(waiver_id, reason, by=None):
    """Delete one upload and all its files. This does not change an email that was sent.

    The audit log keeps the reason and the names of the files, but not the files.
    """
    with _change() as connection:
        waiver = connection.execute(_WAIVER_SQL + "WHERE waivers.id = ?", (waiver_id,)).fetchone()
        if not waiver:  # a second click
            return
        files = connection.execute("SELECT file_name FROM waiver_files WHERE waiver_id = ? ORDER BY id", (waiver_id,))
        names = [file["file_name"] for file in files]
        connection.execute("DELETE FROM waiver_files WHERE waiver_id = ?", (waiver_id,))
        connection.execute("DELETE FROM waivers WHERE id = ?", (waiver_id,))
        _log(connection, "waiver_deleted", by, report_id=waiver["report_id"], reason=reason, file_names=names,
             uploaded_by=waiver["uploader_name"], uploaded_at=waiver["uploaded_at"],
             sent_at=waiver["sent_at"], sent_to=waiver["sent_to"])


def waiver_counts():
    """Return {report id: {"uploads", "unsent", "sent_at"}}. A report with no waiver is not in it."""
    rows, _, _ = _run(
        "SELECT report_id, count(*) AS uploads, sum(sent_at IS NULL) AS unsent, max(sent_at) AS sent_at "
        "FROM waivers GROUP BY report_id"
    )
    return {row["report_id"]: dict(row) for row in rows}


def record_waiver_sent(waiver_id, recipient):
    now = _now()
    _run(
        "UPDATE waivers SET tried_at = ?, sent_at = ?, sent_to = ?, error = NULL WHERE id = ?",
        (now, now, recipient, waiver_id),
    )


def record_waiver_failure(waiver_id, error):
    """Save the reason why the last try failed. This keeps an earlier success."""
    _run("UPDATE waivers SET tried_at = ?, error = ? WHERE id = ?", (_now(), error, waiver_id))


# ---- Audit log ----


def record_csv_download(by, reports, filters):
    """Add a download of the CSV file to the audit log. reports is the number of reports in the file."""
    with _change() as connection:
        _log(connection, "csv_downloaded", by, reports=reports, filters=filters)


def audit_events():
    """Return the edits of reports and the rows of audit_log together, newest first."""
    rows, _, _ = _run(
        "SELECT events.*, actor.name AS user_name, actor.email AS user_email, "
        "target.name AS target_name, target.email AS target_email, "
        "reports.submitted_at, reports.number, json_extract(reports.data, '$.title') AS title "
        "FROM (SELECT id, at, user_id, action, target_user_id, report_id, details, '{}' AS changes FROM audit_log "
        "UNION ALL SELECT id, edited_at, edited_by, 'report_edited', NULL, report_id, '{}', changes FROM report_edits"
        ") AS events "
        "LEFT JOIN users AS actor ON actor.id = events.user_id "
        "LEFT JOIN users AS target ON target.id = events.target_user_id "
        "LEFT JOIN reports ON reports.id = events.report_id "
        "ORDER BY events.at DESC, events.id DESC"
    )
    return [
        dict(row) | {
            "details": json.loads(row["details"]), "changes": json.loads(row["changes"]),
            "record_id": _record_id(row) if row["report_id"] else None,
        }
        for row in rows
    ]


# ---- Whole database ----


def count_reports():
    rows, _, _ = _run("SELECT count(*) AS total FROM reports")
    return rows[0]["total"]


def run_script(sql):
    """Run a file of SQL statements. Save all of its changes, or none.

    The file must start its own transaction with BEGIN and end it with COMMIT.
    Return the number of rows added or changed.
    """
    lines = [line.strip().upper() for line in sql.splitlines()]
    if not any(line.startswith("BEGIN") for line in lines) or "COMMIT;" not in lines:
        raise ValueError("The file must have BEGIN and COMMIT.")
    with closing(_connect(timeout=10)) as connection:  # closing undoes changes that are not committed
        connection.executescript(sql)
        return connection.total_changes


def backup(destination):
    """Copy the database safely, even while the app runs."""
    with (
        closing(_connect()) as source,
        closing(sqlite3.connect(destination)) as copy,
    ):
        source.backup(copy)
