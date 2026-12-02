-- Run once on installations created before the project foreign key was added.
-- The projects table must already contain the application's canonical project IDs as CHAR(36).
ALTER TABLE custom_model_costs
    ADD CONSTRAINT custom_model_costs_project_id_fkey FOREIGN KEY (project_id)
    REFERENCES projects(id) ON DELETE CASCADE ON UPDATE CASCADE;
