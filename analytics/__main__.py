import json
import sys
import webbrowser
from urllib.request import build_opener, ProxyHandler

from analytics.app import PORT, make_app
from waitress import create_server


def main():
    url = f'http://127.0.0.1:{PORT}/'
    local = build_opener(ProxyHandler({}))
    try:
        with local.open(url+'health',timeout=3) as response:
            if json.load(response).get('module')!='agrohelper-analytics':
                raise RuntimeError('Порт занят другим приложением')
    except OSError:
        server = create_server(make_app(), host='127.0.0.1', port=PORT, threads=4)
        print(url, 'Ctrl+C для остановки', flush=True)
        if '--no-browser' not in sys.argv:
            webbrowser.open(url)
        server.run()
    else:
        if '--no-browser' not in sys.argv:
            webbrowser.open(url)


if __name__ == '__main__':
    from backend.__main__ import main as secured_main
    secured_main()
