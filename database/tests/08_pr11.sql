-- ПР № 11. Рабочая БД. Сверка без записи.
WITH seasons AS (
  SELECT 2023 AS yr, * FROM core.season_yield(2023)
  UNION ALL
  SELECT 2024 AS yr, * FROM core.season_yield(2024)
)
SELECT yr AS "Сезон", count(*) AS "Записи",
  count(actual) AS "Факты", count(deviation) AS "Пары",
  count(*) FILTER (WHERE deviation IS DISTINCT FROM actual-planned
    OR field_season_id IS NULL OR season<>yr) AS "Ошибки"
FROM seasons LEFT JOIN core.field_seasons ON field_season_id=season_key
GROUP BY yr ORDER BY yr;
