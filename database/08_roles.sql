-- ПР №9. PostgreSQL 18, после 07_pr8.sql. Один атомарный оператор от postgres.
DO $roles$
DECLARE
  nm text;
BEGIN
  PERFORM set_config('lock_timeout','5s',true);
  IF current_database()<>'agrohelper' OR current_user<>session_user
     OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)
  THEN RAISE EXCEPTION 'Проверьте базу и контекст установки'; END IF;
  FOREACH nm IN ARRAY ARRAY['ah9_agronomist','ah9_data_admin','ah9_reader','ah9_decision'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname=nm) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',nm);
      EXECUTE format('COMMENT ON ROLE %I IS %L',nm,'AgroHelper PR9: '||current_database());
    ELSIF NOT EXISTS (SELECT FROM pg_roles r WHERE rolname=nm
        AND shobj_description(r.oid,'pg_authid')='AgroHelper PR9: '||current_database()
        AND NOT (rolsuper OR rolcanlogin OR rolinherit OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
        AND NOT EXISTS (SELECT FROM pg_auth_members m WHERE m.member=r.oid OR
          (m.roleid=r.oid AND NOT (r.rolname IN ('ah9_agronomist','ah9_data_admin')
           AND pg_get_userbyid(m.member)='ah10_gateway' AND m.set_option
           AND NOT m.inherit_option AND NOT m.admin_option))))
    THEN RAISE EXCEPTION 'Конфликт роли %',nm; END IF;
  END LOOP;
  -- Только USAGE, создавать объекты в этих схемах нельзя.
  GRANT USAGE ON SCHEMA core TO ah9_agronomist,ah9_data_admin,ah9_reader;
  GRANT USAGE ON SCHEMA staging TO ah9_reader;
  GRANT USAGE ON SCHEMA system TO ah9_data_admin,ah9_reader,ah9_decision;
  GRANT SELECT ON core.fields,core.regions,core.crops TO ah9_agronomist,ah9_data_admin;
  GRANT SELECT(field_season_id,field_id,season,crop_id,area) ON core.field_seasons TO ah9_data_admin;
  GRANT SELECT ON core.field_seasons,core.soil_indicators,core.operations,
    core.materials,core.units,core.weather_daily,core.weather_points TO ah9_agronomist;
  GRANT SELECT ON system.import_batches,system.validation_errors TO ah9_data_admin;
  GRANT SELECT(log_id,user_id,batch_id,action,entity_type,entity_id,result,created_at)
    ON system.audit_log TO ah9_data_admin;
  GRANT SELECT(user_id,role,is_active) ON system.users TO ah9_data_admin;
  -- Два владельца без входа: доступ только к зависимостям соответствующих операций.
  GRANT SELECT ON core.fields,core.field_seasons,core.crops,core.predecessors,
    core.operations,core.yields TO ah9_reader;
  GRANT SELECT(raw_id,batch_id,source_row_number) ON staging.works_raw TO ah9_reader;
  GRANT SELECT(batch_id,source_row_number,rule_code) ON system.validation_errors TO ah9_reader;
  GRANT SELECT,UPDATE(status,resolved_by) ON system.validation_errors TO ah9_decision;
  -- SELECT FOR SHARE в guard_decision требует UPDATE хотя бы на один столбец.
  GRANT SELECT(user_id,role,is_active),UPDATE(is_active) ON system.users TO ah9_decision;
  GRANT INSERT ON system.audit_log TO ah9_decision;
  ALTER FUNCTION core.crop_history(text,integer,integer) OWNER TO ah9_reader;
  ALTER FUNCTION core.season_yield(integer) OWNER TO ah9_reader;
  ALTER PROCEDURE system.accept_warning(bigint,bigint) OWNER TO ah9_decision;
  ALTER FUNCTION core.crop_history(text,integer,integer) SECURITY DEFINER SET search_path=pg_catalog,pg_temp;
  ALTER FUNCTION core.season_yield(integer) SECURITY DEFINER SET search_path=pg_catalog,pg_temp;
  ALTER PROCEDURE system.accept_warning(bigint,bigint) SECURITY DEFINER SET search_path=pg_catalog,pg_temp;
  REVOKE EXECUTE ON FUNCTION core.crop_history(text,integer,integer),core.season_yield(integer),
    system.guard_decision(),system.log_decision() FROM PUBLIC;
  REVOKE EXECUTE ON PROCEDURE system.accept_warning(bigint,bigint) FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION core.crop_history(text,integer,integer),core.season_yield(integer)
    TO ah9_agronomist;
  GRANT EXECUTE ON PROCEDURE system.accept_warning(bigint,bigint) TO ah9_data_admin;
  -- Сервис загрузки не представляет конечного пользователя.
  IF EXISTS(SELECT FROM pg_roles WHERE rolname='agrohelper_app') THEN
    REVOKE SELECT,INSERT,UPDATE ON system.users FROM agrohelper_app;
    GRANT SELECT(user_id,username,role,is_active) ON system.users TO agrohelper_app;
    REVOKE UPDATE ON system.validation_errors,system.audit_log FROM agrohelper_app;
    REVOKE EXECUTE ON PROCEDURE system.accept_warning(bigint,bigint) FROM agrohelper_app;
    GRANT EXECUTE ON FUNCTION core.season_yield(integer),core.crop_history(text,integer,integer)
      TO agrohelper_app;
  END IF;
  RAISE NOTICE 'ПР 9. Две прикладные роли, два владельца без входа. PUBLIC EXECUTE отозван.';
END;
$roles$;
