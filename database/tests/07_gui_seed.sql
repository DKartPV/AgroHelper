-- Только для пустой учебной базы agrohelper. Никаких фактов урожая.
BEGIN;
DO $data$
DECLARE
  a bigint; reg bigint; cr bigint; fld bigint; b bigint; r bigint; s bigint;
BEGIN
  IF current_setting('agro.disposable',true) IS DISTINCT FROM 'yes' OR current_database()<>'agrohelper' OR EXISTS (SELECT FROM system.users)
    OR EXISTS (SELECT FROM core.fields) THEN
    RAISE EXCEPTION 'Требуется пустая учебная база agrohelper';
  END IF;
  INSERT INTO system.users(username,password_hash,role)
    VALUES ('demo_admin','!','admin') RETURNING user_id INTO a;
  INSERT INTO system.users(username,password_hash,role)
    VALUES ('demo_agronomist','!','agronomist');
  INSERT INTO system.import_batches(user_id,source_name,source_type,status)
    VALUES(a,'pr8_demo.csv','fields','partial') RETURNING batch_id INTO b;
  INSERT INTO core.regions(region_name) VALUES('Учебный регион') RETURNING region_id INTO reg;
  INSERT INTO core.fields(field_number,region_id) VALUES('DEMO-08',reg) RETURNING field_id INTO fld;
  INSERT INTO core.crops(crop_name) VALUES('Ячмень') RETURNING crop_id INTO cr;
  INSERT INTO staging.fields_raw(batch_id,source_row_number,field,region,season,crop,area,validation_status)
    VALUES(b,1,'DEMO-08','Учебный регион','2024','Ячмень','50','warning') RETURNING raw_id INTO r;
  INSERT INTO core.field_seasons(field_id,season,crop_id,area,source_raw_id)
    VALUES(fld,2024,cr,50,r) RETURNING field_season_id INTO s;
  INSERT INTO staging.fields_raw(batch_id,source_row_number,field,area,validation_status,region,season,crop)
    VALUES(b,2,'DEMO-09','-1','error','Учебный регион','2024','Ячмень');
  INSERT INTO system.validation_errors(batch_id,source_row_number,rule_code,description,severity,column_name)
    VALUES(b,1,'DEMO-W','Не указан предшественник','WARNING',NULL),
          (b,2,'DQ-03','Отрицательная площадь','ERROR','area');
END;
$data$;
COMMIT;
