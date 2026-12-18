-- ПР №10. Создайте локальный установочный файл через python -m backend.provision.
-- Параметр ниже заменяется только локально. Не сохранять сгенерированный SQL в Git.
DO $gui$
BEGIN
 IF current_database()<>'agrohelper' OR current_user<>session_user
    OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=current_user)
 THEN RAISE EXCEPTION 'Проверьте контекст'; END IF;
 PERFORM set_config('lock_timeout','5s',true);
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='ah10_gateway') THEN
   RAISE EXCEPTION 'Вход уже существует. Повторная установка отменена';
 END IF;
 CREATE TABLE core.field_notes(
    note_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    field_season_id bigint NOT NULL REFERENCES core.field_seasons(field_season_id),
    author_id bigint NOT NULL REFERENCES system.users(user_id),
    title text NOT NULL CHECK(length(btrim(title)) BETWEEN 1 AND 90),
    body text NOT NULL CHECK(length(btrim(body)) BETWEEN 1 AND 1500),
    revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
    changed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(author_id,field_season_id,title)
 );
 ALTER TABLE core.field_notes ENABLE ROW LEVEL SECURITY;
 CREATE POLICY personal ON core.field_notes FOR ALL TO ah9_agronomist
 USING(author_id=nullif(current_setting('agro.actor',true),'')::bigint)
 WITH CHECK(author_id=nullif(current_setting('agro.actor',true),'')::bigint);
 GRANT SELECT,DELETE,INSERT(field_season_id,author_id,title,body),
   UPDATE(title,body,revision,changed_at) ON core.field_notes TO ah9_agronomist;
 -- Вход не наследует права. Контекст меняется только внутри транзакции.
 IF left('__VERIFIER__',14)<>'SCRAM-SHA-256$' THEN RAISE EXCEPTION 'Нужен установочный файл'; END IF;
 CREATE ROLE ah10_gateway LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
   NOREPLICATION NOBYPASSRLS PASSWORD '__VERIFIER__';
 GRANT CONNECT ON DATABASE agrohelper TO ah10_gateway;
 GRANT USAGE ON SCHEMA system TO ah10_gateway;
 GRANT SELECT(user_id,username,password_hash,role,is_active) ON system.users TO ah10_gateway;
 GRANT ah9_agronomist,ah9_data_admin TO ah10_gateway WITH INHERIT FALSE, SET TRUE;
 RAISE NOTICE 'ПР 10. Установлены личные заметки, политика доступа и служебный вход.';
END;
$gui$;
