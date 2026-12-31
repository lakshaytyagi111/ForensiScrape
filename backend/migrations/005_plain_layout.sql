-- Second layout signature, without CSS class names. Additive only.
-- Rollback: ALTER TABLE page_captures DROP COLUMN plain_signature;
ALTER TABLE page_captures ADD COLUMN plain_signature VARBINARY(512) NULL; -- NULL: not calculated yet. Empty: page too small
