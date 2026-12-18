-- ПР № 11. После 09_gui.sql, от владельца. Один атомарный оператор.
DO $migration$
BEGIN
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
END;
$migration$;
