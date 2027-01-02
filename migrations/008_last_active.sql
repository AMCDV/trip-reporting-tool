-- When each person last used the app. NULL means no record: nothing was recorded before this migration.
BEGIN;

ALTER TABLE users ADD COLUMN last_sign_in_at TEXT;
ALTER TABLE users ADD COLUMN last_seen_at TEXT;   -- the last visit. People stay signed in for 30 days, so it can be much later

-- The days with no activity count from this time, or from last_seen_at if that is later. See disable_inactive in db.py.
-- It starts now for old accounts, so the app does not disable them all at once.
ALTER TABLE users ADD COLUMN inactive_from TEXT;
UPDATE users SET inactive_from = strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now');

COMMIT;
