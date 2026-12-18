"""HTTP routes compatible with the local v5 journal."""
from contextlib import closing
import csv
import datetime as dt
import io
import json
import sqlite3

from flask import request, jsonify, render_template, Response, abort
from engine import Invalid, numeric, ROOT
from analytics.app import historical_input


def register(web, svc, db):
    web.config['MAX_CONTENT_LENGTH'] = 3*1024*1024
    web.json.ensure_ascii = False
    db=db or ROOT/'state'/'journal.sqlite3'
    db.parent.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(db)) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS forecasts(id INTEGER PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL, actual REAL, recorded TEXT)')
        conn.commit()
    def now():return dt.datetime.now().astimezone().isoformat(timespec='seconds')
    @web.before_request
    def validate_request():
        if request.method=='POST' and request.path.startswith('/api/'):
            if request.headers.get('X-Agro-Local')!='1' or request.headers.get('Sec-Fetch-Site')=='cross-site' or request.headers.get('Origin',request.host_url.rstrip('/'))!=request.host_url.rstrip('/'):
                return jsonify(error='Расчёт доступен локально.'),403
    @web.errorhandler(Invalid)
    def invalid(e):return jsonify(error=str(e)),422
    @web.errorhandler(413)
    def large(e):return jsonify(error='Файл больше 3 МБ.'),413
    def field_data(key):
        row = web.extensions['snapshot'][1].get(key)
        if row is None:
            abort(404)
        return dict(field_id=key, field=row['field'], inputs=historical_input(row))

    @web.get('/api/fields/<int:key>')
    def field_inputs(key):
        return jsonify(field_data(key))

    @web.get('/calculator')
    def calculator():
        data = None
        if 'field_id' in request.args:
            data = field_data(request.args.get('field_id', type=int))
            svc.prepare(data['inputs'])
        return render_template('calculator.html', data=data)

    def predict(rows):
        with web.extensions['model_lock']:
            return svc.batch(rows)

    def calculate():
        inputs = request.get_json(silent=True)
        if isinstance(inputs, dict) and 'field_id' in inputs:
            key = inputs.pop('field_id')
            if type(key) is not int:
                raise Invalid('Неверный идентификатор поля.')
            data = field_data(key)
            if inputs and inputs != data['inputs']:
                raise Invalid('Параметры поля изменились. Обновите карточку.')
            result = predict([data['inputs']])[0]
            result.update(field_id=key, field=data['field'])
            if data['inputs']['previous'] == 'unknown':
                result['notes'].append('Предшественник неизвестен.')
            return result
        return predict([inputs])[0]

    @web.get('/api/options')
    def options():return jsonify(svc.options)
    @web.post('/api/forecast')
    def single():
        return jsonify(calculate())
    @web.post('/api/save')
    def save():
        value=calculate()
        with closing(sqlite3.connect(db)) as conn:
            cur=conn.execute('INSERT INTO forecasts(created,payload) VALUES(?,?)',(now(),json.dumps(value,ensure_ascii=False,allow_nan=False)))
            conn.commit()
            return jsonify(id=cur.lastrowid)
    def records(limit):
        with closing(sqlite3.connect(db)) as conn:
            row=conn.execute('SELECT id, created, payload, actual, recorded FROM forecasts ORDER BY id DESC LIMIT ?', (limit,))
            return [dict(id=i,created=t,actual=a,recorded=rec,**json.loads(p)) for i,t,p,a,rec in row]
    @web.get('/api/history')
    def history():return jsonify(records(100))
    @web.post('/api/actual/<int:i>')
    def actual(i):
        if i > 2**63-1: abort(404)
        d=request.get_json(silent=True)
        if not isinstance(d,dict) or set(d)!={'actual'}:raise Invalid('Нужно ввести фактическую урожайность.')
        a=numeric(d['actual'],'Урожайность')
        if a<0 or a>100:raise Invalid('Проверьте значение и единицы урожайности.')
        with closing(sqlite3.connect(db)) as conn:
            payload=conn.execute('SELECT payload FROM forecasts WHERE id=?',(i,)).fetchone()
            if payload is None:raise Invalid('Расчёт не найден.')
            if json.loads(payload[0])['season']>dt.date.today().year:raise Invalid('Факты за будущий год не принимаются.')
            cur=conn.execute('UPDATE forecasts SET actual=?,recorded=? WHERE id=? AND actual IS NULL',(a,now(),i))
            if cur.rowcount!=1:raise Invalid('Факт уже записан и зафиксирован.')
            conn.commit()
        return jsonify(ok=True)
    def export(rows,name,cols):
        buf=io.StringIO(newline='');w=csv.writer(buf,delimiter=';');w.writerow(cols)
        def clean(v):
            if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):return "'"+v
            return round(v,6) if isinstance(v,float) else v
        for row in rows:w.writerow([clean(row.get(k)) for k in cols])
        return Response(buf.getvalue().encode('utf-8-sig'),content_type='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename={name}.csv'})
    cols=['period','crop','region','area','previous']
    output=cols+['mode','estimate','reference','experimental','low','high','observed_2024','weather_end','peers','version','approved','unit','warning']
    def prepare(rows):
        for r in rows:r.update(warning=' '.join(r['notes']))
        return rows
    @web.get('/api/export')
    def journal():return export(prepare(records(-1)),'agro_history',['id','created','field_id','field']+output+['actual','recorded'])
    @web.get('/api/template')
    def sample():return export([dict(period='2027-dec',crop='Соя',region='Воронеж',area=150,previous='Яр.ячмень')],'agro_template',cols)
    @web.post('/api/batch')
    def batch():
        try:
            txt=request.get_data().decode('utf-8-sig')
            rd=csv.DictReader(io.StringIO(txt,newline=''),delimiter=';',strict=True)
            if rd.fieldnames!=cols:raise Invalid('Заголовок не совпадает с шаблоном CSV.')
            rows=[]
            for row in rd:
                if None in row or None in row.values():raise Invalid('Неверное количество столбцов в CSV.')
                rows.append(row)
                if len(rows)>3000:raise Invalid('Допустимо не более 3 000 строк.')
        except (UnicodeDecodeError,csv.Error):raise Invalid('Требуется CSV в кодировке UTF-8 с разделителем «точка с запятой».')
        return export(prepare(predict(rows)),'agro_forecast',output)

