-- Accounts managed in the panel, settings of the installation, and one log of what administrators change.
-- Rollback: UPDATE users SET email = CONCAT('user-', id, '@invalid') WHERE email IS NULL;
--   ALTER TABLE users MODIFY email VARCHAR(255) NOT NULL; ALTER TABLE users DROP COLUMN session_version;
--   DELETE FROM users WHERE username = '(deleted)'; DROP TABLE setup_links, install_settings;
--   ALTER TABLE crawl_log DROP COLUMN actor; ALTER TABLE crawl_log DROP COLUMN area;
CREATE TABLE IF NOT EXISTS install_settings ( -- always exactly one row
    id                TINYINT       NOT NULL PRIMARY KEY,
    registration_open TINYINT(1)    NOT NULL DEFAULT 0,
    operator_name     VARCHAR(200)  NOT NULL DEFAULT '',
    operator_contact  VARCHAR(200)  NOT NULL DEFAULT '',
    abuse_contact     VARCHAR(200)  NOT NULL DEFAULT '',
    purpose           VARCHAR(2000) NOT NULL DEFAULT ''
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT IGNORE INTO install_settings (id) VALUES (1);

ALTER TABLE users ADD COLUMN session_version INT NOT NULL DEFAULT 0; -- raising it ends every login of the user
ALTER TABLE users MODIFY email VARCHAR(255) NULL;

CREATE TABLE IF NOT EXISTS setup_links (
    user_id      BIGINT      NOT NULL PRIMARY KEY, -- one per user; a new one replaces the old
    token_sha256 BINARY(32)  NOT NULL UNIQUE,
    expires_at   DATETIME    NOT NULL,
    created_by   BIGINT      NULL                  -- NULL: made on the server
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE crawl_log ADD COLUMN actor VARCHAR(50) NULL; -- the name at that time; it stays when the user is gone
ALTER TABLE crawl_log ADD COLUMN area VARCHAR(12) NOT NULL DEFAULT 'crawler';
UPDATE crawl_log l JOIN users u ON u.id = l.user_id SET l.actor = u.username WHERE l.actor IS NULL;

-- Owns the pages of deleted users. Brackets are not allowed in user names, so nobody can register it
INSERT IGNORE INTO users (username, email, password_hash, role_id, created_at, is_active)
SELECT '(deleted)', NULL, '!', id, NOW(), 0 FROM roles WHERE name = 'user';
