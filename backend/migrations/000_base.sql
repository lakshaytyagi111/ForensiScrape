-- The original tables. Their definition was lost, so this was rebuilt on 2026-12-30 from every
-- query in the git history: the columns are certain, the types, keys and indexes are new choices.
-- On a database that already has these tables, nothing here changes them.
-- Rollback: none. Dropping these tables deletes all data.
CREATE TABLE IF NOT EXISTS roles (
    id   BIGINT      NOT NULL AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(50) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Registration uses role 1. To make an administrator: UPDATE users SET role_id = 2 WHERE username = '...'
INSERT INTO roles (id, name)
SELECT * FROM (SELECT 1 AS id, 'user' AS name UNION ALL SELECT 2, 'admin' UNION ALL SELECT 3, 'LEA') AS initial
WHERE NOT EXISTS (SELECT 1 FROM roles);

CREATE TABLE IF NOT EXISTS users (
    id            BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE,
    email         VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role_id       BIGINT       NOT NULL DEFAULT 1,
    created_at    DATETIME     NOT NULL,
    is_active     TINYINT(1)   NOT NULL DEFAULT 1,
    FOREIGN KEY (role_id) REFERENCES roles (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_settings (
    user_id               BIGINT      NOT NULL PRIMARY KEY,
    theme                 VARCHAR(10) NOT NULL DEFAULT 'light',
    language              VARCHAR(10) NOT NULL DEFAULT 'en',
    notifications_enabled TINYINT(1)  NOT NULL DEFAULT 1,
    created_at            DATETIME    NOT NULL,
    updated_at            DATETIME    NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS api_keys (
    id         BIGINT      NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id    BIGINT      NOT NULL,
    api_key    VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL UNIQUE, -- upper and lower case differ
    created_at DATETIME    NOT NULL,
    expires_at DATETIME    NOT NULL,
    is_revoked TINYINT(1)  NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_gemini_api_keys (
    id                   BIGINT      NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id              BIGINT      NOT NULL,
    key_name             VARCHAR(100) NULL,
    encrypted_api_key    TEXT        NOT NULL,
    encryption_algorithm VARCHAR(50) NOT NULL,
    key_hash             VARCHAR(128) NOT NULL,
    key_preview          VARCHAR(64) NOT NULL,
    created_at           DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active            TINYINT(1)  NOT NULL DEFAULT 1,
    FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS request_logs (
    id          BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id     BIGINT       NULL, -- no foreign key: the log outlives the user
    ip_address  VARCHAR(45)  NULL,
    user_agent  VARCHAR(255) NULL,
    endpoint    VARCHAR(100) NOT NULL,
    method      VARCHAR(10)  NOT NULL,
    timestamp   DATETIME     NOT NULL,
    status_code SMALLINT     NOT NULL,
    KEY idx_logs_time (timestamp)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scraping_sessions (
    id              BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id         BIGINT        NOT NULL,
    api_key_id      BIGINT        NULL,
    original_url    VARCHAR(2048) NOT NULL,
    final_url       VARCHAR(2048) NOT NULL,
    title           VARCHAR(500)  NULL,
    status_code     SMALLINT      NULL,
    response_error  TEXT          NULL,
    favicon_url     VARCHAR(2048) NULL,
    soup_data       MEDIUMTEXT    NULL, -- base64 of gzip of the page
    soup_compressed TINYINT(1)    NOT NULL DEFAULT 0,
    gemini_analysis JSON          NULL,
    content_summary JSON          NULL,
    scraped_at      DATETIME      NOT NULL,
    created_at      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id), -- evidence blocks deleting a user; deactivate instead
    FOREIGN KEY (api_key_id) REFERENCES api_keys (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scraped_emails (
    id         BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    session_id BIGINT       NOT NULL,
    email      VARCHAR(320) NOT NULL,
    email_type VARCHAR(10)  NOT NULL, -- regular, maybe
    KEY idx_emails_email (email),
    FOREIGN KEY (session_id) REFERENCES scraping_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scraped_crypto_addresses (
    id          BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    session_id  BIGINT       NOT NULL,
    address     VARCHAR(190) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    crypto_type VARCHAR(20)  NOT NULL,
    KEY idx_crypto_address (address),
    FOREIGN KEY (session_id) REFERENCES scraping_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scraped_images (
    id         BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    session_id BIGINT        NOT NULL,
    image_url  VARCHAR(2048) NOT NULL,
    alt_text   VARCHAR(500)  NULL,
    image_type VARCHAR(20)   NULL,
    FOREIGN KEY (session_id) REFERENCES scraping_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scraped_urls (
    id         BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    session_id BIGINT        NOT NULL,
    url        VARCHAR(2048) NOT NULL,
    url_text   VARCHAR(500)  NULL,
    url_type   VARCHAR(20)   NOT NULL, -- internal, external
    FOREIGN KEY (session_id) REFERENCES scraping_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scraped_redirects (
    id             BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    session_id     BIGINT        NOT NULL,
    redirect_url   VARCHAR(2048) NOT NULL,
    redirect_order INT           NOT NULL,
    FOREIGN KEY (session_id) REFERENCES scraping_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
