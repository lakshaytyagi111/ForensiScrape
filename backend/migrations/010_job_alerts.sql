-- Failed scrapes that their owner has not seen yet. Additive only.
-- Rollback: ALTER TABLE scrape_jobs DROP COLUMN failure_seen;
ALTER TABLE scrape_jobs ADD COLUMN failure_seen TINYINT(1) NOT NULL DEFAULT 1; -- 1: failures from before raise no alert
