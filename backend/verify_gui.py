"""Сквозной HTTP-тест. Только изолированная база. Запуск из корня проекта."""


def exercise(app, c, secret):
    app.testing = True
    client = app.test_client()
    done = []
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        print("OK",label,flush=True)
        done.append(label)

    def form(path, **data):
        with client.session_transaction() as state:
            data.setdefault('csrf',state['csrf'])
        return client.post(path,data=data,follow_redirects=True)

    def login(name):
        client.get('/login')
        return form('/login',username=name,password=secret)

    check("01 guest",client.get('/').status_code==303 and client.get('/api/options').status_code==401)
    client.get('/login')
    check("02 invalid password",form('/login',username='demo_admin',password='wrong').status_code==401)
    check("03 login agronomist","Поля и сезоны" in login("demo_agronomist").text)
    check("04 filter","DEMO-08" in client.get('/?field=DEMO').text and 'Нет полей' in client.get('/?field=NONE').text)
    check("05 field and history","Севооборот" in client.get('/field/1').text)
    check("06 admin denied",client.get('/etl').status_code==403 and form('/accept',id=1,confirm='yes').status_code==403)
    check("07 CSRF",form('/notes/new?field=1',csrf='bad').status_code==403)
    check("08 required",form('/notes/new?field=1',title=' ',body='текст').status_code==422)
    note=dict(title="Осмотр",body="После дождя")
    result=form('/notes/new?field=1',**note)
    check("09 create","После дождя" in result.text and c.execute('SELECT count(*) FROM core.field_notes').fetchone()[0]==1)
    check("10 unique",form('/notes/new?field=1',**note).status_code==409)
    check("11 edit","Повторный осмотр" in form('/notes/1/edit',revision=1,title='Осмотр',body='Повторный осмотр').text)
    check("12 conflict",form('/notes/1/edit',revision=1,**note).status_code==409)
    check("13 confirmation",form('/notes/1/delete',revision=2).status_code==422)
    check("14 calculator",client.get('/calculator').status_code==200 and bool(client.get('/api/options').json['crops']))
    cookie=client.get_cookie('agro_session').value
    form('/logout')
    client.set_cookie('agro_session',cookie)
    check("15 logout",client.get('/api/options').status_code==401)
    check("16 second agronomist","Поля и сезоны" in login('demo_second').text and client.get('/notes/1/edit').status_code==404)
    form('/logout')
    result=login('demo_admin')
    check("17 admin","Контроль качества" in result.text and "DEMO-W" in result.text)
    check("18 notes and forecast denied",client.get('/notes').status_code==403 and client.get('/api/options').status_code==403)
    check("19 registry","DEMO-08" in client.get('/registry?q=08').text)
    check("20 import screen",client.get('/etl').status_code==200)
    check("21 ERROR",form('/accept',id=2,confirm='yes').status_code==409)
    result=form('/accept',id=1,confirm='yes',actor=2)
    check("22 CALL and audit","Событие журнала" in result.text and
        c.execute("""SELECT status,resolved_by,(SELECT count(*) FROM system.audit_log
          WHERE action='dq_decision' AND user_id=1) FROM system.validation_errors WHERE error_id=1""").fetchone()==('accepted',1,1))
    check("23 repeated",form('/accept',id=1,confirm='yes').status_code==409)
    form('/logout')
    login("demo_agronomist")
    check("24 delete","Заметка удалена" in form('/notes/1/delete',revision=2,confirm="yes").text and
          c.execute("SELECT count(*) FROM core.field_notes").fetchone()==(0,))
    former=client.get_cookie('agro_session').value
    c.execute("UPDATE system.users SET is_active=false WHERE user_id=2")
    check("25 inactive",client.get('/api/options').status_code==401)
    c.execute("UPDATE system.users SET is_active=true WHERE user_id=2")
    client.set_cookie('agro_session',former)
    restored = client.get('/api/options').status_code
    print("26 reactivated HTTP", restored, flush=True)
    check("26 reactivation requires login",restored==401)
    login("demo_agronomist")
    url = "/notes/new?field=1"
    check("27 title boundary",form(url,title="А"*90,body="Т").status_code==200 and
          form(url,title="Б"*91,body="Т").status_code==422 and
          c.execute("SELECT length(title) FROM core.field_notes").fetchall()==[(90,)])
    check("28 body boundary",form(url,title="Текст",body="Я"*1500).status_code==200 and
          form(url,title="Ошибка",body="Я"*1501).status_code==422 and
          c.execute("SELECT max(length(body)) FROM core.field_notes").fetchone()==(1500,))
    for label,sql,code in [
        ("29 foreign key","INSERT INTO core.field_notes(author_id,field_season_id,title,body) VALUES(2,-1,'FK','X')","23503"),
        ("30 null","INSERT INTO core.field_notes(author_id,field_season_id,title,body) VALUES(2,1,'NN',NULL)","23502"),
        ("31 check","INSERT INTO core.field_notes(author_id,field_season_id,title,body) VALUES(2,1,'CK','  ')","23514"),
        ("32 period","SELECT * FROM core.crop_history('DEMO-08',2025,2024)","22023"),
        ("33 guard","UPDATE system.validation_errors SET status='open',resolved_by=NULL,resolved_at=NULL WHERE error_id=1","P8001"),
        ("34 permissions","DELETE FROM core.field_notes WHERE false","42501")]:
        import psycopg
        try:
            with c.transaction():
                if label.startswith("34"):
                    c.execute("SET LOCAL ROLE ah9_data_admin")
                c.execute(sql)
        except psycopg.Error as error:
            check(label,error.sqlstate==code)
        else:
            raise AssertionError(label)
    check("35 yield null",c.execute("SELECT * FROM core.season_yield(2024)").fetchall()==[(1,None,None,None)])
    c.execute("UPDATE system.validation_errors SET status=status WHERE error_id=1")
    check("36 audit",c.execute("SELECT count(*) FROM system.audit_log WHERE action='dq_decision'").fetchone()==(1,))
    header={'X-Agro-Local':'1'}
    sample=client.get('/api/template').data
    result=client.post('/api/batch',data=sample,headers=header)
    check("37 forecast CSV",result.status_code==200 and result.mimetype=='text/csv' and
          "estimate" in result.text and len(result.text.splitlines())==2)
    check("38 invalid CSV",client.post('/api/batch',data=b'wrong',headers=header).status_code==422)
    c.execute("UPDATE system.users SET is_active=false WHERE user_id=2")
    c.execute("UPDATE system.users SET is_active=true WHERE user_id=2")
    status=client.get('/api/options').status_code
    print("39 between requests HTTP",status,flush=True)
    check("39 between requests",status==401)
    version=c.execute("SELECT access_version FROM system.users WHERE user_id=2").fetchone()[0]
    c.execute("UPDATE system.users SET is_active=is_active WHERE user_id=2")
    after=c.execute("SELECT access_version FROM system.users WHERE user_id=2").fetchone()[0]
    print("40 versions",version,after,flush=True)
    # Инициализация тестового пароля также повышает версию: 1 + 1 + 4.
    check("40 stable version",version==6 and after==version)
    print("PASSED",len(done))


