-- ПР № 13. После 10_access_version.sql. Только отклонённая площадь до публикации.
DO $install$
BEGIN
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
END;
$install$;
