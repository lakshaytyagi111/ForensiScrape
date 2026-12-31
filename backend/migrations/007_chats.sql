-- Chats with the investigator. A question with its answer is one row in agent_runs. Additive only.
-- Rollback: DELETE FROM agent_runs WHERE chat_id IS NOT NULL; ALTER TABLE agent_runs DROP COLUMN chat_id; DROP TABLE chats;
CREATE TABLE IF NOT EXISTS chats (
    id         BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id    BIGINT       NOT NULL, -- only this user may read it, admins included
    title      VARCHAR(100) NOT NULL,
    created_at DATETIME     NOT NULL,
    updated_at DATETIME     NOT NULL,
    KEY idx_chats_user (user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE agent_runs ADD COLUMN chat_id BIGINT NULL; -- NULL: a task from the admin panel
ALTER TABLE agent_runs ADD KEY idx_runs_chat (chat_id, id);
