import json
import sys
import webbrowser
from urllib.request import build_opener, ProxyHandler

from .app import make_app
from waitress import create_server


PORT = 5099


def main():
    url = f'http://127.0.0.1:{PORT}/'
    local = build_opener(ProxyHandler({}))
    try:
        with local.open(url+'health',timeout=3) as response:
            info=json.load(response)
            if info.get('module')!='agrohelper' or info.get('version')!=10:
                raise RuntimeError('Порт 5099 занят. Остановите предыдущий экземпляр перед запуском.')
    except OSError:
        server = create_server(make_app(), host='127.0.0.1', port=PORT, threads=6, max_request_body_size=4*1024*1024)
        print(url, 'Ctrl+C для остановки', flush=True)
        if '--no-browser' not in sys.argv:
            webbrowser.open(url)
        server.run()
    else:
        if '--no-browser' not in sys.argv:
            webbrowser.open(url)


if __name__ == '__main__':
    main()


