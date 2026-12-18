-- Синтетические контрольные значения. Факты уборки не создаются.
DO $seed$
DECLARE b bigint; r bigint; op bigint; u bigint; pt bigint;
BEGIN
 IF current_setting('agro.disposable',true) IS DISTINCT FROM 'yes'
 OR NOT EXISTS(SELECT FROM core.fields WHERE field_number='DEMO-08' AND field_id=1)
 THEN RAISE EXCEPTION 'Только учебная база'; END IF;
 INSERT INTO core.soil_indicators(field_season_id,ph,humus) VALUES(1,6.37,3.21);
 INSERT INTO system.import_batches(user_id,source_name,source_type,status) VALUES(1,'demo-work','works','completed') RETURNING batch_id INTO b;
 INSERT INTO staging.works_raw(batch_id,source_row_number,validation_status,work_id,field,season,work_type,start_date)
 VALUES(b,1,'valid','P13','DEMO-08','2024','Посев','2024-05-01') RETURNING raw_id INTO r;
 INSERT INTO core.operations(field_season_id,source_work_id,work_type,start_date,source_raw_id)
 VALUES(1,'P13','Посев','2024-05-01',r) RETURNING operation_id INTO op;
 INSERT INTO system.import_batches(user_id,source_name,source_type,status) VALUES(1,'demo-material','materials','completed') RETURNING batch_id INTO b;
 INSERT INTO staging.materials_raw(batch_id,source_row_number,validation_status,work_id,inv_item_name,inv_item_unit,inv_item_weight)
 VALUES(b,1,'valid','P13','Семена ПР13','кг','125') RETURNING raw_id INTO r;
 INSERT INTO core.units(unit_name) VALUES('кг') RETURNING unit_id INTO u;
 INSERT INTO core.materials(operation_id,unit_id,inv_item_name,inv_item_weight,source_raw_id) VALUES(op,u,'Семена ПР13',125,r);
 INSERT INTO system.import_batches(user_id,source_name,source_type,status) VALUES(1,'demo-weather','weather','completed') RETURNING batch_id INTO b;
 INSERT INTO staging.weather_daily_raw(batch_id,source_row_number,validation_status,date,temp_mean,precipitation_sum,region)
 VALUES(b,1,'valid','2024-05-01','14.6','7.8','Учебный регион') RETURNING raw_id INTO r;
 INSERT INTO core.weather_points(region_id,latitude,longitude) VALUES(1,55,37) RETURNING weather_point_id INTO pt;
 INSERT INTO core.weather_daily(weather_point_id,date,temp_mean,precipitation_sum,source_raw_id)
 VALUES(pt,'2024-05-01',14.6,7.8,r);
END;
$seed$;
