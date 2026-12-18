"""Единый сервер. Один процесс Waitress обслуживает все три модуля."""
import subprocess
import sys
from datetime import datetime
from threading import Lock, Thread

from analytics import app as analytics
from engine import Engine
from flask import jsonify, render_template, request
from sqlalchemy.exc import SQLAlchemyError
from . import calculator, access, workspace

ROOT = analytics.ROOT.parent
CHECKS = (ROOT / 'database/tests/02_verify_etl.sql').read_text(encoding='utf-8')
BATCHES = """
SELECT b.batch_id, b.source_type, b.status,
       (a.new_values->'source'->>'total')::int AS total,
       (a.new_values->'source'->>'published')::int AS published
FROM system.import_batches b LEFT JOIN system.audit_log a
ON a.batch_id=b.batch_id AND a.action='load_core' AND a.result='success'
ORDER BY b.batch_id DESC LIMIT 50
"""


def query(sql):
    with analytics.database.begin() as conn:
        conn.exec_driver_sql('SET TRANSACTION READ ONLY')
        conn.exec_driver_sql("SET LOCAL statement_timeout='60s'")
        return analytics.read(conn, sql)


class ImportJob:
    def __init__(self, refresh):
        self.refresh = refresh
        self.lock = Lock()
        self.status = dict(state='idle', message='Готов к запуску', checks=[])

    def start(self, action):
        with self.lock:
            if self.status['state'] == 'running':
                return False
            self.status = dict(state='running', action=action, checks=[],
                               message='Публикация данных' if action == 'apply' else 'Сверка данных')
            Thread(target=self.run, args=(action,), name='etl').start()
            return True

    def run(self, action):
        checks = []
        message = 'Проверьте CSV, журнал импорта и подключение к базе.'
        state = 'failed'
        try:
            if action == 'apply':
                subprocess.run([sys.executable, '-B', '-X', 'utf8', '-m', 'etl.run', '--apply'],
                               cwd=ROOT, timeout=3600, check=True)
            message = 'Не удалось сверить публикацию PostgreSQL.'
            checks = query(CHECKS)
            if checks and all(r['errors'] == 0 for r in checks):
                message = 'Не удалось обновить аналитику.'
                self.refresh()
                state, message = 'done', 'Сверка пройдена. Аналитика обновлена.'
            else:
                message = 'Есть расхождения. Снимок аналитики сохранён без изменений.'
        except (subprocess.SubprocessError, SQLAlchemyError, RuntimeError, OSError):
            pass
        except Exception:
            message = 'Внутренняя ошибка обновления.'
        finally:
            self.status = dict(state=state, action=action, message=message, checks=checks,
                               finished=datetime.now().isoformat(timespec='seconds'))


def make_app(db=None, gateway=None):
    model = Engine()
    app = analytics.make_app(model)
    access.install(app, gateway or access.connect())
    workspace.install(app)
    calculator.register(app, model, db)
    job = ImportJob(app.extensions['refresh'])

    @app.after_request
    def secure(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.errorhandler(SQLAlchemyError)
    def unavailable(error):
        if request.path.startswith('/api/'):
            return jsonify(error='Проверьте доступность PostgreSQL.'), 503
        return render_template('problem.html',message='Проверьте доступность PostgreSQL.'),503

    @app.get('/etl')
    def dashboard():
        return render_template('etl.html', batches=query(BATCHES), job=job.status,
                               loaded=app.extensions['snapshot'][3])

    @app.get('/api/etl')
    def status():
        return jsonify(batches=query(BATCHES), job=job.status)

    @app.post('/api/etl')
    def run():
        body = request.get_json(silent=True)
        if body not in ({'action':'check'}, {'action':'apply'}):
            return jsonify(error='Выберите проверку или публикацию.'), 422
        if not job.start(body['action']):
            return jsonify(error='ETL уже выполняется.'), 409
        return jsonify(accepted=True), 202

    return app
