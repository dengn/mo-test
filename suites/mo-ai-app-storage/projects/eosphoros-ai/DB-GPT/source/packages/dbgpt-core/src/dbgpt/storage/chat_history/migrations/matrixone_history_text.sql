ALTER TABLE chat_history MODIFY COLUMN summary LONGTEXT NOT NULL COMMENT 'Conversation record summary';
ALTER TABLE chat_history MODIFY COLUMN messages LONGTEXT NULL COMMENT 'Conversation details';
ALTER TABLE chat_history MODIFY COLUMN message_ids LONGTEXT NULL COMMENT 'Message ids, split by comma';
ALTER TABLE chat_history_message MODIFY COLUMN message_detail LONGTEXT NULL COMMENT 'Message details, json format';
