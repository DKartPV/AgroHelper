-- ПР №9. Запускать целиком от владельца с возможностью SET ROLE.
DO $verify$
DECLARE
  w bigint; a bigint; n bigint; yr integer; f text; stmt text; total bigint;
  r record;
BEGIN
  IF current_database()<>'agrohelper' OR current_user<>session_user
    THEN RAISE EXCEPTION 'Проверьте контекст'; END IF;
  SELECT min(error_id) INTO w FROM system.validation_errors WHERE severity='WARNING' AND status='open';
  SELECT min(user_id) INTO a FROM system.users WHERE role='admin' AND is_active;
  SELECT field_number,season INTO f,yr FROM core.fields JOIN core.field_seasons USING(field_id)
    ORDER BY season DESC,field_number LIMIT 1;
  SELECT count(*) INTO n FROM system.audit_log WHERE action='dq_decision' AND entity_id=w::text;
  SELECT count(*) INTO total FROM core.field_seasons WHERE season=yr;
  IF w IS NULL OR a IS NULL OR f IS NULL THEN RAISE EXCEPTION 'Недостаточно данных'; END IF;
  FOR r IN SELECT * FROM pg_roles WHERE rolname IN
    ('ah9_agronomist','ah9_data_admin','ah9_reader','ah9_decision') LOOP
    IF r.rolsuper OR r.rolcanlogin OR r.rolinherit OR r.rolcreaterole OR r.rolcreatedb OR r.rolbypassrls
       OR r.rolreplication OR EXISTS(SELECT FROM pg_auth_members m WHERE m.member=r.oid OR
         (m.roleid=r.oid AND NOT (r.rolname IN ('ah9_agronomist','ah9_data_admin')
           AND pg_get_userbyid(m.member)='ah10_gateway' AND m.set_option
           AND NOT m.inherit_option AND NOT m.admin_option)))
       OR has_database_privilege(r.oid,current_database(),'CREATE')
       OR EXISTS(SELECT FROM pg_namespace WHERE nspname IN ('core','staging','system','public')
         AND has_schema_privilege(r.oid,oid,'CREATE'))
    THEN RAISE EXCEPTION 'Избыточные права %',r.rolname; END IF;
    IF r.rolname IN ('ah9_agronomist','ah9_data_admin') AND (
      EXISTS(SELECT FROM pg_class c JOIN pg_namespace ns ON ns.oid=c.relnamespace
        WHERE ns.nspname IN ('core','staging','system') AND c.relkind='r'
          AND NOT (ns.nspname='core' AND c.relname='field_notes' AND r.rolname='ah9_agronomist')
          AND (c.relowner=r.oid OR has_table_privilege(r.oid,c.oid,'DELETE,TRUNCATE,TRIGGER,MAINTAIN')
            OR has_any_column_privilege(r.oid,c.oid,'INSERT,UPDATE,REFERENCES')))
      OR has_column_privilege(r.oid,'system.users','password_hash','SELECT')
      OR has_function_privilege(r.oid,'system.guard_decision()','EXECUTE')
      OR has_function_privilege(r.oid,'system.log_decision()','EXECUTE')
      OR has_function_privilege(r.oid,'system.accept_warning(bigint,bigint)','EXECUTE')<>(r.rolname='ah9_data_admin')
      OR has_function_privilege(r.oid,'core.crop_history(text,integer,integer)','EXECUTE')<>(r.rolname='ah9_agronomist')
      OR has_function_privilege(r.oid,'core.season_yield(integer)','EXECUTE')<>(r.rolname='ah9_agronomist'))
      THEN RAISE EXCEPTION 'Неверная матрица %',r.rolname; END IF;
  END LOOP;
  IF to_regclass('core.field_notes') IS NOT NULL AND
     (NOT has_table_privilege('ah9_agronomist','core.field_notes','DELETE')
      OR has_column_privilege('ah9_agronomist','core.field_notes','author_id','UPDATE')
      OR NOT (SELECT relrowsecurity FROM pg_class WHERE oid=to_regclass('core.field_notes')))
  THEN RAISE EXCEPTION 'Проверьте права на заметки'; END IF;
  RAISE NOTICE 'Контроль членства, атрибутов и эффективных прав пройден';
  SET LOCAL ROLE ah9_agronomist;
  IF current_user<>'ah9_agronomist' OR NOT EXISTS(SELECT FROM core.fields WHERE field_number=f)
    THEN RAISE EXCEPTION 'A1'; END IF;
  IF (SELECT count(*) FROM core.crop_history(f,yr,yr))<>1 THEN RAISE EXCEPTION 'A2'; END IF;
  IF (SELECT count(*) FROM core.season_yield(yr))<>total THEN RAISE EXCEPTION 'A3'; END IF;
  FOREACH stmt IN ARRAY ARRAY['UPDATE core.fields SET field_number=field_number WHERE false',
    'DELETE FROM core.operations WHERE false','SELECT * FROM staging.works_raw LIMIT 0',
    'SELECT * FROM system.validation_errors LIMIT 0',format('CALL system.accept_warning(%s,%s)',w,a)]
  LOOP
    BEGIN EXECUTE stmt; RAISE EXCEPTION 'Лишнее право: %',stmt;
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  END LOOP;
  RESET ROLE;
  RAISE NOTICE 'A1–A8 OK. Агроном: 3 разрешения, 5 отказов 42501. Сезон %, строк %',yr,total;
  SET LOCAL ROLE ah9_data_admin;
  IF current_user<>'ah9_data_admin' OR NOT EXISTS(SELECT FROM system.import_batches)
    THEN RAISE EXCEPTION 'D1'; END IF;
  IF NOT EXISTS(SELECT FROM system.validation_errors WHERE error_id=w AND status='open')
    THEN RAISE EXCEPTION 'D2'; END IF;
  FOREACH stmt IN ARRAY ARRAY['UPDATE system.validation_errors SET status=status WHERE false',
    'INSERT INTO system.audit_log(action) SELECT NULL WHERE false',
    'SELECT password_hash FROM system.users LIMIT 0',
    'SELECT * FROM core.season_yield(2024)',
    'SELECT * FROM core.crop_history(''DEMO-08'',2024,2024)',
    'DELETE FROM core.fields WHERE false']
  LOOP
    BEGIN EXECUTE stmt; RAISE EXCEPTION 'Лишнее право: %',stmt;
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
  END LOOP;
  BEGIN
    CALL system.accept_warning(w,a);
    IF NOT EXISTS(SELECT FROM system.validation_errors WHERE error_id=w AND status='accepted'
      AND resolved_by=a AND resolved_at IS NOT NULL) THEN RAISE EXCEPTION 'D9'; END IF;
    IF (SELECT count(action) FROM system.audit_log WHERE action='dq_decision' AND entity_id=w::text)<>n+1
      THEN RAISE EXCEPTION 'D10'; END IF;
    RAISE EXCEPTION USING ERRCODE='P9099',MESSAGE='Откат решения';
  EXCEPTION WHEN SQLSTATE 'P9099' THEN NULL; END;
  RESET ROLE;
  RAISE NOTICE 'D1–D10 OK. Администратор: 4 разрешения, 6 отказов 42501';
  IF current_user<>session_user OR NOT EXISTS(SELECT FROM system.validation_errors WHERE error_id=w
      AND status='open' AND resolved_by IS NULL AND resolved_at IS NULL)
    OR (SELECT count(*) FROM system.audit_log WHERE action='dq_decision' AND entity_id=w::text)<>n
    THEN RAISE EXCEPTION 'Ошибка отката'; END IF;
  -- Отзыв и возврат в подблоке, привилегия восстанавливается откатом.
  BEGIN
    REVOKE SELECT ON core.regions FROM ah9_agronomist;
    SET LOCAL ROLE ah9_agronomist;
    BEGIN PERFORM * FROM core.regions LIMIT 1; RAISE EXCEPTION 'REVOKE не сработал';
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
    RESET ROLE;
    RAISE EXCEPTION USING ERRCODE='P9099',MESSAGE='Откат REVOKE';
  EXCEPTION WHEN SQLSTATE 'P9099' THEN NULL; END;
  SET LOCAL ROLE ah9_agronomist;
  PERFORM * FROM core.regions LIMIT 1;
  RESET ROLE;
  RAISE NOTICE '18/18. REVOKE проверен. Решение и аудит отменены. Контекст восстановлен.';
END;
$verify$;
