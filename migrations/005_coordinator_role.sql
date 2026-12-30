-- Add the role "coordinator". SQLite cannot change a CHECK rule, so this makes the table again.
-- Foreign keys must be off while the old table is replaced. The app turns them on for each connection.
PRAGMA foreign_keys = OFF;
BEGIN;

CREATE TABLE users_new (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'leader' CHECK (role IN ('admin', 'coordinator', 'leader')),
    password_hash TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at    TEXT NOT NULL
);

INSERT INTO users_new (id, email, name, role, password_hash, active, created_at)
SELECT id, email, name, role, password_hash, active, created_at FROM users;

DROP TABLE users;
ALTER TABLE users_new RENAME TO users;

COMMIT;
PRAGMA foreign_keys = ON;
