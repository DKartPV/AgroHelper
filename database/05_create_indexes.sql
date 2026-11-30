-- Индексы основных таблиц

CREATE INDEX IF NOT EXISTS idx_fields_region
    ON core.fields (region_id);

CREATE INDEX IF NOT EXISTS idx_field_seasons_season
    ON core.field_seasons (season);

CREATE INDEX IF NOT EXISTS idx_field_seasons_crop_season
    ON core.field_seasons (crop_id, season);

CREATE INDEX IF NOT EXISTS idx_predecessors_crop
    ON core.predecessors (crop_id);

CREATE INDEX IF NOT EXISTS idx_operations_field_season_date
    ON core.operations (field_season_id, start_date);

CREATE INDEX IF NOT EXISTS idx_materials_operation
    ON core.materials (operation_id);

CREATE INDEX IF NOT EXISTS idx_materials_unit
    ON core.materials (unit_id);


-- Индексы служебных таблиц

CREATE INDEX IF NOT EXISTS idx_import_batches_user
    ON system.import_batches (user_id);

CREATE INDEX IF NOT EXISTS idx_validation_errors_batch_status
    ON system.validation_errors (batch_id, status);

CREATE INDEX IF NOT EXISTS idx_audit_log_user_date
    ON system.audit_log (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_log_batch
    ON system.audit_log (batch_id);