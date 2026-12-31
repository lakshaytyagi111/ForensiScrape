-- Embedded files ("data:" addresses) are taken out of a page before it is saved. Additive only.
-- Rollback: ALTER TABLE page_captures DROP COLUMN removed_data; ALTER TABLE page_captures DROP COLUMN saved_sha256;
ALTER TABLE page_captures ADD COLUMN removed_data INT NOT NULL DEFAULT 0; -- embedded files replaced before saving
ALTER TABLE page_captures ADD COLUMN saved_sha256 CHAR(64) NULL;          -- of the saved text in UTF-8, NULL for older pages
