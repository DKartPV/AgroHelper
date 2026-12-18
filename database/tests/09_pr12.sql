-- ПР № 12. Проверка структуры без записи
SELECT n.nspname AS "Схема", count(*) AS "Таблицы",
 count(*) FILTER (WHERE EXISTS (SELECT FROM pg_constraint k
 WHERE k.conrelid=c.oid AND k.contype='p')) AS "С PK",
 sum((SELECT count(*) FROM pg_constraint k
 WHERE k.conrelid=c.oid AND k.contype='f')) AS "FK"
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE c.relkind='r' AND n.nspname IN ('core','staging','system')
GROUP BY 1 ORDER BY 1;
