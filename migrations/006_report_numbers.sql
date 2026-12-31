-- Number the submitted reports of each year from 1. The record ID shows this number: REC-2026-0001.
-- The year is the year of submitted_at (UTC). A draft has no number, so a deleted draft leaves no gap.
BEGIN;

ALTER TABLE reports ADD COLUMN number INTEGER;

UPDATE reports SET number = ranked.number
FROM (
    SELECT id, row_number() OVER (PARTITION BY substr(submitted_at, 1, 4) ORDER BY submitted_at, id) AS number
    FROM reports WHERE status = 'submitted'
) AS ranked
WHERE reports.id = ranked.id;

CREATE UNIQUE INDEX reports_year_number ON reports (substr(submitted_at, 1, 4), number);

-- The database gives the number, so the app and the seed file use the same rule.
CREATE TRIGGER reports_number_on_submit AFTER UPDATE OF status ON reports
WHEN NEW.status = 'submitted' AND NEW.number IS NULL
BEGIN
    UPDATE reports SET number = (
        SELECT coalesce(max(number), 0) + 1 FROM reports
        WHERE substr(submitted_at, 1, 4) = substr(NEW.submitted_at, 1, 4)
    ) WHERE id = NEW.id;
END;

CREATE TRIGGER reports_number_on_insert AFTER INSERT ON reports
WHEN NEW.status = 'submitted' AND NEW.number IS NULL
BEGIN
    UPDATE reports SET number = (
        SELECT coalesce(max(number), 0) + 1 FROM reports
        WHERE substr(submitted_at, 1, 4) = substr(NEW.submitted_at, 1, 4)
    ) WHERE id = NEW.id;
END;

COMMIT;
