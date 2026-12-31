-- Scrapes and crawls that are requested in a chat, and who may read the crawled pages of a site.
-- Rollback: DROP TABLE site_users; DROP TABLE chat_requests; ALTER TABLE install_settings DROP COLUMN chat_scrape;
--   ALTER TABLE install_settings DROP COLUMN chat_crawl; ALTER TABLE install_settings DROP COLUMN chat_crawl_pages;
--   UPDATE scrape_jobs SET status = 'failed' WHERE status = 'cancelled';
CREATE TABLE IF NOT EXISTS chat_requests ( -- nothing here starts anything until its user confirms it
    id              BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    chat_id         BIGINT        NOT NULL,
    user_id         BIGINT        NOT NULL,
    kind            VARCHAR(6)    NOT NULL, -- scrape, crawl
    url             VARCHAR(2048) NOT NULL, -- as shown and fetched. Never changed, only emptied when its page is deleted permanently
    url_hash        CHAR(64)      CHARACTER SET ascii NOT NULL,
    origin          VARCHAR(6)    NOT NULL, -- typed, answer
    run_id          BIGINT        NULL,     -- agent_runs.id of that answer
    asked_pages     INT           NULL,     -- what the user wrote, if anything
    max_pages       INT           NULL,     -- crawl only, like max_depth
    max_depth       INT           NULL,
    status          VARCHAR(9)    NOT NULL DEFAULT 'draft', -- draft, waiting (for an administrator), approved, declined, cancelled
    job_id          CHAR(32)      CHARACTER SET ascii NULL,
    started_job     TINYINT(1)    NOT NULL DEFAULT 0, -- 0: that scrape was running already, so this request must not stop it
    site_id         BIGINT        NULL,
    kept_settings   TINYINT(1)    NOT NULL DEFAULT 0, -- 1: the site was approved already, so the numbers were not used
    approved_pages  INT           NULL,     -- the numbers of the administrator
    approved_depth  INT           NULL,
    decided_by      BIGINT        NULL,
    decided_at      DATETIME      NULL,
    note            VARCHAR(500)  NULL,
    decision_seen   TINYINT(1)    NOT NULL DEFAULT 1,
    created_at      DATETIME      NOT NULL,
    confirmed_at    DATETIME      NULL,
    expires_at      DATETIME      NOT NULL, -- of a draft or a waiting request
    KEY idx_requests_chat (chat_id, id),
    KEY idx_requests_user (user_id, status),
    KEY idx_requests_status (status, expires_at),
    KEY idx_requests_url (url_hash),
    KEY idx_requests_job (job_id),
    KEY idx_requests_run (run_id),
    FOREIGN KEY (chat_id) REFERENCES chats (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS site_users ( -- who may read the pages that the crawler saved of a site
    user_id BIGINT NOT NULL,
    site_id BIGINT NOT NULL,
    PRIMARY KEY (user_id, site_id),
    KEY idx_site_users (site_id),
    FOREIGN KEY (site_id) REFERENCES crawl_sites (id) ON DELETE CASCADE
) ENGINE=InnoDB;

ALTER TABLE install_settings ADD COLUMN chat_scrape VARCHAR(8) NOT NULL DEFAULT 'everyone'; -- off, admins, everyone
ALTER TABLE install_settings ADD COLUMN chat_crawl VARCHAR(8) NOT NULL DEFAULT 'everyone';
ALTER TABLE install_settings ADD COLUMN chat_crawl_pages INT NOT NULL DEFAULT 50; -- the most a user may ask for
