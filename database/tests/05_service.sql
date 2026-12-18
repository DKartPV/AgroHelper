-- Проверка служебного подключения без записи данных. Один оператор.
DO $check$
BEGIN
  IF current_database()<>'agrohelper' THEN RAISE EXCEPTION 'Проверьте базу'; END IF;
  SET LOCAL ROLE agrohelper_app;
  IF current_user<>'agrohelper_app' OR
     has_any_column_privilege(current_user,'system.users','INSERT,UPDATE') OR
     has_column_privilege(current_user,'system.users','password_hash','SELECT') OR
     has_any_column_privilege(current_user,'system.validation_errors','UPDATE') OR
     has_any_column_privilege(current_user,'system.audit_log','UPDATE') OR
     has_function_privilege(current_user,'system.accept_warning(bigint,bigint)','EXECUTE') OR
     NOT has_table_privilege(current_user,'system.validation_errors','INSERT') OR
     NOT has_table_privilege(current_user,'system.audit_log','INSERT') OR
     NOT has_table_privilege(current_user,'system.import_batches','UPDATE')
  THEN RAISE EXCEPTION 'Права сервиса не соответствуют матрице'; END IF;
  PERFORM user_id FROM system.users WHERE username='admin' AND is_active AND role='admin';
  PERFORM * FROM core.season_yield(2024) LIMIT 1;
  PERFORM * FROM core.crop_history('DEMO-08',2024,2024);
  RESET ROLE;
  RAISE NOTICE 'Сервис: чтение и права импорта сохранены. Изменение решений, журнала и пользователей закрыто.';
END;
$check$;
