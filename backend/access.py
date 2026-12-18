"""Авторизация единого локального приложения. Роль выбирает сервер."""
from contextlib import contextmanager
import secrets
from threading import Lock
from time import monotonic

from flask import abort, flash, g, jsonify, redirect, render_template, request, session
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from werkzeug.security import check_password_hash, generate_password_hash

from etl.db import DATABASE_URL
from .provision import LOCAL

ROLES = {"admin": "ah9_data_admin", "agronomist": "ah9_agronomist"}
ADMIN = {"/quality", "/accept", "/correct-area", "/etl", "/api/etl", "/registry"}


def connect():
    secret = (LOCAL / "gateway.key").read_text(encoding="ascii").strip()
    return create_engine(DATABASE_URL.set(username="ah10_gateway", password=secret),
                         pool_pre_ping=True, hide_parameters=True)


@contextmanager
def scoped():
    with g.gateway.begin() as db:
        db.exec_driver_sql("SET LOCAL ROLE " + ROLES[g.user.role])
        db.execute(text("SELECT set_config('agro.actor',:uid,true)"), {"uid": str(g.user.user_id)})
        db.exec_driver_sql("SET LOCAL statement_timeout='30s'")
        yield db


def install(app, gateway):
    # Совместимость с ПР № 10 до установки миграции 10_access_version.sql.
    with gateway.connect() as conn:
        app.config["AREA_FIX"] = bool(conn.scalar(text("""SELECT EXISTS(
            SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='system' AND p.proname='correct_area' AND p.prokind='p')""")))
        versioned = conn.scalar(text("""SELECT EXISTS (
            SELECT 1 FROM information_schema.columns WHERE table_schema='system'
            AND table_name='users' AND column_name='access_version')"""))
    version_sql = "access_version" if versioned else "1::bigint"
    if not versioned:
        app.logger.warning("Схема ПР 10. Установите 10_access_version.sql и перезапустите сервер.")
    app.config.update(SECRET_KEY=secrets.token_bytes(32), SESSION_COOKIE_NAME="agro_session",
                      SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_HTTPONLY=True)
    active, failures, lock = {}, [], Lock()
    dummy = generate_password_hash(secrets.token_urlsafe(24))

    def error(message, status):
        if request.path.startswith("/api/"):
            return jsonify(error=message), status
        return render_template("problem.html", message=message), status

    @app.errorhandler(403)
    def denied(_):
        return error("Для этой операции нужны другие права доступа.", 403)

    @app.errorhandler(404)
    def missing(_):
        return error("Запись не найдена. Обновите список.", 404)

    @app.errorhandler(DBAPIError)
    def database_error(exc):
        code = getattr(exc.orig, "sqlstate", None)
        if code == "42501":
            return denied(exc)
        if code == "P8013":
            return error("Строка недоступна или уже исправлена.",409)
        if code in ("P0002", "P8001"):
            return error("Предупреждение уже обработано или недоступно.", 409)
        if code in ("23503", "23505", "23514"):
            return error("Сохранение отклонено. Проверьте запись и обновите список.", 409)
        return error("База данных недоступна. Повторите попытку позже.", 503)

    @app.before_request
    def authorize():
        if request.endpoint in ("static", "health"):
            return
        g.gateway = gateway
        g.csrf = session.setdefault("csrf", secrets.token_hex(24))
        if request.method == "POST" and not request.path.startswith("/api/"):
            if not secrets.compare_digest(g.csrf.encode(), request.form.get("csrf","").encode()):
                return error("Форма устарела. Обновите страницу.", 403)
        if request.endpoint == "login":
            return
        sid = session.get("sid")
        with lock:
            actor = active.get(sid)
            if actor and actor[1] < monotonic():
                active.pop(sid, None)
                actor = None
        if actor:
            with gateway.connect() as db:
                g.user = db.execute(text(f"""SELECT user_id,username,role FROM system.users
                    WHERE user_id=:id AND role=:r AND is_active AND {version_sql}=:ver"""),
                    dict(id=actor[0],r=actor[2],ver=actor[3])).first()
            if not g.user:
                # Отозвать серверные сеансы, даже если клиент сохранил старую cookie.
                with lock:
                    for token, account in list(active.items()):
                        if account[0] == actor[0]:
                            active.pop(token, None)
                session.clear()
        if not g.get("user"):
            if request.path.startswith("/api/"):
                return jsonify(error="Войдите в систему."), 401
            return redirect("/login",303)
        if request.endpoint == "logout":
            return
        admin = g.user.role == "admin"
        if request.path == "/" and admin:
            return redirect("/quality",303)
        if admin != (request.path in ADMIN):
            abort(403)

    @app.route("/login", methods=["GET","POST"])
    def login():
        if request.method == "GET":
            return render_template("login.html")
        name, password = request.form.get("username","").strip(), request.form.get("password","")
        with lock:
            failures[:] = [t for t in failures if t > monotonic()-60]
            if len(failures)>=10:
                return render_template("login.html", error="Повторите вход через минуту."),429
            failures.append(monotonic())
        with gateway.connect() as db:
            user = db.execute(text(f"""SELECT user_id,role,password_hash,{version_sql} AS access_version FROM system.users
                WHERE username=:name AND is_active"""), dict(name=name[:101])).first()
        try:
            ok = check_password_hash(user.password_hash if user else dummy, password[:513])
        except ValueError:
            ok = False
        if not ok or not user or user.role not in ROLES or len(password)>512:
            return render_template("login.html",error="Проверьте логин и пароль."),401
        sid = secrets.token_urlsafe(32)
        with lock:
            active.pop(session.get("sid"),None)
            for k in list(active):
                if active[k][1]<monotonic():
                    del active[k]
            active[sid] = (user.user_id,monotonic()+8*3600,user.role,user.access_version)
            if failures:
                failures.pop()
        session.clear()
        session["sid"] = sid
        return redirect("/quality" if user.role=="admin" else "/",303)

    @app.post("/logout")
    def logout():
        with lock:
            active.pop(session.get("sid"),None)
        session.clear()
        return redirect("/login",303)

