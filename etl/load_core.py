"""Publish the initial four AgroHelper batches. Default mode rolls back."""
import argparse
import json
from collections import Counter

from sqlalchemy import text

from etl.config import DATA_SOURCES, EXPECTED_COLUMNS
from etl.db import engine
from etl.extract import read_source
from etl.load_staging import get_admin_id
from etl.validate import SOURCES, SOIL, Validation, clean, number, parse_date

# Same regional reference points as notebooks/01_weather_enrichment.ipynb.
POINTS = {
    "Алтай": (53.3474, 83.7784), "Башкирия": (54.7388, 55.9721),
    "Воронеж": (51.6720, 39.1843), "Калуга": (54.5138, 36.2612),
    "Курск": (51.7304, 36.1926), "Москва": (55.7558, 37.6173),
    "Новосибирск": (55.0084, 82.9357), "Оренбург": (51.7682, 55.0969),
    "Рязань": (54.6292, 39.7364), "СПб": (59.9343, 30.3351),
    "Самара": (53.1959, 50.1002), "Татарстан": (55.7961, 49.1064),
    "Тюмень": (57.1530, 65.5343),
}
TARGET = dict(fields='field_seasons', works='operations', materials='materials',
              weather='weather_daily')
TABLES = ('regions', 'crops', 'units', 'fields', 'field_seasons', 'predecessors',
          'soil_indicators', 'operations', 'materials', 'yields', 'weather_points',
          'weather_daily')


def counts(conn):
    return {table: conn.scalar(text(f'SELECT count(*) FROM core.{table}'))
            for table in TABLES}


def batches_for_update(conn):
    conn.execute(text("SET LOCAL lock_timeout = '10s'"))
    for source in sorted(SOURCES):
        conn.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key)::bigint)'),
                     {'key': 'agrohelper_import_' + source})
    rows = conn.execute(text("""
        SELECT batch_id, source_type, status FROM system.import_batches
        WHERE status <> 'failed' ORDER BY batch_id FOR UPDATE
    """)).mappings().all()
    batches = {r.source_type: r for r in rows}
    if len(rows) != 4 or set(batches) != set(SOURCES):
        raise RuntimeError('Ожидается один пакет каждого из четырёх источников')
    return batches


def checked_rows(conn, batches):
    data = {}
    for source, batch in batches.items():
        table = DATA_SOURCES[source]['table']
        rows = [dict(r) for r in conn.execute(text(f"""
            SELECT * FROM staging.{table} WHERE batch_id=:id
            ORDER BY source_row_number FOR UPDATE
        """), {'id': batch.batch_id}).mappings()]
        frame = read_source(source)
        columns = ['source_row_number', *EXPECTED_COLUMNS[source]]
        if not rows or len(rows) != len(frame) or any(
            tuple(row[k] for k in columns) != values
            for row, values in zip(rows, frame[columns].itertuples(index=False, name=None))
        ):
            raise RuntimeError(f'{source}: CSV и staging различаются. Требуется отдельный импорт.')
        data[source] = rows
    print('Проверяю DQ-01–DQ-22', flush=True)
    check = Validation(data).run()
    keys = ('batch_id', 'source_row_number', 'rule_code', 'column_name', 'severity')
    expected = Counter(tuple(issue[k] for k in keys) for issue in check.issues)
    actual = Counter(tuple(r) for r in conn.execute(text("""
        SELECT batch_id, source_row_number, rule_code, column_name, severity
        FROM system.validation_errors WHERE batch_id = ANY(:ids)
    """), {'ids': [b.batch_id for b in batches.values()]}))
    if actual != expected:
        raise RuntimeError(f'Журнал DQ расходится с проверкой (+{sum((expected-actual).values())}, -{sum((actual-expected).values())})')
    withheld = {(e['batch_id'], e['source_row_number']) for e in check.issues
                if e['rule_code'] in ('DQ-21', 'DQ-22')}
    excluded = check.conflicting_works | check.duplicate_works
    ready = {}
    summary = {}
    for source, rows in data.items():
        status = check.status[source]
        if any(r['validation_status'] != status[r['raw_id']] for r in rows):
            raise RuntimeError(f'{source}: статусы расходятся с проверкой')
        ready[source] = [r for r in rows if r['validation_status'] != 'error'
                         and not (source == 'works' and r['raw_id'] in excluded)]
        stats = dict(Counter(status.values()), total=len(rows), published=len(ready[source]))
        if source == 'works':
            stats.update(conflict=len(check.conflicting_works), duplicate=len(check.duplicate_works))
        summary[source] = stats
        print(source, stats, flush=True)
    return ready, withheld, summary


def optional(row, key):
    return clean(row[key]) or None


def predecessors(row):
    return sorted({part.strip() for part in clean(row['crop_predecessor']).split(';')
                   if part.strip()})


def soil(row, withheld):
    values = tuple(number(row[k]) for k in SOIL)
    if all(v == 0 for v in values) or (row['batch_id'], row['source_row_number']) in withheld:
        return (None,) * 4
    return values


def publish(conn, data, withheld):
    sizes = {}

    def copy(table, columns, records):
        # Table and column names are constants in this module.
        with conn.connection.driver_connection.cursor() as cur:
            with cur.copy(f'COPY core.{table} ({columns}) FROM STDIN') as stream:
                size = 0
                for record in records:
                    stream.write_row(record)
                    size += 1
        sizes[table] = size
        print('core.' + table, size, flush=True)

    def lookup(table, key, identifier):
        return dict(conn.execute(text(f'SELECT {key}, {identifier} FROM core.{table}')).all())

    fields, works, materials, weather = (data[key] for key in SOURCES)
    sites = {clean(r['region']) for r in weather}
    regions = sites | {clean(r['region']) for r in fields}
    crops = {clean(r['crop']) for r in fields} | {p for r in fields for p in predecessors(r)}
    units = {clean(r['inv_item_unit']) for r in materials}
    copy('regions', 'region_name', ((v,) for v in sorted(regions)))
    copy('crops', 'crop_name', ((v,) for v in sorted(crops)))
    copy('units', 'unit_name', ((v,) for v in sorted(units)))
    region_id = lookup('regions', 'region_name', 'region_id')
    crop_id = lookup('crops', 'crop_name', 'crop_id')
    unit_id = lookup('units', 'unit_name', 'unit_id')
    copy('fields', 'field_number,region_id',
         sorted({(clean(r['field']), region_id[clean(r['region'])]) for r in fields}))
    field_id = lookup('fields', 'field_number', 'field_id')
    copy('field_seasons', 'field_id,season,crop_id,land_type,fertility_score,crop_yearold,'
         'area,hybrid,reproduction,seed_origin,technology,yield_plan,source_raw_id',
         ((field_id[clean(r['field'])], int(r['season']), crop_id[clean(r['crop'])],
           optional(r,'land_type'), number(r['fertility_score']), number(r['crop_yearold']),
           number(r['area']), optional(r,'hybrid'), optional(r,'reproduction'),
           optional(r,'seed_origin'), optional(r,'technology'), number(r['yield_plan']),
           r['raw_id']) for r in fields))
    season_id = lookup('field_seasons', 'source_raw_id', 'field_season_id')
    by_field = {(clean(r['field']), int(r['season'])): season_id[r['raw_id']] for r in fields}
    copy('predecessors', 'field_season_id,crop_id',
         ((season_id[r['raw_id']], crop_id[p]) for r in fields for p in predecessors(r)))
    copy('soil_indicators', 'field_season_id,ph,humus,p2o5,k2o',
         ((season_id[r['raw_id']], *soil(r, withheld)) for r in fields))
    copy('operations', 'field_season_id,source_work_id,work_type,work_subtype,start_date,'
         'end_date,area,main_tech,add_tech,proc_depth,source_raw_id',
         ((by_field[clean(r['field']), int(r['season'])], clean(r['work_id']),
           clean(r['work_type']), optional(r,'work_subtype'), parse_date(r['start_date']),
           parse_date(r['end_date']), number(r['area']), optional(r,'main_tech'),
           optional(r,'add_tech'), number(r['proc_depth']), r['raw_id']) for r in works))
    operation_id = lookup('operations', 'source_work_id', 'operation_id')
    copy('materials', 'operation_id,unit_id,inv_item_type,inv_item_name,inv_item_weight,'
         'inv_item_dose,inv_item_date,source_raw_id',
         ((operation_id[clean(r['work_id'])], unit_id[clean(r['inv_item_unit'])],
           optional(r,'inv_item_type'), clean(r['inv_item_name']), number(r['inv_item_weight']),
           number(r['inv_item_dose']), parse_date(r['inv_item_date']), r['raw_id'])
          for r in materials))
    copy('yields', 'operation_id,prod_purpose,prod_weight,prod_dry_perc,prod_humid,prod_impur,yield_fact',
         ((operation_id[clean(r['work_id'])], optional(r,'prod_purpose'), number(r['prod_weight']),
           number(r['prod_dry_perc']), number(r['prod_humid']), number(r['prod_impur']),
           number(r['yield_fact'])) for r in works if clean(r['work_type']).casefold() == 'уборка'))
    copy('weather_points', 'region_id,latitude,longitude',
         ((region_id[name], *POINTS[name]) for name in sorted(sites)))
    point_id = lookup('weather_points', 'region_id', 'weather_point_id')
    copy('weather_daily', 'weather_point_id,date,temp_mean,temp_min,temp_max,precipitation_sum,source_raw_id',
         ((point_id[region_id[clean(r['region'])]], parse_date(r['date']), number(r['temp_mean']),
           number(r['temp_min']), number(r['temp_max']), number(r['precipitation_sum']),
           r['raw_id']) for r in weather))
    if counts(conn) != sizes:
        raise RuntimeError('Расхождение количества записей core')
    return sizes


def verify(conn, ready):
    for source, table in TARGET.items():
        ids = set(conn.scalars(text(f'SELECT source_raw_id FROM core.{table}')))
        if ids != {r['raw_id'] for r in ready[source]}:
            raise RuntimeError(f'{source}: расходятся ссылки на исходные записи')
    bad = conn.scalar(text("""
        SELECT count(*) FROM core.materials m
        JOIN staging.materials_raw r ON r.raw_id=m.source_raw_id
        JOIN core.operations o USING (operation_id)
        JOIN core.field_seasons s USING (field_season_id)
        JOIN core.fields f USING (field_id)
        WHERE trim(r.work_id) IS DISTINCT FROM o.source_work_id
           OR trim(r.field) IS DISTINCT FROM f.field_number
    """))
    if bad:
        raise RuntimeError(f'Некорректных связей материалов: {bad}')


def run(apply=False):
    with engine.connect() as conn, conn.begin() as tx:
        admin = get_admin_id(conn)
        batches = batches_for_update(conn)
        states = {b.status for b in batches.values()}
        done = states <= {'completed', 'partial'}
        if not done and states != {'pending'}:
            raise RuntimeError('Проверьте состояния пакетов')
        ready, withheld, summary = checked_rows(conn, batches)
        if done:
            verify(conn, ready)
            for source, batch in batches.items():
                saved = conn.execute(text("""
                    SELECT new_values FROM system.audit_log
                    WHERE action='load_core' AND result='success' AND batch_id=:id
                """), {'id': batch.batch_id}).scalar_one()
                if saved['counts'] != counts(conn) or saved['source'] != summary[source]:
                    raise RuntimeError('Текущие счётчики расходятся с журналом')
            print('Пакеты уже опубликованы. Ссылки и счётчики проверены.')
            return
        if any(counts(conn).values()):
            raise RuntimeError('Первичная загрузка требует пустой core')
        conn.execute(text("UPDATE system.import_batches SET status='processing' WHERE batch_id=ANY(:ids)"),
                     {'ids': [b.batch_id for b in batches.values()]})
        sizes = publish(conn, ready, withheld)
        verify(conn, ready)
        for source, batch in batches.items():
            info = summary[source]
            state = 'completed' if info['published'] == info['total'] else 'partial'
            conn.execute(text("UPDATE system.import_batches SET status=:state WHERE batch_id=:id"),
                         {'state': state, 'id': batch.batch_id})
            conn.execute(text("""
                INSERT INTO system.audit_log
                (user_id,batch_id,action,entity_type,entity_id,new_values,result,description)
                VALUES (:admin,:id,'load_core',:table,:key,CAST(:payload AS jsonb),'success',:description)
            """), dict(admin=admin, id=batch.batch_id, table=TARGET[source], key=str(batch.batch_id),
                      payload=json.dumps(dict(counts=sizes, source=info)),
                      description=f"{source}: {info['published']} / {info['total']} ({state})"))
        if not apply:
            tx.rollback()
    print('COMMIT' if apply else 'ROLLBACK')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Зафиксировать публикацию')
    run(parser.parse_args().apply)

