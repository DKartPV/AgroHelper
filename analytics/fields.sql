-- Один ряд на поле и сезон. Запускается в DBeaver как обычный SELECT.
WITH field_dq AS (
    SELECT r.raw_id, string_agg(DISTINCT e.rule_code, ', ' ORDER BY e.rule_code) AS flags
    FROM staging.fields_raw r JOIN system.validation_errors e USING (batch_id, source_row_number)
    GROUP BY r.raw_id
), previous AS (
    SELECT field_season_id, string_agg(crop_name, '; ' ORDER BY crop_name) AS predecessors
    FROM core.predecessors JOIN core.crops USING (crop_id)
    GROUP BY field_season_id
), candidates AS (
    SELECT o.*, y.yield_fact, y.prod_weight,
           coalesce(y.yield_fact > 0 AND o.area > 0 AND y.prod_weight > 0
               AND o.work_type = 'Уборка'
               AND o.work_subtype IN ('Прямое комбайнирование','Подбор и обмолот')
               AND y.prod_purpose IN ('товарная','семена','зерно')
               AND dup.batch_id IS NULL, false) AS eligible,
           r.validation_status, y.operation_id IS NOT NULL AS harvest
    FROM core.operations o
    JOIN staging.works_raw r ON r.raw_id=o.source_raw_id
    LEFT JOIN (SELECT DISTINCT batch_id, source_row_number
               FROM system.validation_errors WHERE rule_code='DQ-08') dup
      ON dup.batch_id=r.batch_id AND dup.source_row_number=r.source_row_number
    LEFT JOIN core.yields y USING (operation_id)
), work AS (
    SELECT field_season_id, count(*) AS operations,
           count(*) FILTER (WHERE validation_status='warning') AS warnings,
           count(*) FILTER (WHERE harvest) AS harvests,
           count(*) FILTER (WHERE eligible) AS used,
           sum(area) FILTER (WHERE eligible) AS harvested_area,
           sum(area*yield_fact) FILTER (WHERE eligible) AS weighted,
           bool_and(yield_fact BETWEEN 0.05 AND 25
               AND prod_weight BETWEEN area*yield_fact*0.95 AND area*yield_fact*1.05)
               FILTER (WHERE eligible) AS consistent
    FROM candidates GROUP BY field_season_id
), materials AS (
    SELECT field_season_id, count(*) AS items FROM core.operations
    JOIN core.materials USING (operation_id) GROUP BY field_season_id
), profile AS (
    SELECT s.field_season_id AS id, f.field_number AS field, r.region_name AS region,
           s.season, c.crop_name AS crop, s.area, s.land_type, s.fertility_score,
           s.hybrid, s.reproduction, s.seed_origin, s.technology, s.crop_yearold,
           p.predecessors, nullif(trim(raw.crop_predecessor),'') AS model_previous,
           i.ph, i.humus, i.p2o5, i.k2o, d.flags,
           coalesce(w.operations,0) AS operations, coalesce(w.warnings,0) AS warnings,
           coalesce(m.items,0) AS materials, coalesce(w.harvests,0) AS harvests,
           coalesce(w.used,0) AS candidates, w.harvested_area,
           w.harvested_area/s.area AS coverage, s.yield_plan AS raw_plan,
           nullif(s.yield_plan,0) AS plan,
           CASE WHEN w.consistent AND w.harvested_area BETWEEN s.area*0.85 AND s.area*1.15
                THEN w.weighted/w.harvested_area END AS actual,
           CASE WHEN coalesce(w.harvests,0)=0 THEN 'Нет уборки'
                WHEN w.used=0 THEN 'Нет подходящей зерновой уборки'
                WHEN NOT w.consistent THEN 'Проверить массу или шкалу'
                WHEN w.harvested_area NOT BETWEEN s.area*0.85 AND s.area*1.15 THEN 'Проверить площадь'
                ELSE 'Прошло проверку' END AS reason
    FROM core.field_seasons s JOIN core.fields f USING(field_id)
    JOIN staging.fields_raw raw ON raw.raw_id=s.source_raw_id
    JOIN core.regions r USING(region_id) JOIN core.crops c USING(crop_id)
    LEFT JOIN core.soil_indicators i USING(field_season_id)
    LEFT JOIN previous p USING(field_season_id)
    LEFT JOIN work w USING(field_season_id)
    LEFT JOIN materials m USING(field_season_id)
    LEFT JOIN field_dq d ON d.raw_id=s.source_raw_id
)
SELECT *, actual-plan AS deviation FROM profile
ORDER BY season DESC, field;
