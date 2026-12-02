CREATE TABLE IF NOT EXISTS custom_model_costs (
    id CHAR(36) PRIMARY KEY,
    project_id CHAR(36) NOT NULL,
    provider VARCHAR(512) NOT NULL,
    model VARCHAR(2048) NOT NULL,
    costs JSON NOT NULL,
    created_at VARCHAR(32) NOT NULL,
    updated_at VARCHAR(32) NOT NULL,
    UNIQUE KEY custom_model_costs_project_model (project_id,provider,model),
    CONSTRAINT custom_model_costs_project_id_fkey FOREIGN KEY (project_id)
        REFERENCES projects(id) ON DELETE CASCADE ON UPDATE CASCADE
);
