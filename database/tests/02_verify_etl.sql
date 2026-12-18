-- Сверка первичной публикации AgroHelper. Все проверки должны вернуть 0.
WITH publication AS (
    SELECT b.source_type, b.status, b.batch_id, a.new_values
    FROM system.import_batches b
    LEFT JOIN system.audit_log a ON a.batch_id=b.batch_id
        AND a.action='load_core' AND a.result='success'
    WHERE b.status <> 'failed'
), checks AS (
    SELECT 'Пакеты без итогового статуса или аудита' AS test,
           count(*) FILTER (WHERE status NOT IN ('completed','partial') OR new_values IS NULL)
           + abs(count(*)-4) + abs(count(DISTINCT source_type)-4) AS errors
    FROM publication
    UNION ALL
    SELECT 'Расхождения по полям', count(*)
    FROM staging.fields_raw r LEFT JOIN core.field_seasons s ON s.source_raw_id=r.raw_id
    WHERE (r.validation_status IN ('valid','warning')) <> (s.field_season_id IS NOT NULL)
    UNION ALL
    SELECT 'Расхождения по материалам', count(*)
    FROM staging.materials_raw r LEFT JOIN core.materials m ON m.source_raw_id=r.raw_id
    WHERE (r.validation_status IN ('valid','warning')) <> (m.material_id IS NOT NULL)
    UNION ALL
    SELECT 'Расхождения по погоде', count(*)
    FROM staging.weather_daily_raw r LEFT JOIN core.weather_daily w ON w.source_raw_id=r.raw_id
    WHERE (r.validation_status IN ('valid','warning')) <> (w.weather_id IS NOT NULL)
    UNION ALL
    SELECT 'Операции с ошибками или неверным полем и сезоном', count(*)
    FROM core.operations o JOIN staging.works_raw r ON r.raw_id=o.source_raw_id
    JOIN core.field_seasons s USING (field_season_id) JOIN core.fields f USING (field_id)
    WHERE r.validation_status NOT IN ('valid','warning')
       OR trim(r.field) IS DISTINCT FROM f.field_number OR trim(r.season) IS DISTINCT FROM s.season::text
       OR trim(r.work_id) IS DISTINCT FROM o.source_work_id
    UNION ALL
    SELECT 'Пропущенные операции без основания', count(*)
    FROM staging.works_raw r LEFT JOIN core.operations o ON o.source_raw_id=r.raw_id
    WHERE o.operation_id IS NULL AND r.validation_status <> 'error'
      AND NOT EXISTS (SELECT 1 FROM system.validation_errors e
          WHERE e.batch_id=r.batch_id AND e.source_row_number=r.source_row_number AND e.rule_code='DQ-08')
    UNION ALL
    SELECT 'Ошибочные связи материалов', count(*)
    FROM core.materials m JOIN staging.materials_raw r ON r.raw_id=m.source_raw_id
    JOIN core.operations o USING (operation_id) JOIN core.field_seasons s USING (field_season_id)
    JOIN core.fields f USING (field_id)
    WHERE trim(r.work_id) IS DISTINCT FROM o.source_work_id OR trim(r.field) IS DISTINCT FROM f.field_number
    UNION ALL
    SELECT 'Расхождения по уборке', count(*)
    FROM core.operations o LEFT JOIN core.yields y USING (operation_id)
    WHERE (lower(o.work_type)='уборка') <> (y.yield_id IS NOT NULL)
    UNION ALL
    SELECT 'Публикация сомнительных столбцов почвы', count(*)
    FROM core.soil_indicators i JOIN core.field_seasons s USING (field_season_id)
    JOIN staging.fields_raw r ON r.raw_id=s.source_raw_id
    WHERE num_nonnulls(i.ph,i.humus,i.p2o5,i.k2o)>0 AND EXISTS (
        SELECT 1 FROM system.validation_errors e WHERE e.batch_id=r.batch_id
        AND e.source_row_number=r.source_row_number AND e.rule_code IN ('DQ-21','DQ-22'))
)
SELECT * FROM checks ORDER BY test;
