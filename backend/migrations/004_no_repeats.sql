-- Recognise the same page under several addresses. Additive only.
-- Rollback: ALTER TABLE page_captures DROP COLUMN content_sha256; ALTER TABLE crawl_sites DROP COLUMN all_languages;
ALTER TABLE page_captures ADD COLUMN content_sha256 CHAR(64) CHARACTER SET ascii NULL; -- see Analyser.content_sha256
ALTER TABLE crawl_sites ADD COLUMN all_languages TINYINT(1) NOT NULL DEFAULT 0; -- 0: one language per page
