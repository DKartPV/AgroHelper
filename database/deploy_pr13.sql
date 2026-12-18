-- AgroHelper. ПР 13. Установка обеих доработок и проверка с откатом тестовых строк
DO $deploy$
BEGIN
 IF current_database()<>'agrohelper' OR inet_server_port() IS DISTINCT FROM 5432
 OR NOT EXISTS(SELECT FROM pg_roles WHERE rolname=current_user AND rolsuper)
 OR current_user<>session_user OR EXISTS(SELECT FROM pg_proc WHERE pronamespace='system'::regnamespace
 AND proname IN ('correct_area','bump_access_version'))
 OR EXISTS(SELECT FROM pg_attribute WHERE attrelid='system.users'::regclass AND attname='access_version' AND NOT attisdropped)
 THEN RAISE EXCEPTION 'Проверьте базу, владельца и состояние миграций'; END IF;
 IF current_database()<>'agrohelper' THEN RAISE EXCEPTION 'Проверьте подключение'; END IF;
 PERFORM set_config('lock_timeout','5s',true);
 ALTER TABLE system.users ADD COLUMN IF NOT EXISTS access_version bigint NOT NULL DEFAULT 1;
 CREATE OR REPLACE FUNCTION system.bump_access_version()
 RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $fn$
 BEGIN
   NEW.access_version := OLD.access_version;
   IF (NEW.is_active,NEW.role,NEW.password_hash,NEW.username)
       IS DISTINCT FROM (OLD.is_active,OLD.role,OLD.password_hash,OLD.username)
   THEN NEW.access_version := OLD.access_version+1; END IF;
   RETURN NEW;
 END;
 $fn$;
 REVOKE EXECUTE ON FUNCTION system.bump_access_version() FROM PUBLIC;
 CREATE OR REPLACE TRIGGER access_changed BEFORE UPDATE ON system.users
   FOR EACH ROW EXECUTE FUNCTION system.bump_access_version();
 GRANT SELECT(access_version) ON system.users TO ah10_gateway;
 RAISE NOTICE 'ПР 11. Контроль версии доступа включён.';
 IF current_database()<>'agrohelper' OR current_user<>session_user
    OR NOT EXISTS(SELECT FROM pg_roles WHERE rolname='ah9_decision'
        AND NOT rolcanlogin AND NOT rolsuper)
 THEN RAISE EXCEPTION 'Проверьте базу и служебную роль'; END IF;
 PERFORM set_config('lock_timeout','5s',true);
 GRANT USAGE ON SCHEMA staging,core TO ah9_decision;
 GRANT SELECT(raw_id,batch_id,source_row_number,area,validation_status),
       UPDATE(area,validation_status) ON staging.fields_raw TO ah9_decision;
 GRANT SELECT(source_raw_id) ON core.field_seasons TO ah9_decision;
 GRANT SELECT(batch_id,source_type) ON system.import_batches TO ah9_decision;
 CREATE OR REPLACE PROCEDURE system.correct_area(p_id bigint,p_area text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $proc$
 DECLARE
   actor bigint := nullif(current_setting('agro.actor',true),'')::bigint;
   e system.validation_errors%ROWTYPE;
   rid bigint;
   previous text;
 BEGIN
   IF NOT EXISTS(SELECT FROM system.users WHERE user_id=actor AND is_active AND role='admin')
   THEN RAISE EXCEPTION 'Нужен администратор' USING ERRCODE='42501'; END IF;
   IF p_area IS NULL OR p_area !~ '^[0-9]{1,10}([.][0-9]{1,6})?$' OR p_area::numeric<=0
   THEN RAISE EXCEPTION 'DQ-03' USING ERRCODE='22023'; END IF;
   SELECT * INTO e FROM system.validation_errors WHERE error_id=p_id
     AND severity='ERROR' AND status='open' AND rule_code='DQ-03' AND column_name='area'
     FOR UPDATE;
   IF NOT FOUND THEN RAISE EXCEPTION 'Нет открытой ошибки' USING ERRCODE='P8013'; END IF;
   SELECT f.raw_id,f.area INTO rid,previous FROM staging.fields_raw f
     JOIN system.import_batches b ON b.batch_id=f.batch_id
     WHERE b.source_type='fields' AND f.batch_id=e.batch_id
     AND f.source_row_number=e.source_row_number AND f.validation_status='error'
     AND NOT EXISTS(SELECT FROM core.field_seasons WHERE source_raw_id=f.raw_id)
     FOR UPDATE OF f;
   IF NOT FOUND THEN RAISE EXCEPTION 'Строка недоступна' USING ERRCODE='P8013'; END IF;
   UPDATE staging.fields_raw SET area=p_area,validation_status=CASE WHEN EXISTS(
     SELECT FROM system.validation_errors WHERE batch_id=e.batch_id AND
     source_row_number=e.source_row_number AND status='open' AND severity='ERROR'
     AND error_id<>p_id) THEN 'error' ELSE 'pending' END WHERE raw_id=rid;
   UPDATE system.validation_errors SET status='resolved',resolved_by=actor WHERE error_id=p_id;
   INSERT INTO system.audit_log(user_id,batch_id,action,entity_type,entity_id,old_values,new_values,result)
     VALUES(actor,e.batch_id,'correct_area','fields_raw',rid::text,
       jsonb_build_object('area',previous),jsonb_build_object('area',p_area,'error_id',p_id),'success');
 END;
 $proc$;
 ALTER PROCEDURE system.correct_area(bigint,text) OWNER TO ah9_decision;
 REVOKE ALL ON PROCEDURE system.correct_area(bigint,text) FROM PUBLIC;
 GRANT EXECUTE ON PROCEDURE system.correct_area(bigint,text) TO ah9_data_admin;
 -- Проверки в отменяемом блоке. Два номера журнала могут остаться пропущенными.
 IF NOT has_column_privilege('ah10_gateway','system.users','access_version','SELECT')
    OR NOT has_function_privilege('ah9_data_admin','system.correct_area(bigint,text)','EXECUTE')
    OR has_function_privilege('ah9_agronomist','system.correct_area(bigint,text)','EXECUTE')
    OR has_function_privilege('agrohelper_app','system.correct_area(bigint,text)','EXECUTE')
 THEN RAISE EXCEPTION 'Проверка прав не пройдена'; END IF;
 BEGIN
   INSERT INTO system.users(user_id,username,password_hash,role)
     OVERRIDING SYSTEM VALUE VALUES(-131313,'pr13_rollback_probe','!','admin');
   UPDATE system.users SET is_active=false WHERE user_id=-131313;
   UPDATE system.users SET is_active=true WHERE user_id=-131313;
   UPDATE system.users SET role=role WHERE user_id=-131313;
   IF (SELECT access_version FROM system.users WHERE user_id=-131313) IS DISTINCT FROM 3
   THEN RAISE EXCEPTION 'Неверная версия'; END IF;
   INSERT INTO system.import_batches(batch_id,user_id,source_name,source_type,status)
     OVERRIDING SYSTEM VALUE VALUES(-131313,-131313,'pr13_rollback','fields','partial');
   INSERT INTO staging.fields_raw(raw_id,batch_id,source_row_number,area,validation_status)
     OVERRIDING SYSTEM VALUE VALUES(-131313,-131313,1,'-1','error');
   INSERT INTO system.validation_errors(error_id,batch_id,source_row_number,rule_code,column_name,description,severity)
     OVERRIDING SYSTEM VALUE VALUES(-131313,-131313,1,'DQ-03','area','pr13_rollback','ERROR');
   PERFORM set_config('agro.actor','-131313',true);
   SET LOCAL ROLE ah9_agronomist;
   BEGIN
     CALL system.correct_area(-131313,'12.5');
     RAISE EXCEPTION 'Нет запрета для агронома';
   EXCEPTION WHEN insufficient_privilege THEN NULL;
   END;
   RESET ROLE;
   SET LOCAL ROLE ah9_data_admin;
   BEGIN
     CALL system.correct_area(-131313,'0');
     RAISE EXCEPTION 'Нулевая площадь принята';
   EXCEPTION WHEN SQLSTATE '22023' THEN NULL;
   END;
   CALL system.correct_area(-131313,'12.5');
   BEGIN
     CALL system.correct_area(-131313,'14');
     RAISE EXCEPTION 'Повтор разрешён';
   EXCEPTION WHEN SQLSTATE 'P8013' THEN NULL;
   END;
   RESET ROLE;
   IF NOT EXISTS(SELECT FROM staging.fields_raw WHERE raw_id=-131313 AND area='12.5' AND validation_status='pending')
     OR NOT EXISTS(SELECT FROM system.validation_errors WHERE error_id=-131313 AND status='resolved' AND resolved_by=-131313)
     OR (SELECT count(*) FROM system.audit_log WHERE batch_id=-131313 AND action='dq_decision')<>1
     OR (SELECT count(*) FROM system.audit_log WHERE batch_id=-131313 AND action='correct_area'
        AND old_values->>'area'='-1' AND new_values->>'area'='12.5')<>1
   THEN RAISE EXCEPTION 'Сбой проверки результата'; END IF;
   RAISE EXCEPTION 'Отменяем контрольные записи' USING ERRCODE='Z1313';
 EXCEPTION WHEN SQLSTATE 'Z1313' THEN NULL;
 END;
 IF EXISTS(SELECT FROM system.users WHERE user_id=-131313) OR EXISTS(SELECT FROM system.audit_log WHERE batch_id=-131313)
 THEN RAISE EXCEPTION 'Не удалось отменить тест'; END IF;
 RAISE NOTICE 'ПР 13. Обе миграции и проверки выполнены. Контрольные строки отменены.';
END;
$deploy$;
