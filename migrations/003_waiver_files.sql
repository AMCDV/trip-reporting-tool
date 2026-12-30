-- One upload can have several files. Each upload is one row in waivers and one email.
BEGIN;

CREATE TABLE waiver_files (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    waiver_id   INTEGER NOT NULL REFERENCES waivers (id) ON DELETE RESTRICT,
    file_name   TEXT NOT NULL,
    media_type  TEXT NOT NULL,
    content     BLOB NOT NULL
);

CREATE INDEX waiver_files_waiver_id ON waiver_files (waiver_id);

INSERT INTO waiver_files (waiver_id, file_name, media_type, content)
SELECT id, file_name, media_type, content FROM waivers ORDER BY id;

ALTER TABLE waivers DROP COLUMN file_name;
ALTER TABLE waivers DROP COLUMN media_type;
ALTER TABLE waivers DROP COLUMN content;

COMMIT;
