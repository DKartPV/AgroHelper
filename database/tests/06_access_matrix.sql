-- Права чтения, исполнения и прямой записи. Применяется к двум прикладным ролям.
SELECT rolname AS "Роль",
 has_table_privilege(oid,'core.fields','SELECT') AS "Поля",
 has_function_privilege(oid,'core.season_yield(integer)','EXECUTE') AS "Урожай",
 has_function_privilege(oid,'core.crop_history(text,integer,integer)','EXECUTE') AS "История",
 has_table_privilege(oid,'system.validation_errors','SELECT') AS "Ошибки",
 has_function_privilege(oid,'system.accept_warning(bigint,bigint)','EXECUTE') AS "Принять",
 has_any_column_privilege(oid,'system.validation_errors','UPDATE') AS "Прямая правка",
 has_column_privilege(oid,'system.users','password_hash','SELECT') AS "Хеши"
FROM pg_roles WHERE rolname IN ('ah9_agronomist','ah9_data_admin') ORDER BY 1;
