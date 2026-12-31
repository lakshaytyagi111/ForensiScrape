-- Evidence provenance and similarity search for scraped pages. Additive only.
-- Rollback: DROP TABLE similarity_index; DROP TABLE page_fingerprints; DROP TABLE page_captures;
CREATE TABLE IF NOT EXISTS page_captures (
    session_id        BIGINT       NOT NULL PRIMARY KEY, -- scraping_sessions.id
    host              VARCHAR(255) NOT NULL,
    fetched_at        DATETIME(3)  NOT NULL,             -- UTC
    body_sha256       CHAR(64)     NOT NULL,             -- of the exact bytes received
    body_bytes        INT          NOT NULL,
    charset           VARCHAR(40)  NOT NULL,             -- used to decode the body
    is_exact          TINYINT(1)   NOT NULL,             -- 1: saved HTML encoded with charset gives body_sha256
    response_headers  MEDIUMTEXT   NOT NULL,             -- JSON list of [name, value] in received order
    extractor_version INT          NOT NULL,
    dom_signature     VARBINARY(512) NULL,               -- MinHash; NULL when the page is too small to compare
    text_signature    VARBINARY(512) NULL,
    KEY idx_captures_host (host)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Readable values, kept as evidence. Searching goes through similarity_index.
CREATE TABLE IF NOT EXISTS page_fingerprints (
    session_id BIGINT       NOT NULL,
    kind       VARCHAR(20)  NOT NULL, -- form, asset, pgp, crypto, email
    value      VARCHAR(190) NOT NULL,
    PRIMARY KEY (session_id, kind, value)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Hash index: "which hosts had this signature band or value?" One row per bucket and host, so
-- scraping an unchanged site again adds nothing. The rows of a bucket are stored side by side.
CREATE TABLE IF NOT EXISTS similarity_index (
    bucket     BIGINT UNSIGNED NOT NULL, -- fingerprint.bucket(kind, value)
    host_hash  BIGINT UNSIGNED NOT NULL, -- fingerprint.bucket('host', host)
    session_id BIGINT          NOT NULL, -- latest page of that host in this bucket
    PRIMARY KEY (bucket, host_hash)
) ENGINE=InnoDB;
