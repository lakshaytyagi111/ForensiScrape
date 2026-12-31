-- Durable queue for scrapes. Applied automatically at startup (IF NOT EXISTS), so it
-- is safe to run by hand too. All times are database time, never application time.
CREATE TABLE IF NOT EXISTS scrape_jobs (
    id            CHAR(32)     NOT NULL PRIMARY KEY,
    user_id       BIGINT       NOT NULL,
    api_key_id    BIGINT       NOT NULL,
    url           VARCHAR(2048) NOT NULL,
    url_hash      CHAR(64)     NOT NULL,
    force_refresh TINYINT(1)   NOT NULL DEFAULT 0,
    status        VARCHAR(16)  NOT NULL DEFAULT 'queued', -- queued, running, done, failed
    message       VARCHAR(500) NULL,
    attempts      INT          NOT NULL DEFAULT 0,
    run_after     DATETIME     NOT NULL,
    claim_token   CHAR(32)     NULL,     -- changes on every claim; stale workers cannot write
    claimed_at    DATETIME(6)  NULL,
    lease_until   DATETIME     NULL,     -- a running job past this time is considered crashed
    session_id    BIGINT       NULL,     -- scraping_sessions.id once done
    reused        TINYINT(1)   NOT NULL DEFAULT 0,
    created_at    DATETIME     NOT NULL,
    updated_at    DATETIME     NOT NULL,
    KEY idx_jobs_queue (status, run_after),
    KEY idx_jobs_url (url_hash, status, updated_at),
    KEY idx_jobs_user (user_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
