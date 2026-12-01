from psycopg import sql
from sqlalchemy import text

from etl.db import engine
from etl.config import DATA_SOURCES
from etl.extract import extract_all


def get_admin_id(connection):

    user_id = connection.execute(
        text("""
            SELECT user_id
            FROM system.users
            WHERE username = 'admin'
                AND role = 'admin'
                AND is_active = TRUE
        """)
    ).scalar_one_or_none()

    if user_id is None:
        raise RuntimeError(
            "Активный администратор не найден"
        )

    return user_id


def check_previous_import(connection, source_name):

    config = DATA_SOURCES[source_name]

    batch_id = connection.execute(
        text("""
            SELECT batch_id
            FROM system.import_batches
            WHERE source_name = :source_name
                AND source_type = :source_type
                AND status <> 'failed'
            ORDER BY batch_id DESC
            LIMIT 1
        """),
        {
            "source_name": config["path"].name,
            "source_type": source_name
        }
    ).scalar_one_or_none()

    return batch_id


def create_import_batch(
    connection,
    user_id,
    source_name
):

    config = DATA_SOURCES[source_name]

    batch_id = connection.execute(
        text("""
            INSERT INTO system.import_batches (
                user_id,
                source_name,
                source_type,
                status
            )
            VALUES (
                :user_id,
                :source_name,
                :source_type,
                'pending'
            )
            RETURNING batch_id
        """),
        {
            "user_id": user_id,
            "source_name": config["path"].name,
            "source_type": source_name
        }
    ).scalar_one()

    return batch_id


def copy_to_staging(
    connection,
    source_name,
    df,
    batch_id
):

    table_name = DATA_SOURCES[source_name]["table"]

    columns = [
        "batch_id",
        *df.columns.tolist()
    ]

    copy_query = sql.SQL(
        "COPY {}.{} ({}) FROM STDIN"
    ).format(
        sql.Identifier("staging"),
        sql.Identifier(table_name),
        sql.SQL(", ").join(
            sql.Identifier(column)
            for column in columns
        )
    )

    raw_connection = (
        connection.connection.driver_connection
    )

    with raw_connection.cursor() as cursor:

        with cursor.copy(copy_query) as copy:

            for row in df.itertuples(
                index=False,
                name=None
            ):

                copy.write_row(
                    (batch_id, *row)
                )


def count_loaded_records(
    connection,
    source_name,
    batch_id
):

    table_name = DATA_SOURCES[source_name]["table"]

    raw_connection = (
        connection.connection.driver_connection
    )

    query = sql.SQL("""
        SELECT COUNT(*)
        FROM {}.{}
        WHERE batch_id = %s
    """).format(
        sql.Identifier("staging"),
        sql.Identifier(table_name)
    )

    with raw_connection.cursor() as cursor:

        cursor.execute(query, (batch_id,))

        return cursor.fetchone()[0]


def write_audit_log(
    connection,
    user_id,
    batch_id,
    source_name,
    record_count
):

    connection.execute(
        text("""
            INSERT INTO system.audit_log (
                user_id,
                batch_id,
                action,
                entity_type,
                entity_id,
                result,
                description
            )
            VALUES (
                :user_id,
                :batch_id,
                'import_staging',
                :entity_type,
                :entity_id,
                'success',
                :description
            )
        """),
        {
            "user_id": user_id,
            "batch_id": batch_id,
            "entity_type": (
                DATA_SOURCES[source_name]["table"]
            ),
            "entity_id": str(batch_id),
            "description": (
                f"Загружено исходных записей: "
                f"{record_count}"
            )
        }
    )


def log_failed_import(source_name, error_name):

    with engine.begin() as connection:

        user_id = get_admin_id(connection)

        batch_id = connection.execute(
            text("""
                INSERT INTO system.import_batches (
                    user_id,
                    source_name,
                    source_type,
                    status
                )
                VALUES (
                    :user_id,
                    :source_name,
                    :source_type,
                    'failed'
                )
                RETURNING batch_id
            """),
            {
                "user_id": user_id,
                "source_name": (
                    DATA_SOURCES[source_name]["path"].name
                ),
                "source_type": source_name
            }
        ).scalar_one()

        connection.execute(
            text("""
                INSERT INTO system.audit_log (
                    user_id,
                    batch_id,
                    action,
                    entity_type,
                    result,
                    description
                )
                VALUES (
                    :user_id,
                    :batch_id,
                    'import_staging',
                    :entity_type,
                    'failure',
                    :description
                )
            """),
            {
                "user_id": user_id,
                "batch_id": batch_id,
                "entity_type": (
                    DATA_SOURCES[source_name]["table"]
                ),
                "description": (
                    f"Ошибка загрузки: {error_name}"
                )
            }
        )


def load_source(source_name, df):

    print("\n" + "-" * 60)

    print(
        f"Источник: {source_name}"
    )

    print(
        f"Таблица: staging."
        f"{DATA_SOURCES[source_name]['table']}"
    )

    print(
        f"Записей в источнике: {len(df):,}"
    )

    try:

        with engine.begin() as connection:

            connection.execute(
                text("""
                    SELECT pg_advisory_xact_lock(
                        hashtext(:lock_name)::bigint
                    )
                """),
                {
                    "lock_name": (
                        f"agrohelper_import_{source_name}"
                    )
                }
            )

            user_id = get_admin_id(connection)

            previous_batch = check_previous_import(
                connection,
                source_name
            )

            if previous_batch is not None:

                print(
                    "Импорт пропущен: "
                    "файл с таким именем уже загружался"
                )

                print(
                    f"Существующий batch_id: "
                    f"{previous_batch}"
                )

                return {
                    "source": source_name,
                    "records": 0,
                    "status": "SKIPPED"
                }

            batch_id = create_import_batch(
                connection,
                user_id,
                source_name
            )

            copy_to_staging(
                connection,
                source_name,
                df,
                batch_id
            )

            loaded_records = count_loaded_records(
                connection,
                source_name,
                batch_id
            )

            if loaded_records != len(df):

                raise RuntimeError(
                    "Количество загруженных записей "
                    "не соответствует источнику"
                )

            write_audit_log(
                connection,
                user_id,
                batch_id,
                source_name,
                loaded_records
            )

        print(f"Пакет импорта: {batch_id}")

        print(
            f"Загружено записей: "
            f"{loaded_records:,}"
        )

        print("Статус загрузки: OK")

        return {
            "source": source_name,
            "records": loaded_records,
            "status": "OK"
        }

    except Exception as error:

        try:
            log_failed_import(
                source_name,
                type(error).__name__
            )

        except Exception:
            print(
                "Не удалось записать ошибку "
                "в журнал БД"
            )

        print(
            f"Загрузка {source_name} отменена"
        )

        raise


def main():

    print("=" * 60)
    print("AgroHelper - Load Staging")
    print("=" * 60)

    datasets = extract_all()

    results = []

    for source_name, df in datasets.items():

        result = load_source(
            source_name,
            df
        )

        results.append(result)

    print("\n" + "=" * 60)
    print("РЕЗУЛЬТАТЫ ЗАГРУЗКИ")
    print("=" * 60)

    total_records = 0

    for result in results:

        print(
            f"{result['source']:12} | "
            f"{result['records']:>8,} | "
            f"{result['status']}"
        )

        total_records += result["records"]

    print("-" * 60)

    print(
        f"Всего загружено новых записей: "
        f"{total_records:,}"
    )

    print(
        "Загрузка в staging завершена"
    )

    print(
        "Следующий этап: контроль качества данных"
    )


if __name__ == "__main__":

    main()