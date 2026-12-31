-- Site directory and crawler. Additive only.
-- Rollback: DROP TABLE crawl_log, crawl_captures, crawl_links, crawl_pages, crawl_sites, crawler_settings;
CREATE TABLE IF NOT EXISTS crawler_settings ( -- always exactly one row
    id                   TINYINT    NOT NULL PRIMARY KEY,
    enabled              TINYINT(1) NOT NULL DEFAULT 0,
    active_from          TINYINT    NULL, -- hour in database time, both NULL: all day
    active_to            TINYINT    NULL,
    max_requests_per_day INT        NOT NULL DEFAULT 2000,
    requests_day         DATE       NULL,
    requests_today       INT        NOT NULL DEFAULT 0,
    stop_terms           TEXT       NOT NULL -- one per line, see crawl_rules.has_stop_term
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO crawler_settings (id, stop_terms) VALUES (1,
'child porn\nchildporn\nchild sex\ncsam\njailbait\npedo\npedophile\npaedophile\npreteen\nunderage sex\nlolita');

CREATE TABLE IF NOT EXISTS crawl_sites (
    id                BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    host              VARCHAR(190)  CHARACTER SET ascii NOT NULL UNIQUE, -- with the port, if unusual
    start_url         VARCHAR(2048) NOT NULL,
    status            VARCHAR(12)   NOT NULL, -- discovered, approved, paused, blocked
    status_reason     VARCHAR(255)  NULL,
    title             VARCHAR(255)  NULL,
    link_text         VARCHAR(255)  NULL,     -- how the first page that mentioned it called it
    category          VARCHAR(50)   NULL,
    notes             TEXT          NULL,
    linked_from       INT           NOT NULL DEFAULT 0, -- number of crawled sites that link to it
    max_depth         INT           NOT NULL DEFAULT 2,
    max_pages         INT           NOT NULL DEFAULT 100,
    delay_seconds     INT           NOT NULL DEFAULT 15,
    recrawl_hours     INT           NOT NULL DEFAULT 0, -- 0: once
    respect_robots    TINYINT(1)    NOT NULL DEFAULT 1,
    robots_txt        MEDIUMTEXT    NULL,
    robots_fetched_at DATETIME      NULL,
    failures          INT           NOT NULL DEFAULT 0, -- in a row
    last_error        VARCHAR(255)  NULL,
    last_success_at   DATETIME      NULL,
    next_request_at   DATETIME      NULL,     -- no request before this. NULL: nothing to do
    claim_token       CHAR(32)      NULL,     -- held during a request: one at a time per site
    lease_until       DATETIME      NULL,
    approved_by       BIGINT        NULL,     -- users.id, owner of the saved sessions
    created_at        DATETIME      NOT NULL,
    KEY idx_sites_due (status, next_request_at),
    KEY idx_sites_claim (claim_token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS crawl_pages (
    id              BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    site_id         BIGINT        NOT NULL,
    url             VARCHAR(2048) NOT NULL,
    url_hash        CHAR(64)      CHARACTER SET ascii NOT NULL UNIQUE,
    depth           INT           NOT NULL,
    status          VARCHAR(10)   NOT NULL DEFAULT 'queued', -- queued, done, failed, skipped
    attempts        INT           NOT NULL DEFAULT 0,
    last_error      VARCHAR(255)  NULL,
    next_fetch_at   DATETIME      NULL,
    fetched_at      DATETIME      NULL,
    last_sha256     CHAR(64)      NULL,
    last_session_id BIGINT        NULL,
    KEY idx_pages_due (site_id, next_fetch_at),
    FOREIGN KEY (site_id) REFERENCES crawl_sites (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS crawl_captures ( -- one row per saved version of a page
    session_id BIGINT NOT NULL PRIMARY KEY,   -- scraping_sessions.id
    page_id    BIGINT NOT NULL,
    KEY idx_captures_page (page_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS crawl_links ( -- which site mentions which
    from_site_id  BIGINT   NOT NULL,
    to_site_id    BIGINT   NOT NULL,
    first_seen_at DATETIME NOT NULL,
    PRIMARY KEY (from_site_id, to_site_id),
    KEY idx_links_to (to_site_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS crawl_log ( -- who changed what
    id      BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    at      DATETIME     NOT NULL,
    user_id BIGINT       NULL, -- NULL: the crawler itself
    action  VARCHAR(500) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
