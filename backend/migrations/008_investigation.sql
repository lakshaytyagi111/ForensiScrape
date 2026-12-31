-- More identifiers, cases, watches and a list of sites that are never opened. Additive only.
-- Rollback: DROP TABLE case_items, cases, alerts, watches, blocked_hosts; ALTER TABLE page_captures DROP COLUMN identifiers_version;
--           ALTER TABLE scrape_jobs DROP COLUMN watched; ALTER TABLE crawl_captures DROP COLUMN watched;
--           ALTER TABLE crawler_settings DROP COLUMN blocklist_updated_at;
ALTER TABLE page_captures ADD COLUMN identifiers_version INT NOT NULL DEFAULT 0; -- app/backfill.py updates older pages

CREATE TABLE IF NOT EXISTS cases (
    id         BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id    BIGINT       NOT NULL, -- only this user may read it
    title      VARCHAR(150) NOT NULL,
    notes      TEXT         NOT NULL,
    closed     TINYINT(1)   NOT NULL DEFAULT 0,
    created_at DATETIME     NOT NULL,
    updated_at DATETIME     NOT NULL,
    KEY idx_cases_user (user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS case_items ( -- a copy, so that deleting a chat does not change a case
    id         BIGINT      NOT NULL AUTO_INCREMENT PRIMARY KEY,
    case_id    BIGINT      NOT NULL,
    run_id     BIGINT      NULL, -- agent_runs.id of a saved answer
    session_id BIGINT      NULL, -- scraping_sessions.id of a saved page
    kind       VARCHAR(10) NOT NULL, -- answer, page, note
    content    JSON        NOT NULL,
    created_at DATETIME    NOT NULL,
    UNIQUE KEY idx_items_run (case_id, run_id),
    UNIQUE KEY idx_items_page (case_id, session_id),
    FOREIGN KEY (case_id) REFERENCES cases (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS watches (
    id         BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id    BIGINT       NOT NULL,
    kind       VARCHAR(10)  NOT NULL, -- word, value, site
    value      VARCHAR(190) NOT NULL,
    created_at DATETIME     NOT NULL,
    UNIQUE KEY idx_watches (user_id, kind, value)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS alerts (
    id         BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    watch_id   BIGINT       NOT NULL,
    session_id BIGINT       NOT NULL,
    detail     VARCHAR(300) NOT NULL,
    seen       TINYINT(1)   NOT NULL DEFAULT 0,
    created_at DATETIME     NOT NULL,
    UNIQUE KEY idx_alerts (watch_id, session_id),
    FOREIGN KEY (watch_id) REFERENCES watches (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE scrape_jobs ADD COLUMN watched TINYINT(1) NOT NULL DEFAULT 0; -- 1: its page was compared with the watches
ALTER TABLE scrape_jobs ADD KEY idx_jobs_watched (watched, status);
ALTER TABLE crawl_captures ADD COLUMN watched TINYINT(1) NOT NULL DEFAULT 0;
ALTER TABLE crawl_captures ADD KEY idx_captures_watched (watched);

CREATE TABLE IF NOT EXISTS blocked_hosts ( -- hashes only: this must never become a readable list of such sites
    host_md5 BINARY(16) NOT NULL PRIMARY KEY
) ENGINE=InnoDB;
ALTER TABLE crawler_settings ADD COLUMN blocklist_updated_at DATETIME NULL;
