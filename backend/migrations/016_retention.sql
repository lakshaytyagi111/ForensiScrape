-- How long saved pages and the request log are kept, and users who are being deleted.
-- Rollback: ALTER TABLE install_settings DROP COLUMN keep_logs_days; ALTER TABLE install_settings DROP COLUMN keep_pages_days;
--   ALTER TABLE install_settings DROP COLUMN keep_pages_since; ALTER TABLE users DROP COLUMN deletion_at;
--   ALTER TABLE users DROP COLUMN deletion_by; ALTER TABLE scraping_sessions DROP KEY idx_sessions_time;
-- (After it a user whose deletion was not finished stays, deactivated and without chats and cases. Deleted data does not come back)
ALTER TABLE install_settings ADD COLUMN keep_logs_days INT NULL;  -- NULL: nothing is deleted by itself
ALTER TABLE install_settings ADD COLUMN keep_pages_days INT NULL;
ALTER TABLE install_settings ADD COLUMN keep_pages_since DATETIME NULL; -- last change of keep_pages_days. Deletion starts a day later
ALTER TABLE users ADD COLUMN deletion_at DATETIME NULL; -- not NULL: an administrator deleted this user, and the maintenance finishes it
ALTER TABLE users ADD COLUMN deletion_by BIGINT NULL;   -- gets what the crawler needs an administrator for
ALTER TABLE scraping_sessions ADD KEY idx_sessions_time (scraped_at);
