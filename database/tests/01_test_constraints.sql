BEGIN;

DO $$
DECLARE
    v_user_id BIGINT;
    v_batch_id BIGINT;
    v_raw_id BIGINT;
    v_region_id BIGINT;
    v_crop_id BIGINT;
    v_field_id BIGINT;
    v_field_season_id BIGINT;
    v_work_batch_id BIGINT;
    v_work_raw_id BIGINT;
    v_operation_id BIGINT;
    v_material_batch_id BIGINT;
    v_material_raw_id BIGINT;
    v_unit_id BIGINT;
    v_weather_batch_id BIGINT;
    v_weather_raw_id BIGINT;
    v_weather_point_id BIGINT;

BEGIN

    -- Подготовка тестовых данных

    INSERT INTO system.users (
        username,
        password_hash,
        role
    )
    VALUES (
        '__test_admin__',
        'test_hash',
        'admin'
    )
    RETURNING user_id INTO v_user_id;


    INSERT INTO system.import_batches (
        user_id,
        source_name,
        source_type
    )
    VALUES (
        v_user_id,
        'test_fields.csv',
        'fields'
    )
    RETURNING batch_id INTO v_batch_id;


    INSERT INTO staging.fields_raw (
        batch_id,
        source_row_number
    )
    VALUES (
        v_batch_id,
        1
    )
    RETURNING raw_id INTO v_raw_id;


    INSERT INTO core.regions (
        region_name
    )
    VALUES (
        '__test_region__'
    )
    RETURNING region_id INTO v_region_id;


    INSERT INTO core.crops (
        crop_name
    )
    VALUES (
        '__test_crop__'
    )
    RETURNING crop_id INTO v_crop_id;


    INSERT INTO core.fields (
        field_number,
        region_id
    )
    VALUES (
        '__test_field__',
        v_region_id
    )
    RETURNING field_id INTO v_field_id;


    -- Тест 1. Некорректная роль пользователя

    BEGIN

        INSERT INTO system.users (
            username,
            password_hash,
            role
        )
        VALUES (
            '__test_invalid_user__',
            'test_hash',
            'unknown'
        );

        RAISE EXCEPTION
            'FAIL 01: некорректная роль принята';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 01: некорректная роль отклонена';
    END;


    -- Тест 2. Дублирование номера поля

    BEGIN

        INSERT INTO core.fields (
            field_number,
            region_id
        )
        VALUES (
            '__test_field__',
            v_region_id
        );

        RAISE EXCEPTION
            'FAIL 02: дубликат поля принят';

    EXCEPTION
        WHEN unique_violation THEN
            RAISE NOTICE
                'PASS 02: дубликат поля отклонён';
    END;


    -- Тест 3. Отрицательная площадь

    BEGIN

        INSERT INTO core.field_seasons (
            field_id,
            season,
            crop_id,
            area,
            source_raw_id
        )
        VALUES (
            v_field_id,
            2024,
            v_crop_id,
            -100,
            v_raw_id
        );

        RAISE EXCEPTION
            'FAIL 03: отрицательная площадь принята';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 03: отрицательная площадь отклонена';
    END;


    -- Тест 4. Корректная запись поля в сезоне

    INSERT INTO core.field_seasons (
        field_id,
        season,
        crop_id,
        area,
        source_raw_id
    )
    VALUES (
        v_field_id,
        2024,
        v_crop_id,
        150,
        v_raw_id
    )
    RETURNING field_season_id
        INTO v_field_season_id;

    RAISE NOTICE
        'PASS 04: корректное поле в сезоне создано';


    -- Тест 5. Некорректный показатель pH

    BEGIN

        INSERT INTO core.soil_indicators (
            field_season_id,
            ph
        )
        VALUES (
            v_field_season_id,
            25
        );

        RAISE EXCEPTION
            'FAIL 05: некорректный pH принят';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 05: некорректный pH отклонён';
    END;


    -- Тест 6. Допустимые пропуски показателей почвы

    INSERT INTO core.soil_indicators (
        field_season_id,
        ph,
        humus,
        p2o5,
        k2o
    )
    VALUES (
        v_field_season_id,
        NULL,
        NULL,
        NULL,
        NULL
    );

    RAISE NOTICE
        'PASS 06: отсутствующие показатели почвы разрешены';


    -- Подготовка исходной операции

    INSERT INTO system.import_batches (
        user_id,
        source_name,
        source_type
    )
    VALUES (
        v_user_id,
        'test_works.csv',
        'works'
    )
    RETURNING batch_id INTO v_work_batch_id;


    INSERT INTO staging.works_raw (
        batch_id,
        source_row_number
    )
    VALUES (
        v_work_batch_id,
        1
    )
    RETURNING raw_id INTO v_work_raw_id;


    -- Тест 7. Некорректная последовательность дат

    BEGIN

        INSERT INTO core.operations (
            field_season_id,
            source_work_id,
            work_type,
            start_date,
            end_date,
            source_raw_id
        )
        VALUES (
            v_field_season_id,
            '__test_work__',
            'Уборка',
            DATE '2024-08-20',
            DATE '2024-08-10',
            v_work_raw_id
        );

        RAISE EXCEPTION
            'FAIL 07: некорректные даты приняты';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 07: некорректные даты отклонены';
    END;


    -- Тест 8. Несуществующее поле в сезоне

    BEGIN

        INSERT INTO core.operations (
            field_season_id,
            source_work_id,
            work_type,
            start_date,
            source_raw_id
        )
        VALUES (
            -1,
            '__test_work__',
            'Уборка',
            DATE '2024-08-20',
            v_work_raw_id
        );

        RAISE EXCEPTION
            'FAIL 08: нарушенный внешний ключ принят';

    EXCEPTION
        WHEN foreign_key_violation THEN
            RAISE NOTICE
                'PASS 08: нарушенный внешний ключ отклонён';
    END;


    -- Тест 9. Допустимое отсутствие даты окончания

    INSERT INTO core.operations (
        field_season_id,
        source_work_id,
        work_type,
        start_date,
        end_date,
        source_raw_id
    )
    VALUES (
        v_field_season_id,
        '__test_work__',
        'Уборка',
        DATE '2024-08-20',
        NULL,
        v_work_raw_id
    )
    RETURNING operation_id INTO v_operation_id;

    RAISE NOTICE
        'PASS 09: отсутствие даты окончания разрешено';


    -- Подготовка исходных материалов

    INSERT INTO system.import_batches (
        user_id,
        source_name,
        source_type
    )
    VALUES (
        v_user_id,
        'test_materials.csv',
        'materials'
    )
    RETURNING batch_id INTO v_material_batch_id;


    INSERT INTO staging.materials_raw (
        batch_id,
        source_row_number
    )
    VALUES (
        v_material_batch_id,
        1
    )
    RETURNING raw_id INTO v_material_raw_id;


    INSERT INTO core.units (
        unit_name
    )
    VALUES (
        '__test_kg__'
    )
    RETURNING unit_id INTO v_unit_id;


    -- Тест 10. Отрицательное количество материала

    BEGIN

        INSERT INTO core.materials (
            operation_id,
            unit_id,
            inv_item_name,
            inv_item_weight,
            source_raw_id
        )
        VALUES (
            v_operation_id,
            v_unit_id,
            '__test_material__',
            -50,
            v_material_raw_id
        );

        RAISE EXCEPTION
            'FAIL 10: отрицательное количество принято';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 10: отрицательное количество отклонено';
    END;


    -- Подготовка погодных данных

    INSERT INTO system.import_batches (
        user_id,
        source_name,
        source_type
    )
    VALUES (
        v_user_id,
        'test_weather.csv',
        'weather'
    )
    RETURNING batch_id INTO v_weather_batch_id;


    INSERT INTO staging.weather_daily_raw (
        batch_id,
        source_row_number
    )
    VALUES (
        v_weather_batch_id,
        1
    )
    RETURNING raw_id INTO v_weather_raw_id;


    INSERT INTO core.weather_points (
        region_id,
        latitude,
        longitude
    )
    VALUES (
        v_region_id,
        51.672,
        39.1843
    )
    RETURNING weather_point_id
        INTO v_weather_point_id;


    -- Тест 11. Некорректный диапазон температур

    BEGIN

        INSERT INTO core.weather_daily (
            weather_point_id,
            date,
            temp_mean,
            temp_min,
            temp_max,
            precipitation_sum,
            source_raw_id
        )
        VALUES (
            v_weather_point_id,
            DATE '2024-08-20',
            20,
            25,
            15,
            0,
            v_weather_raw_id
        );

        RAISE EXCEPTION
            'FAIL 11: некорректные температуры приняты';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 11: некорректные температуры отклонены';
    END;


    -- Тест 12. Отрицательное количество осадков

    BEGIN

        INSERT INTO core.weather_daily (
            weather_point_id,
            date,
            temp_mean,
            temp_min,
            temp_max,
            precipitation_sum,
            source_raw_id
        )
        VALUES (
            v_weather_point_id,
            DATE '2024-08-20',
            20,
            15,
            25,
            -10,
            v_weather_raw_id
        );

        RAISE EXCEPTION
            'FAIL 12: отрицательные осадки приняты';

    EXCEPTION
        WHEN check_violation THEN
            RAISE NOTICE
                'PASS 12: отрицательные осадки отклонены';
    END;


    RAISE NOTICE '------------------------------';
    RAISE NOTICE 'Все 12 тестов успешно пройдены';
    RAISE NOTICE '------------------------------';

END $$;

ROLLBACK;