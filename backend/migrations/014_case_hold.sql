-- Legal hold of cases, and keys to find what belongs to a page that is deleted permanently.
-- Rollback: ALTER TABLE cases DROP COLUMN hold_at; ALTER TABLE cases DROP COLUMN hold_by;
--   ALTER TABLE scrape_jobs DROP KEY idx_jobs_session; ALTER TABLE crawl_pages DROP KEY idx_pages_session;
--   ALTER TABLE alerts DROP KEY idx_alerts_session;
-- (After it no case is on hold: write down `SELECT id FROM cases WHERE hold_at IS NOT NULL` first. Deleted pages do not come back)
ALTER TABLE cases ADD COLUMN hold_at DATETIME NULL; -- not NULL: nothing in it may be changed or deleted
ALTER TABLE cases ADD COLUMN hold_by BIGINT NULL;   -- users.id
ALTER TABLE scrape_jobs ADD KEY idx_jobs_session (session_id);
ALTER TABLE crawl_pages ADD KEY idx_pages_session (last_session_id);
ALTER TABLE alerts ADD KEY idx_alerts_session (session_id);
