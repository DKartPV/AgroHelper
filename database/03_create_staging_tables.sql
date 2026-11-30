BEGIN;

CREATE TABLE staging.fields_raw (
    raw_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    source_row_number INTEGER NOT NULL,

    field TEXT,
    region TEXT,
    land_type TEXT,
    fertility_score TEXT,
    season TEXT,
    crop TEXT,
    crop_predecessor TEXT,
    crop_yearold TEXT,
    area TEXT,
    hybrid TEXT,
    reproduction TEXT,
    seed_origin TEXT,
    technology TEXT,
    yield_plan TEXT,
    p2o5 TEXT,
    k2o TEXT,
    humus TEXT,
    ph TEXT,

    validation_status VARCHAR(20) NOT NULL DEFAULT 'pending',

    CONSTRAINT fk_fields_raw_batch
        FOREIGN KEY (batch_id)
        REFERENCES system.import_batches (batch_id),

    CONSTRAINT uq_fields_raw_row
        UNIQUE (batch_id, source_row_number),

    CONSTRAINT chk_fields_raw_row
        CHECK (source_row_number > 0),

    CONSTRAINT chk_fields_raw_status
        CHECK (validation_status IN (
            'pending',
            'valid',
            'warning',
            'error'
        ))
);


CREATE TABLE staging.works_raw (
    raw_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    source_row_number INTEGER NOT NULL,

    season TEXT,
    field TEXT,
    work_type TEXT,
    work_subtype TEXT,
    start_date TEXT,
    end_date TEXT,
    area TEXT,
    main_tech TEXT,
    add_tech TEXT,
    mech TEXT,
    proc_depth TEXT,
    prod_purpose TEXT,
    prod_weight TEXT,
    prod_dry_perc TEXT,
    prod_humid TEXT,
    prod_impur TEXT,
    yield_fact TEXT,
    work_id TEXT,

    validation_status VARCHAR(20) NOT NULL DEFAULT 'pending',

    CONSTRAINT fk_works_raw_batch
        FOREIGN KEY (batch_id)
        REFERENCES system.import_batches (batch_id),

    CONSTRAINT uq_works_raw_row
        UNIQUE (batch_id, source_row_number),

    CONSTRAINT chk_works_raw_row
        CHECK (source_row_number > 0),

    CONSTRAINT chk_works_raw_status
        CHECK (validation_status IN (
            'pending',
            'valid',
            'warning',
            'error'
        ))
);


CREATE TABLE staging.materials_raw (
    raw_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    source_row_number INTEGER NOT NULL,

    field TEXT,
    inv_item_type TEXT,
    inv_item_name TEXT,
    inv_item_weight TEXT,
    inv_item_unit TEXT,
    inv_item_dose TEXT,
    inv_item_date TEXT,
    work_id TEXT,

    validation_status VARCHAR(20) NOT NULL DEFAULT 'pending',

    CONSTRAINT fk_materials_raw_batch
        FOREIGN KEY (batch_id)
        REFERENCES system.import_batches (batch_id),

    CONSTRAINT uq_materials_raw_row
        UNIQUE (batch_id, source_row_number),

    CONSTRAINT chk_materials_raw_row
        CHECK (source_row_number > 0),

    CONSTRAINT chk_materials_raw_status
        CHECK (validation_status IN (
            'pending',
            'valid',
            'warning',
            'error'
        ))
);


CREATE TABLE staging.weather_daily_raw (
    raw_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id BIGINT NOT NULL,
    source_row_number INTEGER NOT NULL,

    date TEXT,
    temp_mean TEXT,
    temp_min TEXT,
    temp_max TEXT,
    precipitation_sum TEXT,
    region TEXT,

    validation_status VARCHAR(20) NOT NULL DEFAULT 'pending',

    CONSTRAINT fk_weather_raw_batch
        FOREIGN KEY (batch_id)
        REFERENCES system.import_batches (batch_id),

    CONSTRAINT uq_weather_raw_row
        UNIQUE (batch_id, source_row_number),

    CONSTRAINT chk_weather_raw_row
        CHECK (source_row_number > 0),

    CONSTRAINT chk_weather_raw_status
        CHECK (validation_status IN (
            'pending',
            'valid',
            'warning',
            'error'
        ))
);


COMMENT ON TABLE staging.fields_raw IS
    'Исходные характеристики сельскохозяйственных полей';

COMMENT ON TABLE staging.works_raw IS
    'Исходные агротехнологические операции';

COMMENT ON TABLE staging.materials_raw IS
    'Исходные сведения о применении материалов';

COMMENT ON TABLE staging.weather_daily_raw IS
    'Исходные ежедневные погодные данные';

COMMIT;