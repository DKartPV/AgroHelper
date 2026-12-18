-- ПР № 8. Установить от владельца схем после 01–05. Один атомарный блок.
DO $install$
BEGIN
  PERFORM set_config('lock_timeout','5s',true);
  -- FR-09, BR06. Сводка по сезону с контролем покрытия и массы.
  CREATE OR REPLACE FUNCTION core.season_yield(p_year integer)
  RETURNS TABLE(season_key bigint, planned numeric, actual numeric, deviation numeric)
  LANGUAGE sql STABLE SET search_path = pg_catalog AS $fn$
    WITH harvest AS (
      SELECT o.field_season_id, sum(o.area) AS ha,
             sum(o.area*y.yield_fact) AS weighted,
             bool_and(y.yield_fact BETWEEN 0.05 AND 25 AND
               y.prod_weight BETWEEN o.area*y.yield_fact*0.95
                                 AND o.area*y.yield_fact*1.05) AS valid
      FROM core.operations o
      JOIN core.field_seasons fs USING(field_season_id)
      JOIN core.yields y USING(operation_id)
      JOIN staging.works_raw r ON r.raw_id=o.source_raw_id
      WHERE fs.season=p_year AND o.work_type='Уборка'
        AND o.work_subtype IN ('Прямое комбайнирование','Подбор и обмолот')
        AND y.prod_purpose IN ('товарная','семена','зерно')
        AND y.yield_fact>0 AND o.area>0 AND y.prod_weight>0
        AND NOT EXISTS (SELECT 1 FROM system.validation_errors e
          WHERE e.batch_id=r.batch_id AND e.source_row_number=r.source_row_number
            AND e.rule_code='DQ-08')
      GROUP BY o.field_season_id
    ), result AS (
      SELECT s.field_season_id AS id, nullif(s.yield_plan,0) AS plan,
        CASE WHEN h.valid AND h.ha BETWEEN s.area*0.85 AND s.area*1.15
          THEN h.weighted/nullif(h.ha,0) END AS fact
      FROM core.field_seasons s LEFT JOIN harvest h USING(field_season_id)
      WHERE s.season=p_year
    )
    SELECT id,plan,fact,fact-plan FROM result
  $fn$;
  -- FR-07, BR15. Возвращает только известные сезоны и список предшественников.
  CREATE OR REPLACE FUNCTION core.crop_history(p_number text, p_from integer, p_to integer)
  RETURNS TABLE(season integer, crop text, previous text, area numeric)
  LANGUAGE plpgsql STABLE SET search_path = pg_catalog AS $fn$
  BEGIN
    IF nullif(btrim(p_number),'') IS NULL OR p_from IS NULL OR p_to IS NULL
       OR p_from>p_to OR p_from<1900 OR p_to>2200 THEN
      RAISE EXCEPTION 'Проверьте номер поля и границы периода' USING ERRCODE='22023';
    END IF;
    RETURN QUERY
      SELECT s.season,c.crop_name,
        (SELECT string_agg(pc.crop_name, ', ' ORDER BY pc.crop_name)
         FROM core.predecessors p JOIN core.crops pc ON pc.crop_id=p.crop_id
         WHERE p.field_season_id=s.field_season_id),s.area
      FROM core.fields f JOIN core.field_seasons s ON s.field_id=f.field_id
      JOIN core.crops c ON c.crop_id=s.crop_id
      WHERE f.field_number=btrim(p_number) AND s.season BETWEEN p_from AND p_to
      ORDER BY s.season;
  END;
  $fn$;
  -- FR-02, BR11. Атомарно принять только открытое предупреждение.
  CREATE OR REPLACE PROCEDURE system.accept_warning(p_error bigint, p_actor bigint)
  LANGUAGE plpgsql SET search_path = pg_catalog AS $pr$
  BEGIN
    UPDATE system.validation_errors SET status='accepted',resolved_by=p_actor
    WHERE error_id=p_error AND status='open' AND severity='WARNING';
    IF NOT FOUND THEN
      RAISE EXCEPTION 'Открытое предупреждение не найдено' USING ERRCODE='P0002';
    END IF;
  END;
  $pr$;
  -- BR11, NFR-08. Защита переходов даже при прямом UPDATE.
  CREATE OR REPLACE FUNCTION system.guard_decision() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog AS $tr$
  BEGIN
    IF TG_OP='INSERT' THEN
      IF NEW.status IS DISTINCT FROM 'open' THEN
        RAISE EXCEPTION 'Новая запись должна быть открыта' USING ERRCODE='P8001';
      END IF;
      RETURN NEW;
    END IF;
    IF NEW IS NOT DISTINCT FROM OLD THEN RETURN NEW; END IF;
    IF OLD.status<>'open' OR NEW.status NOT IN ('accepted','resolved')
       OR (to_jsonb(NEW)-ARRAY['status','resolved_at','resolved_by'])
          IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','resolved_at','resolved_by']) THEN
      RAISE EXCEPTION 'Нельзя менять исходное нарушение или принятое решение' USING ERRCODE='P8001';
    END IF;
    PERFORM 1 FROM system.users WHERE user_id=NEW.resolved_by
      AND role='admin' AND is_active FOR SHARE;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'Требуется активный администратор' USING ERRCODE='42501';
    END IF;
    NEW.resolved_at=clock_timestamp();
    RETURN NEW;
  END;
  $tr$;
  -- NFR-05. Сохранить старый и новый статус в транзакции решения.
  CREATE OR REPLACE FUNCTION system.log_decision() RETURNS trigger
  LANGUAGE plpgsql SET search_path = pg_catalog AS $tr$
  BEGIN
    INSERT INTO system.audit_log(user_id,batch_id,action,entity_type,entity_id,
      old_values,new_values,result,description)
    VALUES(NEW.resolved_by,NEW.batch_id,'dq_decision','validation_errors',NEW.error_id::text,
      jsonb_build_object('status',OLD.status),
      jsonb_build_object('status',NEW.status,'at',NEW.resolved_at,'rule',NEW.rule_code,
                         'db_user',current_user),'success','Решение по проверке качества');
    RETURN NULL;
  END;
  $tr$;
  -- BR11. До записи проверить инициатора, зафиксировать время и защитить историю.
  CREATE OR REPLACE TRIGGER dq_guard BEFORE INSERT OR UPDATE ON system.validation_errors
    FOR EACH ROW EXECUTE FUNCTION system.guard_decision();
  -- NFR-05. После смены статуса добавить одну запись аудита.
  CREATE OR REPLACE TRIGGER dq_audit AFTER UPDATE OF status ON system.validation_errors
    FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status)
    EXECUTE FUNCTION system.log_decision();
END;
$install$;
