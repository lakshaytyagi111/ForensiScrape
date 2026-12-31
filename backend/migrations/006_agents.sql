-- Agents: queue, proposals, settings, and the forum rules a person approved. Additive only.
-- Rollback: DROP TABLE agent_runs, agent_settings, forum_maps; ALTER TABLE crawl_sites DROP COLUMN priority;
CREATE TABLE IF NOT EXISTS agent_settings ( -- always exactly one row
    id               TINYINT      NOT NULL PRIMARY KEY,
    enabled          TINYINT(1)   NOT NULL DEFAULT 0,
    auto_triage      TINYINT(1)   NOT NULL DEFAULT 0, -- queue new sites without a category
    auto_forums      TINYINT(1)   NOT NULL DEFAULT 0, -- queue crawled sites of category "forum" without rules
    model            VARCHAR(190) NOT NULL DEFAULT 'gemma4:e4b',
    max_runs_per_day INT          NOT NULL DEFAULT 200,
    runs_day         DATE         NULL,
    runs_today       INT          NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO agent_settings (id) VALUES (1);

CREATE TABLE IF NOT EXISTS agent_runs ( -- one task of one agent, with the proposal it led to
    id             BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    agent          VARCHAR(20)  NOT NULL,
    subject        VARCHAR(500) NOT NULL, -- readable, also used to avoid asking twice
    input          JSON         NOT NULL,
    status         VARCHAR(10)  NOT NULL DEFAULT 'queued', -- queued, running, proposed, approved, rejected, failed, cancelled
    requested_by   BIGINT       NULL,     -- users.id. NULL: planned by the orchestrator
    attempts       INT          NOT NULL DEFAULT 0,
    claim_token    CHAR(32)     NULL,
    lease_until    DATETIME     NULL,
    model          VARCHAR(190) NULL,
    prompt_version CHAR(12)     NULL,     -- hash of the rules, context and skills used
    steps          MEDIUMTEXT   NULL,     -- JSON log: what was looked up, refused or asked again
    tokens_in      INT          NOT NULL DEFAULT 0,
    tokens_out     INT          NOT NULL DEFAULT 0,
    output         MEDIUMTEXT   NULL,     -- JSON, after all checks
    error          VARCHAR(500) NULL,
    created_at     DATETIME     NOT NULL,
    finished_at    DATETIME     NULL,
    decided_by     BIGINT       NULL,
    decided_at     DATETIME     NULL,
    decision_note  VARCHAR(500) NULL,
    expires_at     DATETIME     NULL,     -- deleted then, unless approved. For results about people
    KEY idx_runs_status (status, id),
    KEY idx_runs_claim (claim_token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS forum_maps ( -- where a forum shows its posts. No users or posts are stored here
    host        VARCHAR(190) CHARACTER SET ascii NOT NULL PRIMARY KEY,
    software    VARCHAR(20)  NOT NULL,
    rules       JSON         NOT NULL, -- CSS selectors: post, username, date
    run_id      BIGINT       NOT NULL,
    approved_by BIGINT       NOT NULL,
    approved_at DATETIME     NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE crawl_sites ADD COLUMN priority VARCHAR(6) NULL; -- low, medium, high
