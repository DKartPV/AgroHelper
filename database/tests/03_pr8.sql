-- ПР № 8. Выполнить целиком как один оператор. Тестовые изменения откатываются
-- внутри подблока даже при автокоммите клиента. Значения последовательностей
-- PostgreSQL (в том числе audit_log.log_id) после отката не переиспользуются.
DO $test$
DECLARE
  w bigint; bad bigint; adm bigint; agr bigint; n bigint; id bigint;
  field_no text; yr int; total bigint; cnt bigint; expected bigint;
BEGIN
  SELECT min(user_id) FILTER (WHERE role='admin'),
         min(user_id) FILTER (WHERE role='agronomist') INTO adm,agr
    FROM system.users WHERE is_active;
  SELECT min(error_id) FILTER (WHERE severity='WARNING'),
         min(error_id) FILTER (WHERE severity='ERROR') INTO w,bad
    FROM system.validation_errors WHERE status='open';
  SELECT f.field_number, max(s.season) INTO field_no,yr FROM core.fields f
    JOIN core.field_seasons s USING(field_id) GROUP BY f.field_number
    ORDER BY count(*) DESC,f.field_number LIMIT 1;
  IF w IS NULL OR bad IS NULL OR adm IS NULL OR agr IS NULL OR yr IS NULL
    THEN RAISE EXCEPTION 'Нет необходимых исходных записей'; END IF;
  SELECT count(*) INTO n FROM system.audit_log WHERE action='dq_decision'
    AND entity_id IN (w::text,bad::text);
  SELECT count(*),count(DISTINCT season_key) INTO total,cnt FROM core.season_yield(yr);
  SELECT count(*) INTO expected FROM core.field_seasons WHERE season=yr;
  IF total<>expected OR cnt<>expected THEN RAISE EXCEPTION 'T01'; END IF;
  IF EXISTS(SELECT FROM core.season_yield(1899)) THEN RAISE EXCEPTION 'T02'; END IF;
  IF (SELECT count(*) FROM core.crop_history(field_no,yr,yr))<>1 THEN RAISE EXCEPTION 'T03'; END IF;
  IF EXISTS(SELECT FROM core.crop_history('PR8-NO-SUCH-FIELD',1900,2200))
     THEN RAISE EXCEPTION 'T04'; END IF;
  BEGIN
    PERFORM core.crop_history(field_no,yr,yr-1);
    RAISE EXCEPTION 'T05';
  EXCEPTION WHEN SQLSTATE '22023' THEN NULL; END;
  RAISE NOTICE 'T01–T05 OK. Сезон %, строк %',yr,total;
  BEGIN
    BEGIN
      CALL system.accept_warning(w,agr);
      RAISE EXCEPTION 'T06';
    EXCEPTION WHEN insufficient_privilege THEN NULL; END;
    BEGIN
      CALL system.accept_warning(bad,adm);
      RAISE EXCEPTION 'T07';
    EXCEPTION WHEN no_data_found THEN NULL; END;
    BEGIN
      UPDATE system.validation_errors SET status='accepted',resolved_by=adm WHERE error_id=bad;
      RAISE EXCEPTION 'T08';
    EXCEPTION WHEN check_violation THEN NULL; END;
    IF EXISTS (SELECT FROM system.validation_errors WHERE error_id IN (w,bad)
      AND (status<>'open' OR resolved_by IS NOT NULL OR resolved_at IS NOT NULL))
      OR (SELECT count(*) FROM system.audit_log WHERE action='dq_decision'
          AND entity_id IN (w::text,bad::text))<>n THEN RAISE EXCEPTION 'T09'; END IF;
    RAISE NOTICE 'T06–T09 OK. Ошибочные решения не сохранены';
    CALL system.accept_warning(w,adm);
    IF NOT EXISTS (SELECT FROM system.validation_errors WHERE error_id=w
      AND resolved_by=adm AND resolved_at IS NOT NULL AND status='accepted')
      THEN RAISE EXCEPTION 'T10'; END IF;
    IF NOT EXISTS (SELECT FROM system.audit_log WHERE action='dq_decision'
      AND entity_id=w::text AND user_id=adm AND old_values->>'status'='open'
      AND new_values->>'status'='accepted') THEN RAISE EXCEPTION 'T11'; END IF;
    BEGIN
      CALL system.accept_warning(w,adm);
      RAISE EXCEPTION 'T12';
    EXCEPTION WHEN no_data_found THEN NULL; END;
    BEGIN
      UPDATE system.validation_errors SET status='open',resolved_by=NULL,resolved_at=NULL
        WHERE error_id=w;
      RAISE EXCEPTION 'T13';
    EXCEPTION WHEN SQLSTATE 'P8001' THEN NULL; END;
    UPDATE system.validation_errors SET status=status WHERE error_id=w;
    IF (SELECT count(*) FROM system.audit_log WHERE action='dq_decision'
       AND entity_id IN (w::text,bad::text))<>n+1 THEN RAISE EXCEPTION 'T14'; END IF;
    RAISE NOTICE 'T10–T14 OK. Предупреждение % принято, аудит +1',w;
    RAISE EXCEPTION USING ERRCODE='P8099',MESSAGE='Откат тестовых изменений';
  EXCEPTION WHEN SQLSTATE 'P8099' THEN NULL; END;
  IF (SELECT count(*) FROM system.audit_log WHERE action='dq_decision'
    AND entity_id IN (w::text,bad::text))<>n OR
    (SELECT count(*) FROM system.validation_errors WHERE error_id IN (w,bad)
     AND status='open' AND resolved_by IS NULL AND resolved_at IS NULL)<>2
    THEN RAISE EXCEPTION 'T15'; END IF;
  RAISE NOTICE 'T15 OK. Откат подтверждён. Все проверки прошли.';
END;
$test$;
