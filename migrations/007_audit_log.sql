-- One row for each change to an account, and for each deleted waiver. The app only adds rows.
-- Edits of submitted reports are in report_edits. The "Audit log" page shows both tables.
BEGIN;

CREATE TABLE audit_log (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    at             TEXT NOT NULL,
    user_id        INTEGER REFERENCES users (id) ON DELETE RESTRICT,   -- who did it. NULL is a command on the server
    action         TEXT NOT NULL,   -- a key of EVENTS in audit.py
    target_user_id INTEGER REFERENCES users (id) ON DELETE RESTRICT,
    report_id      INTEGER REFERENCES reports (id) ON DELETE RESTRICT,
    details        TEXT NOT NULL DEFAULT '{}'   -- JSON. It never has a password or a link
);

COMMIT;
