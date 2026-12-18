"""Local read-only analysis of a published import."""
import csv
import io
import os
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from threading import Lock

from etl.db import engine as database
from sqlalchemy import text

ROOT = Path(__file__).resolve().parent
RESEARCH = Path(os.environ.get("AGRO_RESEARCH_ROOT") or ROOT.parent / 'data/ml_research/astra_experiments').resolve()
V5 = RESEARCH / 'v5'
sys.path[:0] = [str(V5), str(RESEARCH/'lib'), str(V5/'packages')]
from flask import Flask, abort, render_template, request, Response

PORT = 5095
SQL = (ROOT / 'fields.sql').read_text(encoding='utf-8')
WORK = """
SELECT o.operation_id, o.start_date, o.end_date, o.work_type, o.work_subtype,
       o.area, o.main_tech, o.add_tech, o.proc_depth, y.prod_purpose, y.prod_weight,
       y.yield_fact, r.validation_status, o.source_work_id
FROM core.operations o JOIN staging.works_raw r ON r.raw_id=o.source_raw_id
LEFT JOIN core.yields y USING(operation_id)
WHERE o.field_season_id=:id ORDER BY o.start_date, o.operation_id
"""
MATERIAL = """
SELECT m.operation_id, m.inv_item_date, m.inv_item_type, m.inv_item_name,
       m.inv_item_weight, m.inv_item_dose, u.unit_name, r.validation_status
FROM core.materials m JOIN core.units u USING(unit_id)
JOIN core.operations o USING(operation_id)
JOIN staging.materials_raw r ON r.raw_id=m.source_raw_id
WHERE o.field_season_id=:id ORDER BY m.inv_item_date, m.material_id
"""
WEATHER = """
SELECT date_trunc('month',date)::date AS month, count(*) AS days,
       avg(temp_mean) AS temp, min(temp_min) AS low, max(temp_max) AS high,
       sum(precipitation_sum) AS rain, count(precipitation_sum) AS rain_days,
       count(temp_mean) AS temp_days
FROM core.weather_daily JOIN core.weather_points USING(weather_point_id)
JOIN core.regions USING(region_id)
WHERE region_name=:region AND date>=make_date(:season-1,9,1)
  AND date<make_date(:season,9,1)
GROUP BY 1 ORDER BY 1
"""


def read(conn, sql, **params):
    return [dict(row) for row in conn.execute(text(sql), params).mappings()]


def snapshot(allow_empty=False):
    with database.begin() as conn:
        conn.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        conn.exec_driver_sql("SET LOCAL statement_timeout='60s'")
        rows = read(conn, SQL)
        expected = [conn.scalar(text(f'SELECT count(*) FROM core.{name}'))
                    for name in ('field_seasons', 'operations', 'materials', 'yields')]
        observed = [len(rows)] + [sum(r[k] for r in rows) for k in ('operations','materials','harvests')]
        if (not rows and not allow_empty) or observed != expected or len({(r['field'],r['season']) for r in rows}) != len(rows):
            raise RuntimeError('Проверьте публикацию ETL и кратность связей')
        return rows


def detail(row):
    with database.begin() as conn:
        conn.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        works = read(conn, WORK, id=row['id'])
        items = read(conn, MATERIAL, id=row['id'])
        weather = read(conn, WEATHER, season=row['season'], region=row['region'])
    if len(works)!=row['operations'] or len(items)!=row['materials']:
        abort(409, 'Данные изменились. Перезапустите аналитику.')
    linked = defaultdict(list)
    for item in items:
        linked[item['operation_id']].append(item)
    return dict(works=works, linked=linked, weather=weather)


def aggregate(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['season'],row['crop']].append(row)
    result = []
    for (year,crop), group in sorted(groups.items(), key=lambda x:(-x[0][0],x[0][1])):
        paired = [r for r in group if r['deviation'] is not None]
        area = sum(r['area'] for r in paired)
        def mean(key):
            if area:
                return sum(r['area']*r[key] for r in paired)/area
        result.append(dict(year=year,crop=crop,n=len(group),pairs=len(paired),area=area,
                           plan=mean('plan'),actual=mean('actual'),delta=mean('deviation')))
    return result


def export(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=';')
    def safe(v):
        if isinstance(v,str) and v.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + v
        return v
    writer.writerow(rows[0].keys())
    writer.writerows([safe(v) for v in r.values()] for r in rows)
    return Response(buffer.getvalue().encode('utf-8-sig'), content_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition':'attachment; filename=agrohelper.csv'})


def historical_input(row):
    # Match the historical v5 field-mode encoding, including the missing category.
    return dict(crop=row['crop'], region=row['region'], area=float(row['area']),
                previous=row['model_previous'] or 'unknown', period=f"{row['season']}-mar")


def make_app(model=None):
    app = Flask(__name__)
    app.config['UNIFIED'] = model is not None
    app.config['TRUSTED_HOSTS'] = ['127.0.0.1','localhost']
    lock = app.extensions['model_lock'] = Lock()

    def refresh():
        rows = snapshot(allow_empty=app.config['UNIFIED'])
        lookup = {r['id']:r for r in rows}
        options = {k:sorted({r[k] for r in rows}) for k in ('season','crop','region','reason')}
        loaded = datetime.now().strftime('%d.%m.%Y %H:%M:%S')
        app.extensions['snapshot'] = rows, lookup, options, loaded

    app.extensions['refresh'] = refresh
    refresh()

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store','X-Frame-Options':'DENY',
                                 'Referrer-Policy':'no-referrer',
                                 'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})
        return response

    @app.template_filter('num')
    def number(v, digits=2):
        return '—' if v is None else f'{v:,.{digits}f}'.replace(',', ' ').replace('.', ',')

    @app.get('/health')
    def health():
        if app.config['UNIFIED']:
            return dict(module='agrohelper',version=10)
        rows, _, _, loaded = app.extensions['snapshot']
        return dict(module='agrohelper' if app.config['UNIFIED'] else 'agrohelper-analytics',
                    rows=len(rows), loaded=loaded)

    @app.get('/')
    def index():
        rows, _, options, loaded = app.extensions['snapshot']
        filters = {k:request.args.get(k,'').strip() for k in [*options,'field']}
        matched = [r for r in rows if filters['field'].casefold() in r['field'].casefold()
                   and all(not filters[k] or str(r[k])==filters[k] for k in options)]
        if request.args.get('csv') and matched:
            return export(matched)
        pages = max(1,(len(matched)+29)//30)
        page = min(pages,max(1,request.args.get('page',1,type=int)))
        stats = aggregate(matched)
        return render_template('index.html',rows=matched[(page-1)*30:page*30],options=options,
                               filters=filters,page=page,pages=pages,stats=stats,loaded=loaded,
                               total=len(matched),area=sum(r['area'] for r in matched),
                               facts=sum(r['actual'] is not None for r in matched),
                               pairs=sum(s['pairs'] for s in stats))

    @app.get('/field/<int:key>')
    def field(key):
        nonlocal model
        rows, lookup, _, _ = app.extensions['snapshot']
        if key not in lookup:
            abort(404)
        row = lookup[key]
        history = [r for r in rows if r['field']==row['field']]
        if app.config['UNIFIED']:
            from backend.access import scoped
            with scoped() as conn:
                crops = read(conn, "SELECT season,previous FROM core.crop_history(:f,1900,2200)",f=row['field'])
                predecessors = {r['season']:r['previous'] for r in crops}
                history = [dict(r,predecessors=predecessors.get(r['season'])) for r in history]
                fresh = read(conn, """SELECT planned,actual,deviation
                    FROM core.season_yield(:year) WHERE season_key=:key""",
                    year=row['season'],key=key)
                if not fresh or (fresh[0]['planned'],fresh[0]['actual'],fresh[0]['deviation']) != (
                        row['plan'], row['actual'], row['deviation']):
                    return render_template('problem.html',
                        message='Показатели изменились. Попросите администратора обновить аналитику.'),409
        forecast = None
        note = 'Для этого сезона или сочетания культуры и региона нет расчёта v5.2.'
        if row['season']>=2024:
            try:
                with lock:
                    from engine import Engine
                    if model is None:
                        model = Engine()
                    if (row['season'],'mar',row['crop'],row['region']) in model.reg:
                        forecast = model.batch([historical_input(row)])[0]
                        if not row['model_previous']:
                            forecast['notes'].append('Предшественник неизвестен. Использована категория пропуска модели v5.2.')
            except (ImportError, OSError, RuntimeError, ValueError, KeyError):
                note = 'Проверьте локальный комплект моделей v5.2 и его зависимости.'
        return render_template('field.html',r=row,history=history,forecast=forecast,
                               note=note,**detail(row))
    return app

