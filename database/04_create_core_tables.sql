-- 1. Справочник регионов

CREATE TABLE core.regions (
    region_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    region_name TEXT NOT NULL UNIQUE,

    CHECK (btrim(region_name) <> '')
);


-- 2. Справочник сельскохозяйственных культур

CREATE TABLE core.crops (
    crop_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    crop_name TEXT NOT NULL UNIQUE,

    CHECK (btrim(crop_name) <> '')
);


-- 3. Справочник единиц измерения

CREATE TABLE core.units (
    unit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    unit_name TEXT NOT NULL UNIQUE,

    CHECK (btrim(unit_name) <> '')
);


-- 4. Сельскохозяйственные поля

CREATE TABLE core.fields (
    field_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    field_number TEXT NOT NULL UNIQUE,
    region_id BIGINT NOT NULL,

    CONSTRAINT fk_fields_region
        FOREIGN KEY (region_id)
        REFERENCES core.regions (region_id),

    CONSTRAINT chk_fields_number
        CHECK (btrim(field_number) <> '')
);


-- 5. Характеристики полей по сезонам

CREATE TABLE core.field_seasons (
    field_season_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    field_id BIGINT NOT NULL,
    season INTEGER NOT NULL,
    crop_id BIGINT NOT NULL,
    land_type TEXT,
    fertility_score NUMERIC,
    crop_yearold INTEGER,
    area NUMERIC NOT NULL,
    hybrid TEXT,
    reproduction TEXT,
    seed_origin TEXT,
    technology TEXT,
    yield_plan NUMERIC,
    source_raw_id BIGINT NOT NULL UNIQUE,

    CONSTRAINT fk_field_seasons_field
        FOREIGN KEY (field_id)
        REFERENCES core.fields (field_id),

    CONSTRAINT fk_field_seasons_crop
        FOREIGN KEY (crop_id)
        REFERENCES core.crops (crop_id),

    CONSTRAINT fk_field_seasons_raw
        FOREIGN KEY (source_raw_id)
        REFERENCES staging.fields_raw (raw_id),

    CONSTRAINT uq_field_season
        UNIQUE (field_id, season),

    CONSTRAINT chk_field_seasons_season
        CHECK (season BETWEEN 1900 AND 2200),

    CONSTRAINT chk_field_seasons_area
        CHECK (area > 0),

    CONSTRAINT chk_field_seasons_fertility
        CHECK (fertility_score >= 0),

    CONSTRAINT chk_field_seasons_crop_age
        CHECK (crop_yearold >= 0),

    CONSTRAINT chk_field_seasons_yield
        CHECK (yield_plan >= 0)
);


-- 6. Предшественники сельскохозяйственных культур

CREATE TABLE core.predecessors (
    field_season_id BIGINT NOT NULL,
    crop_id BIGINT NOT NULL,

    CONSTRAINT pk_predecessors
        PRIMARY KEY (field_season_id, crop_id),

    CONSTRAINT fk_predecessors_field_season
        FOREIGN KEY (field_season_id)
        REFERENCES core.field_seasons (field_season_id),

    CONSTRAINT fk_predecessors_crop
        FOREIGN KEY (crop_id)
        REFERENCES core.crops (crop_id)
);


-- 7. Агрохимические показатели почвы

CREATE TABLE core.soil_indicators (
    soil_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    field_season_id BIGINT NOT NULL UNIQUE,
    ph NUMERIC,
    humus NUMERIC,
    p2o5 NUMERIC,
    k2o NUMERIC,

    CONSTRAINT fk_soil_field_season
        FOREIGN KEY (field_season_id)
        REFERENCES core.field_seasons (field_season_id),

    CONSTRAINT chk_soil_ph
        CHECK (ph BETWEEN 0 AND 14),

    CONSTRAINT chk_soil_humus
        CHECK (humus >= 0),

    CONSTRAINT chk_soil_p2o5
        CHECK (p2o5 >= 0),

    CONSTRAINT chk_soil_k2o
        CHECK (k2o >= 0)
);


-- 8. Агротехнологические операции

CREATE TABLE core.operations (
    operation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    field_season_id BIGINT NOT NULL,
    source_work_id TEXT NOT NULL UNIQUE,
    work_type TEXT NOT NULL,
    work_subtype TEXT,
    start_date DATE NOT NULL,
    end_date DATE,
    area NUMERIC,
    main_tech TEXT,
    add_tech TEXT,
    proc_depth NUMERIC,
    source_raw_id BIGINT NOT NULL UNIQUE,

    CONSTRAINT fk_operations_field_season
        FOREIGN KEY (field_season_id)
        REFERENCES core.field_seasons (field_season_id),

    CONSTRAINT fk_operations_raw
        FOREIGN KEY (source_raw_id)
        REFERENCES staging.works_raw (raw_id),

    CONSTRAINT chk_operations_dates
        CHECK (end_date IS NULL OR end_date >= start_date),

    CONSTRAINT chk_operations_area
        CHECK (area >= 0),

    CONSTRAINT chk_operations_depth
        CHECK (proc_depth >= 0),

    CONSTRAINT chk_operations_source_id
        CHECK (btrim(source_work_id) <> '')
);


-- 9. Применение материалов

CREATE TABLE core.materials (
    material_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_id BIGINT NOT NULL,
    unit_id BIGINT NOT NULL,
    inv_item_type TEXT,
    inv_item_name TEXT NOT NULL,
    inv_item_weight NUMERIC,
    inv_item_dose NUMERIC,
    inv_item_date DATE,
    source_raw_id BIGINT NOT NULL UNIQUE,

    CONSTRAINT fk_materials_operation
        FOREIGN KEY (operation_id)
        REFERENCES core.operations (operation_id),

    CONSTRAINT fk_materials_unit
        FOREIGN KEY (unit_id)
        REFERENCES core.units (unit_id),

    CONSTRAINT fk_materials_raw
        FOREIGN KEY (source_raw_id)
        REFERENCES staging.materials_raw (raw_id),

    CONSTRAINT chk_materials_weight
        CHECK (inv_item_weight >= 0),

    CONSTRAINT chk_materials_dose
        CHECK (inv_item_dose >= 0)
);


-- 10. Фактическая урожайность

CREATE TABLE core.yields (
    yield_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_id BIGINT NOT NULL UNIQUE,
    prod_purpose TEXT,
    prod_weight NUMERIC,
    prod_dry_perc NUMERIC,
    prod_humid NUMERIC,
    prod_impur NUMERIC,
    yield_fact NUMERIC,

    CONSTRAINT fk_yields_operation
        FOREIGN KEY (operation_id)
        REFERENCES core.operations (operation_id),

    CONSTRAINT chk_yields_weight
        CHECK (prod_weight >= 0),

    CONSTRAINT chk_yields_dry
        CHECK (prod_dry_perc >= 0),

    CONSTRAINT chk_yields_humidity
        CHECK (prod_humid >= 0),

    CONSTRAINT chk_yields_impurity
        CHECK (prod_impur >= 0),

    CONSTRAINT chk_yields_fact
        CHECK (yield_fact >= 0)
);


-- 11. Региональные погодные точки

CREATE TABLE core.weather_points (
    weather_point_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    region_id BIGINT NOT NULL UNIQUE,
    latitude NUMERIC(9, 6) NOT NULL,
    longitude NUMERIC(9, 6) NOT NULL,

    CONSTRAINT fk_weather_points_region
        FOREIGN KEY (region_id)
        REFERENCES core.regions (region_id),

    CONSTRAINT chk_weather_latitude
        CHECK (latitude BETWEEN -90 AND 90),

    CONSTRAINT chk_weather_longitude
        CHECK (longitude BETWEEN -180 AND 180)
);


-- 12. Ежедневные погодные данные

CREATE TABLE core.weather_daily (
    weather_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    weather_point_id BIGINT NOT NULL,
    date DATE NOT NULL,
    temp_mean NUMERIC,
    temp_min NUMERIC,
    temp_max NUMERIC,
    precipitation_sum NUMERIC,
    source_raw_id BIGINT NOT NULL UNIQUE,

    CONSTRAINT fk_weather_daily_point
        FOREIGN KEY (weather_point_id)
        REFERENCES core.weather_points (weather_point_id),

    CONSTRAINT fk_weather_daily_raw
        FOREIGN KEY (source_raw_id)
        REFERENCES staging.weather_daily_raw (raw_id),

    CONSTRAINT uq_weather_point_date
        UNIQUE (weather_point_id, date),

    CONSTRAINT chk_weather_temp_range
        CHECK (temp_min <= temp_max),

    CONSTRAINT chk_weather_temp_mean_min
        CHECK (temp_mean >= temp_min),

    CONSTRAINT chk_weather_temp_mean_max
        CHECK (temp_mean <= temp_max),

    CONSTRAINT chk_weather_precipitation
        CHECK (precipitation_sum >= 0)
);


-- Описание назначения таблиц

COMMENT ON TABLE core.regions IS
    'Справочник регионов';

COMMENT ON TABLE core.crops IS
    'Справочник сельскохозяйственных культур и состояний угодий';

COMMENT ON TABLE core.units IS
    'Справочник единиц измерения материалов';

COMMENT ON TABLE core.fields IS
    'Сельскохозяйственные поля';

COMMENT ON TABLE core.field_seasons IS
    'Характеристики сельскохозяйственных полей по сезонам';

COMMENT ON TABLE core.predecessors IS
    'Связи полей по сезонам с культурами-предшественниками';

COMMENT ON TABLE core.soil_indicators IS
    'Агрохимические показатели почвы';

COMMENT ON TABLE core.operations IS
    'Агротехнологические операции';

COMMENT ON TABLE core.materials IS
    'Применение материалов при выполнении операций';

COMMENT ON TABLE core.yields IS
    'Показатели урожайности отдельных операций';

COMMENT ON TABLE core.weather_points IS
    'Приближённые региональные погодные точки';

COMMENT ON TABLE core.weather_daily IS
    'Ежедневные исторические погодные показатели';