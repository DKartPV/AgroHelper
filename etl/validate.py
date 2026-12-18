import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import text

from etl.config import DATA_SOURCES, EXPECTED_COLUMNS
from etl.db import engine


SOURCES = ('fields', 'works', 'materials', 'weather')
SOIL = ('ph', 'humus', 'p2o5', 'k2o')
ERROR = 'ERROR'
WARNING = 'WARNING'


def clean(value):
    return '' if value is None else str(value).strip()


def number(value):
    value = clean(value)
    if not value:
        return None
    if not re.fullmatch(r'[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)', value):
        raise ValueError('Некорректное число')
    try:
        result = Decimal(value.replace(',', '.'))
    except InvalidOperation as exc:
        raise ValueError('Некорректное число') from exc
    if not result.is_finite():
        raise ValueError('Некорректное число')
    return result


def season_key(value):
    value = clean(value)
    if not re.fullmatch(r'[0-9]{4}', value):
        return None
    year = int(value)
    return year if year > 0 else None


def parse_date(value):
    value = clean(value)
    if not value:
        return None
    for fmt in ('%d.%m.%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError('Некорректная дата')


class Validation:
    def __init__(self, datasets):
        self.datasets = datasets
        self.issues = []
        self.status = {
            source: {row['raw_id']: 'valid' for row in rows}
            for source, rows in datasets.items()
        }
        self.conflicting_works = set()
        self.duplicate_works = set()

    def issue(self, source, row, code, column, severity, description):
        self.issues.append({
            'batch_id': row['batch_id'],
            'source_row_number': row['source_row_number'],
            'rule_code': code,
            'column_name': column,
            'original_value': row.get(column),
            'description': description,
            'severity': severity,
        })
        old = self.status[source][row['raw_id']]
        if severity == ERROR:
            self.status[source][row['raw_id']] = 'error'
        elif old == 'valid':
            self.status[source][row['raw_id']] = 'warning'

    def numeric(self, source, row, code, column, minimum=None,
                maximum=None, required=False, positive=False, integer=False):
        try:
            value = number(row.get(column))
        except ValueError:
            self.issue(source, row, code, column, ERROR, 'Некорректный числовой формат')
            return None
        if value is None:
            if required:
                self.issue(source, row, code, column, ERROR, 'Обязательное число отсутствует')
            return None
        if ((minimum is not None and value < minimum)
                or (maximum is not None and value > maximum)
                or (positive and value <= 0)
                or (integer and value != value.to_integral_value())):
            self.issue(source, row, code, column, ERROR, 'Число вне допустимого диапазона или типа')
        return value

    def dated(self, source, row, code, column, required=False):
        try:
            value = parse_date(row.get(column))
        except ValueError:
            self.issue(source, row, code, column, ERROR, 'Некорректная календарная дата')
            return None
        if value is None and required:
            self.issue(source, row, code, column, ERROR, 'Обязательная дата отсутствует')
        return value

    def validate_fields(self):
        rows = self.datasets['fields']
        groups = defaultdict(list)
        regions = defaultdict(set)
        for row in rows:
            field = clean(row['field'])
            season = season_key(row['season'])
            region = clean(row['region'])
            for column in ('field', 'region', 'crop', 'land_type'):
                if not clean(row[column]):
                    self.issue('fields', row, 'DQ-01', column, ERROR, 'Обязательное значение отсутствует')
            if season is None:
                self.issue('fields', row, 'DQ-01', 'season', ERROR, 'Некорректный или отсутствующий сезон')
            if field and season is not None:
                groups[field, season].append(row)
            if field and region:
                regions[field].add(region)
            self.numeric('fields', row, 'DQ-03', 'area', required=True, positive=True)
            for column in ('fertility_score', 'yield_plan', 'crop_yearold'):
                self.numeric('fields', row, 'DQ-01', column, minimum=0,
                             integer=(column == 'crop_yearold'))
            soil = {column: self.numeric('fields', row, 'DQ-04', column, minimum=0,
                                        maximum=14 if column == 'ph' else None)
                    for column in SOIL}
            if all(value == 0 for value in soil.values()):
                self.issue('fields', row, 'DQ-05', 'ph', WARNING,
                           'Все четыре показателя почвы равны нулю; при преобразовании использовать NULL')
            else:
                for column, value in soil.items():
                    if value == 0:
                        self.issue('fields', row, 'DQ-05', column, WARNING, 'Подозрительное нулевое значение почвы')
            if soil['humus'] is not None and soil['humus'] > 100:
                self.issue('fields', row, 'DQ-05', 'humus', WARNING, 'Аномальный гумус; требуется уточнение единицы измерения')
            predecessor = clean(row['crop_predecessor'])
            if predecessor and any(not part.strip() for part in predecessor.split(';')):
                self.issue('fields', row, 'DQ-06', 'crop_predecessor', ERROR, 'Пустой элемент в списке предшественников')
        for group in groups.values():
            if len(group) > 1:
                for row in group:
                    self.issue('fields', row, 'DQ-02', 'field', ERROR, 'Повтор сочетания номера поля и сезона')
        for row in rows:
            if len(regions[clean(row['field'])]) > 1:
                self.issue('fields', row, 'DQ-01', 'region', ERROR, 'Один номер поля связан с разными регионами')
        return {key for key, group in groups.items() if len(group) == 1
                and self.status['fields'][group[0]['raw_id']] != 'error'}

    def validate_soil_history(self):
        groups = defaultdict(list)
        for row in self.datasets['fields']:
            field = clean(row['field'])
            season = season_key(row['season'])
            if field and season is not None:
                groups[field, season].append(row)

        mapping = (('ph', 'p2o5'), ('humus', 'ph'), ('p2o5', 'k2o'))
        totals = defaultdict(Counter)
        matches = defaultdict(Counter)
        suspicious = Counter()

        for (field, season), current_group in groups.items():
            previous_group = groups.get((field, season - 1), [])
            if len(current_group) != 1 or len(previous_group) != 1:
                continue
            current = current_group[0]
            previous = previous_group[0]
            region = clean(current['region'])
            if not region or region != clean(previous['region']):
                continue
            try:
                old = {c: number(previous[c]) for c in SOIL}
                new = {c: number(current[c]) for c in SOIL}
            except ValueError:
                continue

            equal_pairs = 0
            for old_col, new_col in mapping:
                a, b = old[old_col], new[new_col]
                if a is None or b is None or a <= 0 or b <= 0:
                    continue
                totals[season][new_col] += 1
                if a == b:
                    matches[season][new_col] += 1
                    equal_pairs += 1

            changed = any(old[c] != new[c] for c in ('ph', 'p2o5', 'k2o'))
            if equal_pairs == len(mapping) and changed:
                suspicious[season] += 1
                self.issue('fields', current, 'DQ-21', 'ph', WARNING,
                           'Обнаружено совпадение показателей почвы '
                           'предыдущего сезона в других столбцах')

        for season, counts in totals.items():
            systematic = (
                suspicious[season] >= 30
                and all(counts[new_col] >= 30
                        and matches[season][new_col] * 100 >= counts[new_col] * 95
                        for _, new_col in mapping)
            )
            if systematic:
                for row in self.datasets['fields']:
                    if season_key(row['season']) == season:
                        self.issue('fields', row, 'DQ-22', 'ph', WARNING,
                                   f'Сезон {season}: обнаружены признаки '
                                   'систематической перестановки агрохимических столбцов')

    def validate_works(self, usable_fields):
        groups = defaultdict(list)
        for row in self.datasets['works']:
            work_id = clean(row['work_id'])
            if not work_id:
                self.issue('works', row, 'DQ-07', 'work_id', ERROR, 'Отсутствует исходный идентификатор операции')
            else:
                groups[work_id].append(row)
            key = (clean(row['field']), season_key(row['season']))
            if key not in usable_fields:
                self.issue('works', row, 'DQ-09', 'field', ERROR, 'Не найдено однозначное поле в сезоне без блокирующих ошибок')
            if not clean(row['work_type']):
                self.issue('works', row, 'DQ-07', 'work_type', ERROR, 'Отсутствует тип операции')
            start = self.dated('works', row, 'DQ-10', 'start_date', required=True)
            end = self.dated('works', row, 'DQ-10', 'end_date')
            if start is not None and end is not None and end < start:
                self.issue('works', row, 'DQ-10', 'end_date', ERROR, 'Окончание раньше начала операции')
            values = {column: self.numeric('works', row, 'DQ-11', column, minimum=0)
                      for column in ('area', 'proc_depth', 'prod_weight', 'prod_dry_perc',
                                     'prod_humid', 'prod_impur', 'yield_fact')}
            harvest = clean(row['work_type']).casefold() == 'уборка'
            y = values['yield_fact']
            if harvest and (y is None or y == 0):
                self.issue('works', row, 'DQ-12', 'yield_fact', WARNING, 'При уборке отсутствует или равна нулю фактическая урожайность')
            elif y is not None and y > 0:
                if not harvest:
                    self.issue('works', row, 'DQ-12', 'yield_fact', WARNING, 'Положительная урожайность вне операции уборки')
                elif any(values[c] is None or values[c] <= 0 for c in ('area', 'prod_weight')):
                    self.issue('works', row, 'DQ-12', 'yield_fact', WARNING, 'Положительная урожайность без положительной площади или массы продукции')
        usable = {}
        for work_id, group in groups.items():
            ordered = sorted(group, key=lambda row: row['raw_id'])
            signatures = {tuple(clean(row[c]) for c in EXPECTED_COLUMNS['works']) for row in ordered}
            if len(ordered) > 1:
                conflict = len(signatures) > 1
                for row in ordered:
                    self.issue('works', row, 'DQ-08', 'work_id', WARNING,
                               'Конфликт work_id: публикация запрещена до разрешения конфликта' if conflict
                               else 'Повтор одинаковой операции: публиковать только одну запись')
                if conflict:
                    self.conflicting_works.update(row['raw_id'] for row in ordered)
                    continue
                self.duplicate_works.update(row['raw_id'] for row in ordered[1:])
            first = ordered[0]
            if self.status['works'][first['raw_id']] != 'error':
                usable[work_id] = clean(first['field'])
        return usable

    def validate_materials(self, usable_works):
        for row in self.datasets['materials']:
            work_id = clean(row['work_id'])
            field = clean(row['field'])
            if not work_id or not field or usable_works.get(work_id) != field:
                self.issue('materials', row, 'DQ-13', 'work_id', ERROR, 'Нет однозначной допустимой операции с совпадающим номером поля')
            weight = self.numeric('materials', row, 'DQ-14', 'inv_item_weight', minimum=0)
            dose = self.numeric('materials', row, 'DQ-14', 'inv_item_dose', minimum=0)
            if not clean(row['inv_item_unit']):
                self.issue('materials', row, 'DQ-15', 'inv_item_unit', ERROR, 'Отсутствует единица измерения')
            if not clean(row['inv_item_name']):
                self.issue('materials', row, 'DQ-14', 'inv_item_name', ERROR, 'Отсутствует название материала')
            self.dated('materials', row, 'DQ-14', 'inv_item_date')
            for column, value in (('inv_item_weight', weight), ('inv_item_dose', dose)):
                if value is None or value == 0:
                    self.issue('materials', row, 'DQ-16', column, WARNING, 'Отсутствующее или нулевое количество материала')

    def validate_weather(self):
        groups = defaultdict(list)
        by_region = defaultdict(dict)
        for row in self.datasets['weather']:
            region = clean(row['region'])
            day = self.dated('weather', row, 'DQ-17', 'date', required=True)
            if not region:
                self.issue('weather', row, 'DQ-17', 'region', ERROR, 'Отсутствует регион')
            if region and day is not None:
                groups[region, day].append(row)
                by_region[region].setdefault(day, row)
            temps = {column: self.numeric('weather', row, 'DQ-18', column)
                     for column in ('temp_min', 'temp_mean', 'temp_max')}
            self.numeric('weather', row, 'DQ-19', 'precipitation_sum', minimum=0)
            ordered = [temps[c] for c in ('temp_min', 'temp_mean', 'temp_max') if temps[c] is not None]
            if any(a > b for a, b in zip(ordered, ordered[1:])):
                self.issue('weather', row, 'DQ-18', 'temp_mean', ERROR, 'Нарушен порядок min <= mean <= max')
            for column in ('temp_min', 'temp_mean', 'temp_max', 'precipitation_sum'):
                if not clean(row[column]):
                    self.issue('weather', row, 'DQ-20', column, WARNING, 'Погодный показатель отсутствует')
        for group in groups.values():
            if len(group) > 1:
                for row in group:
                    self.issue('weather', row, 'DQ-17', 'date', ERROR, 'Повтор региона и даты')
        for days in by_region.values():
            ordered = sorted(days)
            for previous, current in zip(ordered, ordered[1:]):
                gap = (current - previous).days - 1
                if gap > 0:
                    self.issue('weather', days[current], 'DQ-20', 'date', WARNING,
                               f'Пропущено дней между соседними наблюдениями: {gap}')

    def run(self):
        fields = self.validate_fields()
        self.validate_soil_history()
        works = self.validate_works(fields)
        self.validate_materials(works)
        self.validate_weather()
        return self


def chunks(items, size=2000):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def extend_soil_audit(conn, rows, admin, batch_id):
    result = Validation({'fields': rows})
    result.validate_soil_history()

    existing = {
        (row['source_row_number'], row['rule_code'], row['column_name'])
        for row in conn.execute(text("""
            SELECT source_row_number, rule_code, column_name
            FROM system.validation_errors
            WHERE batch_id = :batch_id
              AND rule_code IN ('DQ-21', 'DQ-22')
        """), {'batch_id': batch_id}).mappings()
    }
    issues = [issue for issue in result.issues
              if (issue['source_row_number'], issue['rule_code'],
                  issue['column_name']) not in existing]
    if not issues:
        print('Новых нарушений DQ-21 и DQ-22 не обнаружено.')
        return

    insert = text("""
        INSERT INTO system.validation_errors
        (batch_id, source_row_number, rule_code, column_name,
         original_value, description, severity, status)
        VALUES (:batch_id, :source_row_number, :rule_code, :column_name,
                :original_value, :description, :severity, 'open')
    """)
    for part in chunks(issues):
        conn.execute(insert, part)

    row_numbers = sorted({issue['source_row_number'] for issue in issues})
    updated_count = 0
    for part in chunks(row_numbers):
        updated = conn.execute(text("""
            UPDATE staging.fields_raw
            SET validation_status = 'warning'
            WHERE batch_id = :batch_id
              AND source_row_number = ANY(:rows)
              AND validation_status = 'valid'
        """), {'batch_id': batch_id, 'rows': part})
        updated_count += updated.rowcount

    counts = Counter(issue['rule_code'] for issue in issues)
    description = (f"Дополнительная проверка: DQ-21={counts['DQ-21']}, "
                   f"DQ-22={counts['DQ-22']}")
    conn.execute(text("""
        INSERT INTO system.audit_log
        (user_id, batch_id, action, entity_type, entity_id, result, description)
        VALUES (:user_id, :batch_id, 'validate_staging', 'fields_raw',
                :entity_id, 'success', :description)
    """), {'user_id': admin, 'batch_id': batch_id,
           'entity_id': str(batch_id), 'description': description})
    print(description)
    print(f'Новых предупреждений: {len(issues):,}')
    print(f'Затронуто записей: {len(row_numbers):,}')
    print(f'Переведено из valid в warning: {updated_count:,}')


def main():
    print('AgroHelper - Validate')
    with engine.begin() as conn:
        for source in sorted(SOURCES):
            conn.execute(text('SELECT pg_advisory_xact_lock(hashtext(:name)::bigint)'),
                         {'name': f'agrohelper_import_{source}'})
        admin = conn.execute(text("""
            SELECT user_id FROM system.users
            WHERE username = 'admin' AND role = 'admin' AND is_active = TRUE
        """)).scalar_one()
        batches = conn.execute(text("""
            SELECT batch_id, source_type, status FROM system.import_batches
            WHERE status <> 'failed' ORDER BY batch_id
            FOR UPDATE
        """)).mappings().all()
        if len(batches) != 4 or {b['source_type'] for b in batches} != set(SOURCES):
            raise RuntimeError('Первичная проверка рассчитана на один пакет каждого из четырех источников')
        if any(b['status'] != 'pending' for b in batches):
            raise RuntimeError('Первичная проверка разрешена только до публикации пакетов')
        batch_ids = {b['source_type']: b['batch_id'] for b in batches}
        datasets = {}
        for source in SOURCES:
            table = DATA_SOURCES[source]['table']
            cols = ', '.join(['raw_id', 'batch_id', 'source_row_number', 'validation_status', *EXPECTED_COLUMNS[source]])
            datasets[source] = [dict(row) for row in conn.execute(text(f'''
                SELECT {cols} FROM staging.{table}
                WHERE batch_id = :batch_id ORDER BY raw_id FOR UPDATE
            '''), {'batch_id': batch_ids[source]}).mappings()]
            print(f'{source}: прочитано {len(datasets[source]):,}')
        if any(not rows for rows in datasets.values()):
            raise RuntimeError('Один из пакетов не содержит записей')
        statuses = {row['validation_status'] for rows in datasets.values() for row in rows}
        if 'pending' not in statuses:
            print('Первичная проверка уже выполнена.')
            print('Запуск дополнительных правил DQ-21 и DQ-22.')
            extend_soil_audit(conn, datasets['fields'], admin, batch_ids['fields'])
            return
        if statuses != {'pending'}:
            raise RuntimeError('Смешаны проверенные и непроверенные записи; необходима отдельная процедура повторной проверки')
        existing = conn.execute(text('SELECT COUNT(*) FROM system.validation_errors WHERE batch_id = ANY(:ids)'),
                                {'ids': list(batch_ids.values())}).scalar_one()
        if existing:
            raise RuntimeError('Для этих пакетов уже есть результаты проверок; история не перезаписывается')
        result = Validation(datasets).run()
        insert = text('''
            INSERT INTO system.validation_errors
            (batch_id, source_row_number, rule_code, column_name, original_value, description, severity, status)
            VALUES (:batch_id, :source_row_number, :rule_code, :column_name, :original_value, :description, :severity, 'open')
        ''')
        for part in chunks(result.issues):
            conn.execute(insert, part)
        summary = {}
        for source in SOURCES:
            table = DATA_SOURCES[source]['table']
            counts = Counter(result.status[source].values())
            summary[source] = counts
            for status in ('valid', 'warning', 'error'):
                ids = [rid for rid, state in result.status[source].items() if state == status]
                for part in chunks(ids):
                    updated = conn.execute(text(f'''
                        UPDATE staging.{table} SET validation_status = :status
                        WHERE batch_id = :batch_id AND raw_id = ANY(:ids)
                    '''), {'status': status, 'batch_id': batch_ids[source], 'ids': part})
                    if updated.rowcount != len(part):
                        raise RuntimeError('Количество обновленных строк не совпало')
            description = ', '.join(f'{s}={counts[s]}' for s in ('valid', 'warning', 'error'))
            conn.execute(text('''
                INSERT INTO system.audit_log
                (user_id, batch_id, action, entity_type, entity_id, result, description)
                VALUES (:user_id, :batch_id, 'validate_staging', :entity_type, :entity_id, 'success', :description)
            '''), {'user_id': admin, 'batch_id': batch_ids[source], 'entity_type': table,
                   'entity_id': str(batch_ids[source]), 'description': description})
    print('\nРЕЗУЛЬТАТЫ ПРОВЕРКИ (транзакция зафиксирована)')
    print(f'{"source":12} {"valid":>10} {"warning":>10} {"error":>10}')
    for source, counts in summary.items():
        print(f'{source:12} {counts["valid"]:10,} {counts["warning"]:10,} {counts["error"]:10,}')
    print('\nНарушения по правилам:')
    for (code, severity), count in sorted(Counter((i['rule_code'], i['severity']) for i in result.issues).items()):
        print(f'{code} {severity:7} {count:,}')
    print(f'Всего нарушений: {len(result.issues):,}')
    print(f'Строк операций с конфликтом work_id: {len(result.conflicting_works):,}')
    print(f'Лишних одинаковых строк операций: {len(result.duplicate_works):,}')
    print('Проверка завершена. Пакеты остаются pending до публикации в core.')


if __name__ == '__main__':
    main()
