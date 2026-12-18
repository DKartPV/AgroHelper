"""Сценарии работы агронома и администратора данных."""
from flask import abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .access import scoped
import re


def rows(db, sql, **params):
    return db.execute(text(sql),params).mappings().all()


def page():
    return min(max(request.args.get("page",1,type=int),1),1000000)


def install(app):
    @app.get("/registry")
    def registry():
        q = request.args.get("q","").strip()[:100]
        with scoped() as db:
            fields = rows(db, """SELECT f.field_number, r.region_name, s.season, c.crop_name,
                s.area FROM core.fields f JOIN core.field_seasons s USING(field_id)
                JOIN core.regions r USING(region_id) JOIN core.crops c USING(crop_id)
                WHERE strpos(lower(f.field_number),lower(:q))>0
                ORDER BY f.field_number,s.season DESC LIMIT 31 OFFSET :skip""",q=q,skip=(page()-1)*30)
        return render_template("registry.html",fields=fields,q=q,page=page())

    @app.get("/quality")
    def quality():
        severity = request.args.get("level","WARNING")
        status = request.args.get("status","open")
        q = request.args.get("q","").strip()[:100]
        if severity not in ("WARNING","ERROR") or status not in ("open","accepted","resolved"):
            abort(404)
        with scoped() as db:
            counts = db.execute(text("""SELECT count(*) FILTER(WHERE status='open' AND severity='WARNING'),
                count(*) FILTER(WHERE status='open' AND severity='ERROR'),
                count(*) FILTER(WHERE status='accepted') FROM system.validation_errors""")).one()
            results = rows(db, """SELECT e.error_id,e.source_row_number,e.rule_code,e.description,e.column_name,
                e.resolved_at,e.resolved_by,b.source_type,e.batch_id
                FROM system.validation_errors e JOIN system.import_batches b USING(batch_id)
                WHERE e.severity=:level AND e.status=:status AND (strpos(lower(e.rule_code),lower(:q))>0
                OR e.error_id::text=:q OR strpos(lower(e.description),lower(:q))>0)
                ORDER BY e.error_id LIMIT 21 OFFSET :skip""",
                level=severity,status=status,q=q,skip=(page()-1)*20)
            logs = rows(db, """SELECT log_id,entity_id,created_at,user_id FROM system.audit_log
                WHERE action='dq_decision' ORDER BY log_id DESC LIMIT 5""")
        return render_template("quality.html",items=results,logs=logs,counts=counts,
                               level=severity,status=status,q=q,page=page())

    @app.post("/correct-area")
    def correct_area():
        if not app.config.get("AREA_FIX"):
            abort(404)
        key = request.form.get("id", type=int)
        area = request.form.get("area","").strip().replace(",",".")
        if not key or not 0 < key < 2**63 or request.form.get("confirm") != "yes":
            return render_template("problem.html",message="Подтвердите исправление."),422
        if not re.fullmatch(r"[0-9]{1,10}(?:[.][0-9]{1,6})?",area) or float(area)<=0:
            return render_template("problem.html",message="Укажите положительную площадь в га, до 6 знаков после запятой."),422
        with scoped() as db:
            db.execute(text("CALL system.correct_area(:id,:area)"),dict(id=key,area=area))
        flash(f"Площадь исправлена на {area} га. Проверка DQ-03 пройдена. До публикации нужна полная проверка строки.")
        return redirect(url_for("quality",level="ERROR",status="resolved",q=key),303)

    @app.post("/accept")
    def accept():
        key = request.form.get("id",type=int)
        if not key or not 0<key<2**63 or request.form.get("confirm")!="yes":
            return render_template("problem.html",message="Подтвердите решение по предупреждению."),422
        with scoped() as db:
            db.execute(text("CALL system.accept_warning(:id,:actor)"),dict(id=key,actor=g.user.user_id))
            event = db.scalar(text("""SELECT log_id FROM system.audit_log WHERE action='dq_decision'
                AND entity_id=:key AND user_id=:actor ORDER BY log_id DESC LIMIT 1"""),
                dict(key=str(key),actor=g.user.user_id))
            if not event:
                abort(409)
        flash(f"Предупреждение № {key} принято. Событие журнала № {event}.")
        return redirect(url_for("quality",status="accepted",q=key),303)

    @app.get("/notes")
    def notes():
        field = request.args.get("field",type=int)
        q = request.args.get("q","").strip()[:100]
        if field and field not in app.extensions["snapshot"][1]:
            abort(404)
        with scoped() as db:
            result = rows(db, """SELECT n.*, f.field_number,s.season FROM core.field_notes n
                JOIN core.field_seasons s USING(field_season_id) JOIN core.fields f USING(field_id)
                WHERE (:field=0 OR n.field_season_id=:field)
                AND strpos(lower(n.title||' '||n.body||' '||f.field_number), lower(:q))>0
                ORDER BY changed_at DESC,n.note_id DESC LIMIT 21 OFFSET :skip""",
                q=q,field=field or 0,skip=(page()-1)*20)
        return render_template("notes.html",items=result,q=q,field=field,page=page(),
                               row=app.extensions["snapshot"][1].get(field))

    @app.route("/notes/new",methods=["GET","POST"])
    @app.route("/notes/<int:key>/edit",methods=["GET","POST"])
    @app.route("/notes/<int:key>/delete",methods=["GET","POST"])
    def note(key=None):
        deleting = request.path.endswith("/delete")
        if key is not None and not 0<key<2**63:
            abort(404)
        current = {}
        if key is not None:
            with scoped() as db:
                current = db.execute(text("SELECT * FROM core.field_notes WHERE note_id=:id"),
                                     dict(id=key)).mappings().first()
            if not current:
                abort(404)
        field = current.get("field_season_id",request.args.get("field",type=int))
        row = app.extensions["snapshot"][1].get(field)
        if row is None:
            abort(404)
        title = request.form.get("title",current.get("title","")).strip()
        body = request.form.get("body",current.get("body","")).strip()
        def form(message=None,status=200):
            return render_template("note.html",row=row,n=current,title=title,body=body,
                                   deleting=deleting,error=message),status
        if request.method=="GET":
            return form()
        if deleting and request.form.get("confirm")!="yes":
            return form("Подтвердите удаление.",422)
        if not deleting and (not 1<=len(title)<=90 or not 1<=len(body)<=1500 or "\x00" in title+body):
            return form("Укажите заголовок до 90 знаков и текст до 1 500 знаков.",422)
        params = dict(id=key,author=g.user.user_id,field=field,title=title,body=body,
                      rev=request.form.get("revision",type=int))
        if key and params["rev"]!=current["revision"]:
            return render_template("problem.html",message="Запись изменилась. Откройте свежую версию."),409
        if deleting:
            sql = "DELETE FROM core.field_notes WHERE note_id=:id AND revision=:rev"
        elif key:
            sql = """UPDATE core.field_notes SET title=:title,body=:body,
                     changed_at=now(),revision=revision+1 WHERE note_id=:id AND revision=:rev"""
        else:
            sql = """INSERT INTO core.field_notes(field_season_id,author_id,title,body)
                     VALUES (:field,:author,:title,:body)"""
        try:
            with scoped() as db:
                if db.execute(text(sql+" RETURNING note_id"),params).first() is None:
                    return render_template("problem.html",message="Запись уже изменена или удалена."),409
        except IntegrityError as exc:
            if exc.orig.sqlstate=="23505":
                return form("У этого поля уже есть заметка с таким заголовком. Выберите другой.",409)
            raise
        flash("Заметка удалена." if deleting else "Заметка сохранена.")
        return redirect(url_for("notes",field=field),303)

