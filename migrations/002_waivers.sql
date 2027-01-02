-- One row for each uploaded waiver file. The file stays, so it can be sent again.
CREATE TABLE waivers (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id    INTEGER NOT NULL REFERENCES reports (id) ON DELETE RESTRICT,
    uploaded_by  INTEGER NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    uploaded_at  TEXT NOT NULL,
    file_name    TEXT NOT NULL,
    media_type   TEXT NOT NULL,
    content      BLOB NOT NULL,
    tried_at     TEXT,   -- last time the app tried to send the email
    error        TEXT,   -- why the last try failed. NULL if it worked
    sent_at      TEXT,   -- last time the email server accepted the email
    sent_to      TEXT
);

CREATE INDEX waivers_report_id ON waivers (report_id);
