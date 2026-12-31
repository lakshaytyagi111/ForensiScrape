-- Limits per user: defaults of the installation, and exceptions for single users. NULL is unlimited, 0 allows nothing.
-- Rollback: ALTER TABLE install_settings DROP COLUMN scrapes_per_hour; ALTER TABLE install_settings DROP COLUMN scrapes_per_day;
--   ALTER TABLE install_settings DROP COLUMN active_scrapes; ALTER TABLE install_settings DROP COLUMN questions_per_day;
--   DROP TABLE user_limits; ALTER TABLE scrape_jobs DROP COLUMN counted; ALTER TABLE scrape_jobs DROP KEY idx_jobs_user_time;
--   ALTER TABLE users DROP COLUMN questions_day; ALTER TABLE users DROP COLUMN questions_today;
-- (scrape_jobs.api_key_id can stay as it is: older code works with it too)
ALTER TABLE install_settings ADD COLUMN scrapes_per_hour INT NULL DEFAULT 60;
ALTER TABLE install_settings ADD COLUMN scrapes_per_day INT NULL DEFAULT 300;
ALTER TABLE install_settings ADD COLUMN active_scrapes INT NULL DEFAULT 5;
ALTER TABLE install_settings ADD COLUMN questions_per_day INT NULL DEFAULT 200;

CREATE TABLE IF NOT EXISTS user_limits ( -- no row: the default applies
    user_id BIGINT      NOT NULL,
    name    VARCHAR(30) NOT NULL,
    value   INT         NULL,
    PRIMARY KEY (user_id, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE scrape_jobs ADD COLUMN counted TINYINT(1) NOT NULL DEFAULT 1; -- 0: it cost nothing, so it does not count
UPDATE scrape_jobs SET counted = 0 WHERE reused = 1;
ALTER TABLE scrape_jobs ADD KEY idx_jobs_user_time (user_id, created_at);
ALTER TABLE scrape_jobs MODIFY api_key_id BIGINT NULL; -- NULL: started by a logged-in user

-- Not counted from agent_runs: deleting a chat deletes its questions there
ALTER TABLE users ADD COLUMN questions_day DATE NULL;
ALTER TABLE users ADD COLUMN questions_today INT NOT NULL DEFAULT 0;
