-- Blocked sites, hidden pages, and which pages an answer or a case entry used.
-- Rollback: DROP VIEW visible_sessions; DROP TABLE case_item_pages; DROP TABLE run_pages; DROP TABLE removed_pages;
--   DELETE FROM blocked_hosts WHERE source = 2; ALTER TABLE blocked_hosts DROP COLUMN source;
--   ALTER TABLE install_settings DROP COLUMN require_blocklist; ALTER TABLE install_settings DROP COLUMN stop_terms_for_users;
--   ALTER TABLE install_settings DROP COLUMN account_comparison; ALTER TABLE install_settings DROP COLUMN page_links_filled;
--   ALTER TABLE page_captures DROP KEY idx_captures_body; ALTER TABLE page_captures DROP KEY idx_captures_content;
-- (After it every hidden page is visible again: write down `SELECT session_id FROM removed_pages WHERE state = 'hidden'` first)
CREATE TABLE IF NOT EXISTS removed_pages ( -- no row: visible
    session_id     BIGINT       NOT NULL PRIMARY KEY, -- scraping_sessions.id
    state          VARCHAR(8)   NOT NULL, -- hidden, kept (an administrator checked it: visible), deleting, deleted
    reason         VARCHAR(12)  NOT NULL, -- report, admin, blocked_site, blocklist
    host           VARCHAR(190) NULL,     -- emptied on deletion
    url_hash       CHAR(64)     CHARACTER SET ascii NULL, -- these three only if a person judged the page: it may not come back
    body_sha256    CHAR(64)     CHARACTER SET ascii NULL,
    content_sha256 CHAR(64)     CHARACTER SET ascii NULL,
    hidden_by      BIGINT       NULL,
    hidden_at      DATETIME     NOT NULL,
    decided_by     BIGINT       NULL,
    decided_at     DATETIME     NULL,
    KEY idx_removed_state (state, hidden_at),
    KEY idx_removed_url (url_hash),
    KEY idx_removed_body (body_sha256),
    KEY idx_removed_content (content_sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS run_pages ( -- the pages an agent saw for an answer
    run_id     BIGINT NOT NULL,
    session_id BIGINT NOT NULL,
    PRIMARY KEY (run_id, session_id),
    KEY idx_run_pages (session_id),
    FOREIGN KEY (run_id) REFERENCES agent_runs (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS case_item_pages (
    item_id    BIGINT NOT NULL,
    session_id BIGINT NOT NULL,
    PRIMARY KEY (item_id, session_id),
    KEY idx_item_pages (session_id),
    FOREIGN KEY (item_id) REFERENCES case_items (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Every read of saved pages uses this view. A migration that adds a column to scraping_sessions must create it again
CREATE OR REPLACE SQL SECURITY INVOKER VIEW visible_sessions AS
SELECT s.* FROM scraping_sessions s
WHERE NOT EXISTS (SELECT 1 FROM removed_pages r WHERE r.session_id = s.id AND r.state <> 'kept');

ALTER TABLE page_captures ADD KEY idx_captures_body (body_sha256); -- to find the copies of a page
ALTER TABLE page_captures ADD KEY idx_captures_content (content_sha256);
ALTER TABLE blocked_hosts ADD COLUMN source TINYINT NOT NULL DEFAULT 1; -- 1 Ahmia, 2 uploaded, 3 both
ALTER TABLE install_settings ADD COLUMN require_blocklist TINYINT(1) NOT NULL DEFAULT 1;
ALTER TABLE install_settings ADD COLUMN stop_terms_for_users TINYINT(1) NOT NULL DEFAULT 1;
ALTER TABLE install_settings ADD COLUMN account_comparison TINYINT(1) NOT NULL DEFAULT 0;
ALTER TABLE install_settings ADD COLUMN page_links_filled TINYINT(1) NOT NULL DEFAULT 0; -- app/backfill.py sets it
-- Stays on where it is in use. Not after the first complete start, so a repeated run undoes no decision
UPDATE install_settings SET account_comparison = 1 WHERE page_links_filled = 0 AND EXISTS (SELECT 1 FROM forum_maps);
