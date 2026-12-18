"""Offline against local PostgreSQL, including frozen field-level checks."""
import csv
from collections import Counter
from math import isclose
from analytics.app import make_app, snapshot, V5, historical_input

def check():
    rows = snapshot()
    print(Counter(r['reason'] for r in rows))
    with (V5/'results/keys.csv').open(encoding='utf-8-sig') as file:
        labels = {(r['field'],int(r['season'])):float(r['target']) for r in csv.DictReader(file)}
    by_key = {(r['field'],r['season']):r for r in rows}
    matched = [by_key[k] for k,v in labels.items() if k in by_key and by_key[k]['actual']
               and isclose(float(by_key[k]['actual']),v,abs_tol=1e-8)]
    print('Reference targets',len(matched),len(labels),flush=True)
    from engine import Engine
    with (V5/'results/release_pred.csv').open(encoding='utf-8-sig') as file:
        reference = {r['field']:float(r['predicted']) for r in csv.DictReader(file)
                     if r['horizon']=='mar' and r['mode']=='field'}
    estimates = Engine().batch([historical_input(r) for r in matched])
    differences = [abs(reference[r['field']]-p['estimate']) for r,p in zip(matched,estimates)]
    print('Forecast differences',sum(v>1e-8 for v in differences),max(differences),flush=True)
    assert max(differences)<1e-8
    client = make_app().test_client()
    row = next(r for r in matched if r['materials'] and r['predecessors'])
    filters = {k:row[k] for k in ('field','region','crop','season','reason')}
    for params in [{},filters,dict(field='zzz-no-such-field'),dict(page='2')]:
        assert client.get('/',query_string=params).status_code==200
    output = client.get('/',query_string=dict(filters,csv=1))
    assert output.mimetype=='text/csv' and row['field'] in output.data.decode('utf-8-sig')
    for item in [row, next(r for r in rows if r['season']==2023 and not r['actual']),next(r for r in rows if not r['operations'])]:
        resp=client.get('/field/'+str(item['id']))
        assert resp.status_code==200
        if item==row:
            assert 'Ориентировочный диапазон' in resp.get_data(as_text=True)
            print('Demo ID',item['id'])
    assert client.get('/field/0').status_code==404
    assert client.post('/').status_code==405
    assert len(matched)==len(labels)==1387
    print('PASS')

if __name__=='__main__':
    check()
