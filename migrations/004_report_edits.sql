-- One row for each time an admin corrected a submitted report. It keeps the old text.
CREATE TABLE report_edits (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id  INTEGER NOT NULL REFERENCES reports (id) ON DELETE RESTRICT,
    edited_by  INTEGER NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    edited_at  TEXT NOT NULL,
    changes    TEXT NOT NULL   -- JSON: {question name: [old text, new text]}
);

CREATE INDEX report_edits_report_id ON report_edits (report_id);
