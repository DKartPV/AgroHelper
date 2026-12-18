"""Integration checks with PostgreSQL reads and a disposable journal."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from getpass import getpass

from .app import make_app


def verify(db):
    app = make_app(db)
    app.testing = True
    def authenticated(name):
        test = app.test_client()
        test.get('/login')
        with test.session_transaction() as state:
            csrf = state['csrf']
        result = test.post('/login',data=dict(username=name,password=getpass(f'{name}: '),csrf=csrf))
        assert result.status_code==303, 'Не удалось войти'
        return test
    client = authenticated('agronomist')
    admin = authenticated('admin')
    get = client.get
    headers = {'X-Agro-Local': '1'}

    def post(path, body):
        return (admin if path=='etl' else client).post('/api/'+path, json=body, headers=headers)

    rows = app.extensions['snapshot'][0]
    assert get('/health').json['version'] == 10 and rows
    assert get('/').status_code == admin.get('/etl').status_code == 200
    assert get('/etl').status_code==403
    assert get('/?csv=1').mimetype == 'text/csv'
    assert get('/calculator').status_code == 200
    assert get('/api/options').json['crops']
    assert get('/api/history').json == []
    assert client.post('/api/etl').status_code == 403
    assert client.post('/api/save', headers={**headers, 'Origin':'http://localhost:9000'}).status_code == 403
    assert post('etl', {'action':'other'}).status_code == 422
    assert post('etl', {'action':'check'}).status_code == 202
    assert post('etl', {'action':'check'}).status_code == 409
    assert post('forecast', {'field_id':0}).status_code == 404
    assert post('forecast', {'field_id':True}).status_code == 422
    for row in rows:
        if row['actual'] is None or row['season'] != 2024:
            continue
        key = row['id']
        record = {'field_id': key}
        result = post('forecast', record)
        if result.status_code == 200:
            break
    else:
        raise AssertionError('Нет полей с доступным расчётом')
    inputs = get(f'/api/fields/{key}').json['inputs']
    assert 'actual' not in inputs
    assert post('forecast', inputs).json['estimate'] == result.json['estimate']
    assert post('forecast', dict(record, area=-1)).status_code == 422
    assert f'/calculator?field_id={key}' in get(f'/field/{key}').text
    assert get(f'/calculator?field_id={key}').status_code == 200
    saved = post('save', {**record, **inputs}).json['id']
    actual = {'actual':float(row['actual'])}
    assert post(f'actual/{saved}', actual).status_code == 200
    assert post(f'actual/{saved}', actual).status_code == 422
    entry = get('/api/history').json[0]
    assert entry['field_id'] == key and entry['actual'] == actual['actual']
    assert entry['estimate'] == result.json['estimate']
    assert 'field_id' in get('/api/export').text
    sample = get('/api/template').data
    batch = client.post('/api/batch', headers=headers, data=sample)
    assert batch.mimetype == 'text/csv' and 'estimate' in batch.text
    deadline = monotonic()+120
    while (job := admin.get('/api/etl').json['job'])['state']=='running':
        assert monotonic() < deadline
        sleep(1)
    assert job['state']=='done', job
    assert rows is not app.extensions['snapshot'][0]
    print('OK', len(rows), 'rows, field', key, 'checks',len(job['checks']))


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        verify(Path(temp)/'test.sqlite3')
