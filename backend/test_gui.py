"""Windows. Временный PostgreSQL со случайными ключами, без подключения к рабочей базе."""
from pathlib import Path
import tempfile, secrets, subprocess as sp, socket, psycopg, os
from backend.provision import install_sql
from backend.verify_gui import exercise
from werkzeug.security import generate_password_hash
from sqlalchemy import create_engine
if __name__ == '__main__':
    bin = Path(os.environ.get('PG_BIN', 'D:/PostgreSQL_Server/bin'))
    with tempfile.TemporaryDirectory(prefix='pr10_') as tmp:
        t = Path(tmp)
        data = t / 'demo'
        pw = secrets.token_urlsafe(27)
        (t / 'pw').write_text(pw, encoding='ascii')

        def run(exe, *args):
            out = sp.run([bin / (exe + '.exe'), '-D', data, *args], stdout=sp.DEVNULL, stderr=sp.DEVNULL, stdin=sp.DEVNULL, creationflags=sp.CREATE_NO_WINDOW)
            if out.returncode:
                raise RuntimeError(exe)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        run('initdb', '-U', 'pr10', '-A', 'scram-sha-256', '-E', 'UTF8', '--locale=C', '--pwfile=' + str(t / 'pw'))
        run('pg_ctl', '-l', t / 'postgres.log', '-w', '-o', f'-h 127.0.0.1 -p {port}', 'start')
        try:

            def con(name):
                return psycopg.connect(user='pr10', password=pw, dbname=name, host='127.0.0.1', port=port, autocommit=True)
            with con('postgres') as c:
                c.execute('CREATE DATABASE agrohelper')
            with con('agrohelper') as c:
                c.add_notice_handler(lambda d: print(d.message_primary))
                c.execute("SET agro.disposable='yes'")
                for file in sorted(Path('database').glob('0[1-5]*.sql')) + [Path('database/tests/07_gui_seed.sql'), Path('database/07_pr8.sql'), Path('database/tests/03_pr8.sql')]:
                    c.execute(file.read_text(encoding='utf8'))
                service = secrets.token_urlsafe(32)
                from backend.provision import verifier
                c.execute(Path('database/06_create_app_role.sql').read_text(encoding='utf8'))
                c.execute("ALTER ROLE agrohelper_app PASSWORD '" + verifier(service) + "'")
                c.execute(Path('database/08_roles.sql').read_text(encoding='utf8'))
                c.execute(Path('database/tests/04_roles.sql').read_text(encoding='utf8'))
                gate = secrets.token_urlsafe(34)
                c.execute(install_sql(gate))
                c.execute(Path('database/10_access_version.sql').read_text(encoding='utf8'))
                for script in ('database/08_roles.sql', 'database/tests/04_roles.sql', 'database/tests/05_service.sql'):
                    c.execute(Path(script).read_text(encoding='utf8'))
                c.execute("INSERT INTO system.users(username,password_hash,role) VALUES('demo_second','!','agronomist')")
                c.execute(Path('database/11_correct_area.sql').read_text(encoding='utf8'))
                c.execute(Path('database/tests/10_pr13_seed.sql').read_text(encoding='utf8'))
                secret = secrets.token_urlsafe(24)
                c.execute('UPDATE system.users SET password_hash=%s', (generate_password_hash(secret),))
                os.environ.update(DB_NAME='agrohelper', DB_HOST='127.0.0.1', DB_PORT=str(port), DB_USER='agrohelper_app', DB_PASSWORD=service)
                from backend.app import make_app
                from etl.db import DATABASE_URL, engine
                gateway = create_engine(DATABASE_URL.set(username='ah10_gateway', password=gate), hide_parameters=True)
                try:
                    app = make_app(t / 'test.sqlite3', gateway)
                    import sys
                    if "--demo" in sys.argv or "--rehearse" in sys.argv:
                        from backend.predefense import present
                        present(app, c, secret, "--rehearse" in sys.argv)
                    else:
                        exercise(app, c, secret)
                finally:
                    gateway.dispose()
                    engine.dispose()
        finally:
            run('pg_ctl', '-w', 'stop')
