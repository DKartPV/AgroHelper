"""Предзащита. Запускается исключительно из backend.test_gui на временной БД."""
import re
import threading
import webbrowser
from flask import request, jsonify
from waitress import create_server
import requests


def present(app, conn, password, automated):
    if conn.execute("SELECT current_setting('agro.disposable',true)").fetchone() != ('yes',):
        raise RuntimeError("Нужна изолированная база")
    app.config.update(PR12=True, SESSION_COOKIE_NAME="pr12_session")

    @app.before_request
    def no_production_files():
        if request.path == "/api/etl" and request.method == "POST":
            return jsonify(error="Публикация рабочих файлов на стенде отключена."), 403

    server = create_server(app, host="127.0.0.1", port=0 if automated else 5100,
                           threads=4, max_request_body_size=4*1024*1024)
    url = f"http://127.0.0.1:{server.effective_port}"
    if not automated:
        print("Учебный стенд", url, "\nЛогины: demo_agronomist, demo_admin")
        print("Пароль только до остановки стенда:", password)
        print("Для завершения нажмите Ctrl+C.", flush=True)
        webbrowser.open(url)
        try:
            server.run()
        except KeyboardInterrupt:
            pass
        finally:
            server.close()
        return
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    try:
        rehearse(url, conn, password)
    finally:
        server.close()
        worker.join(timeout=4)


def rehearse(url, conn, password):
    def login(name):
        client = requests.Session()
        client.trust_env = False
        page = client.get(url+"/login",timeout=10)
        assert "Учебная база" in page.text
        home = send(client, "/login", page, username=name, password=password)
        assert home.status_code == 200 and "/login" not in home.url
        return client,home

    def send(client, path, page, **fields):
        csrf = re.search(r'name="csrf" value="([^"]+)"',page.text)[1]
        return client.post(url+path, data=dict(csrf=csrf,**fields), timeout=30)

    agr, home = login("demo_agronomist")
    assert "DEMO-08" in home.text
    assert "DEMO-08" in agr.get(url+"/?field=DEMO", timeout=10).text
    assert "Нет полей" in agr.get(url+"/?field=NONE", timeout=10).text
    card = agr.get(url+"/field/1", timeout=30)
    assert "Севооборот" in card.text and "Добавить наблюдение" in card.text
    print("S1 OK: DEMO-08, crop_history, season_yield")
    create = "/notes/new?field=1"
    form = agr.get(url+create,timeout=10)
    note = dict(title="Осмотр",body="После дождя")
    saved = send(agr,create,form,**note)
    assert note["body"] in saved.text
    duplicate=send(agr,create,form,**note)
    assert duplicate.status_code==409 and "Выберите другой" in duplicate.text
    assert conn.execute("SELECT count(*) FROM core.field_notes").fetchone()==(1,)
    print("N1 OK: duplicate 409, count=1")
    changed=send(agr,"/notes/1/edit",saved,revision=1,title="Осмотр",body="Повторный обход")
    assert "Повторный обход" in changed.text
    assert send(agr,"/notes/1/delete",changed,revision=2).status_code==422
    deleted=send(agr,"/notes/1/delete",changed,revision=2,confirm="yes")
    assert "Заметка удалена" in deleted.text
    assert conn.execute("SELECT count(*) FROM core.field_notes").fetchone()==(0,)
    print("S2 OK: CRUD, confirmation 422, count=0")
    assert agr.get(url+"/quality",timeout=10).status_code==403
    admin, queue = login("demo_admin")
    assert "DEMO-W" in queue.text and admin.get(url+"/notes",timeout=10).status_code==403
    assert admin.get(url+"/etl",timeout=10).status_code==200
    blocked = admin.post(url+"/api/etl", headers={"X-Agro-Local":"1"},
                         json={"action":"check"}, timeout=10)
    assert blocked.status_code == 403 and "отключена" in blocked.json()["error"]
    print("Isolation OK: ETL POST 403, filters DEMO / NONE OK")
    print("N2 OK: roles 403 / 403, ETL panel 200")
    done=send(admin,"/accept",queue,id=1,confirm="yes")
    assert "Событие журнала" in done.text
    assert send(admin,"/accept",queue,id=1,confirm="yes").status_code==409
    assert conn.execute("""SELECT status,resolved_by,(SELECT count(*) FROM system.audit_log
        WHERE action='dq_decision') FROM system.validation_errors WHERE error_id=1""").fetchone()==("accepted",1,1)
    print("S3 OK: accepted, actor 1, audit 1; N3 repeat 409")
    sample=agr.get(url+"/api/template",timeout=10)
    result=agr.post(url+"/api/batch",headers={"X-Agro-Local":"1"},data=sample.content,timeout=60)
    assert result.status_code==200 and "estimate" in result.text and len(result.text.splitlines())==2
    print("S4 OK: CSV, estimate, 1 row")
    for marker in ("6,37","3,21","Семена ПР13","125,0000","05.2024","14,6","7,8"):
        assert marker in card.text, marker
    print("TC-044 OK: soil, material and weather on card")
    err = admin.get(url+"/quality?level=ERROR",timeout=10)
    assert "Исправить площадь" in err.text
    def fix(client, page, value):
        return send(client,"/correct-area",page,id=2,area=value,confirm="yes")
    assert fix(agr,home,"22").status_code == 403
    assert fix(admin,err,"-3").status_code == 422
    assert conn.execute("SELECT area FROM staging.fields_raw WHERE raw_id=2").fetchone()==("-1",)
    print("TC-045 OK: agronomist 403, invalid 422, original intact")
    with conn.transaction():
        conn.execute("SET LOCAL ROLE ah9_data_admin")
        conn.execute("SET LOCAL agro.actor='1'")
        try:
            with conn.transaction():
                conn.execute("CALL system.correct_area(2,'0')")
        except Exception as exc:
            assert exc.sqlstate=='22023'
        else:
            raise AssertionError("zero accepted")
    with conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL ROLE ah9_data_admin")
        conn.execute("SET LOCAL agro.actor='1'")
        conn.execute("CALL system.correct_area(2,'13')")
    assert conn.execute("SELECT area FROM staging.fields_raw WHERE raw_id=2").fetchone()==("-1",)
    print("TC-046 OK: SQL 22023 and transaction rollback")
    fixed = fix(admin,err,"12,5")
    assert "Площадь исправлена" in fixed.text, fixed.status_code
    assert fix(admin,err,"14").status_code==409
    assert conn.execute("""SELECT area,validation_status,status,resolved_by FROM staging.fields_raw f
        JOIN system.validation_errors USING(batch_id,source_row_number) WHERE error_id=2""").fetchone()==("12.5","pending","resolved",1)
    assert conn.execute("""SELECT old_values->>'area',new_values->>'area' FROM system.audit_log
        WHERE action='correct_area'""").fetchall()==[("-1","12.5")]
    print("TC-047 OK: 12.5 pending, resolved, audit 1, repeat 409")
    print("REHEARSAL PASSED",flush=True)

